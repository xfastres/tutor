#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Read-only Tutor v10 workspace & skill validator.

Zero-dependency Python 3.9+. Never writes workspace files.
Exit codes:
  0 = clean (or warnings only)
  1 = ERROR(s) found
  2 = CLI error / workspace not found / ambiguous discovery
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


# ---------------------------------------------------------------------------
# Constants & v10 / legacy vocabularies
# ---------------------------------------------------------------------------

CORE_SKILL_DOCS = (
    "SKILL.md",
    "TEACHING-ENGINE.md",
    "STATE-AND-MEMORY.md",
    "INTERVIEW-MODE.md",
    "HTML-AND-TOOLS.md",
)

# Constructed via concatenation so static grep for private leaks does not
# false-positive on the validator's own leak-detection table.
FORBIDDEN_LEAKS = (
    "td_" + "oa",
    "东" + "审",
    "ds_" + "contract",
    "audit_" + "share",
    "15\u2013" + "18k",
    "15-" + "18k",
    "platform: " + "dsh",
    "jobs" + "四",
)

PART_KEYS = ("conclusion", "reason", "boundary", "example")
PART_VALUES = {"pass", "partial", "missing"}

V10_EV_TYPES = {"recall", "produce", "diagnose", "execute", "interview"}
LEGACY_EV_TYPES = {
    "recognition",
    "explanation",
    "prediction",
    "diagnosis",
    "generation",
    "execution",
    "transfer",
    "boundary",
}
ALL_EV_TYPES = V10_EV_TYPES | LEGACY_EV_TYPES
EXECUTION_TYPES = {"execute", "execution"}

TIERS = {"T1", "T2", "T3"}
RESULTS = {"passed", "partial", "failed"}

V10_ASSISTANCE = {"independent", "hinted", "exposed"}
LEGACY_ASSISTANCE = {"light_hint", "strong_hint", "answer_exposed", "unknown"}
ALL_ASSISTANCE = V10_ASSISTANCE | LEGACY_ASSISTANCE

KS_STATUS = {"exposed", "familiar", "functional", "transferable"}
KS_STABILITY = {"unknown", "fragile", "stable"}
KS_EXPRESSION = {"untested", "partial", "strong"}
FACET_STATES = {"ok", "decayed", "untested"}

BLOCK_CAP = 6
ACTIVE_RQ_CAP = 4

RQ_CLOSED_PREFIXES = ("done", "failed", "canceled", "cancelled", "skipped")
RQ_HIBERNATING_PREFIX = "hibernating"


def configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def skill_root() -> Path:
    return Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------------------
# Pure-Python YAML parser (BOM, CRLF, ---/..., comments, block scalars, flow)
# ---------------------------------------------------------------------------

_BLOCK_SCALAR_RE = re.compile(r"^([|>])([+-]?\d*|\d*[+-]?)$")


def strip_comment(line: str) -> str:
    """Strip `#` comments only at BOL or when preceded by whitespace outside quotes."""
    quote: str | None = None
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if quote == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                quote = None
            i += 1
            continue
        if quote == "'":
            if ch == "'" and i + 1 < n and line[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch == "#" and (i == 0 or line[i - 1] in (" ", "\t")):
            return line[:i].rstrip()
        i += 1
    return line.rstrip()


def unescape_double(raw: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw)
    escapes = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
        "0": "\0",
    }
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
                continue
            if nxt == "u" and i + 6 <= n:
                hex_part = raw[i + 2 : i + 6]
                if re.fullmatch(r"[0-9a-fA-F]{4}", hex_part):
                    out.append(chr(int(hex_part, 16)))
                    i += 6
                    continue
        out.append(ch)
        i += 1
    return "".join(out)


def unescape_single(raw: str) -> str:
    return raw.replace("''", "'")


def parse_scalar_token(value: str) -> Any:
    value = value.strip()
    if value in ("", "null", "Null", "NULL", "~"):
        return None
    if value in ("true", "True", "TRUE"):
        return True
    if value in ("false", "False", "FALSE"):
        return False
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return unescape_double(value[1:-1])
    if len(value) >= 2 and value[0] == "'" and value[-1] == "'":
        return unescape_single(value[1:-1])
    if re.fullmatch(r"-?\d+", value):
        return int(value)
    if re.fullmatch(r"-?\d+\.\d+", value):
        return float(value)
    return value


class _FlowParser:
    def __init__(self, text: str):
        self.text = text
        self.n = len(text)
        self.pos = 0

    def skip_ws(self) -> None:
        while self.pos < self.n and self.text[self.pos] in " \t\r\n":
            self.pos += 1

    def parse(self) -> Any:
        self.skip_ws()
        val = self.parse_value(stop_chars="")
        self.skip_ws()
        if self.pos != self.n:
            raise ValueError(f"unexpected trailing flow token: {self.text[self.pos:]!r}")
        return val

    def parse_value(self, stop_chars: str) -> Any:
        self.skip_ws()
        if self.pos >= self.n:
            return None
        ch = self.text[self.pos]
        if ch == "[":
            return self.parse_list()
        if ch == "{":
            return self.parse_dict()
        if ch == '"':
            return self.parse_double_string()
        if ch == "'":
            return self.parse_single_string()
        return self.parse_plain(stop_chars)

    def parse_double_string(self) -> str:
        assert self.text[self.pos] == '"'
        self.pos += 1
        start = self.pos
        while self.pos < self.n:
            ch = self.text[self.pos]
            if ch == "\\" and self.pos + 1 < self.n:
                self.pos += 2
                continue
            if ch == '"':
                raw = self.text[start : self.pos]
                self.pos += 1
                return unescape_double(raw)
            self.pos += 1
        raise ValueError("unterminated double-quoted string in flow collection")

    def parse_single_string(self) -> str:
        assert self.text[self.pos] == "'"
        self.pos += 1
        start = self.pos
        while self.pos < self.n:
            ch = self.text[self.pos]
            if ch == "'":
                if self.pos + 1 < self.n and self.text[self.pos + 1] == "'":
                    self.pos += 2
                    continue
                raw = self.text[start : self.pos]
                self.pos += 1
                return unescape_single(raw)
            self.pos += 1
        raise ValueError("unterminated single-quoted string in flow collection")

    def parse_plain(self, stop_chars: str) -> Any:
        start = self.pos
        while self.pos < self.n:
            ch = self.text[self.pos]
            if ch in stop_chars:
                if ch == ":":
                    # Only stop at ':' if followed by whitespace, flow delimiter, or EOL
                    if self.pos + 1 >= self.n or self.text[self.pos + 1] in " \t,}]":
                        break
                else:
                    break
            self.pos += 1
        raw = self.text[start : self.pos].strip()
        return parse_scalar_token(raw)

    def parse_list(self) -> list[Any]:
        assert self.text[self.pos] == "["
        self.pos += 1
        items: list[Any] = []
        self.skip_ws()
        if self.pos < self.n and self.text[self.pos] == "]":
            self.pos += 1
            return items
        while self.pos < self.n:
            self.skip_ws()
            if self.pos < self.n and self.text[self.pos] == "]":
                self.pos += 1
                return items
            items.append(self.parse_value(stop_chars=",]"))
            self.skip_ws()
            if self.pos < self.n and self.text[self.pos] == ",":
                self.pos += 1
                continue
            if self.pos < self.n and self.text[self.pos] == "]":
                self.pos += 1
                return items
            raise ValueError(f"expected ',' or ']' in flow list near {self.text[self.pos:]!r}")
        raise ValueError("unclosed '[' in flow list")

    def parse_dict(self) -> dict[Any, Any]:
        assert self.text[self.pos] == "{"
        self.pos += 1
        mapping: dict[Any, Any] = {}
        self.skip_ws()
        if self.pos < self.n and self.text[self.pos] == "}":
            self.pos += 1
            return mapping
        while self.pos < self.n:
            self.skip_ws()
            if self.pos < self.n and self.text[self.pos] == "}":
                self.pos += 1
                return mapping
            key = self.parse_value(stop_chars=":,}")
            self.skip_ws()
            if self.pos >= self.n or self.text[self.pos] != ":":
                raise ValueError(f"expected ':' in flow mapping near {self.text[self.pos:]!r}")
            self.pos += 1
            val = self.parse_value(stop_chars=",}")
            mapping[key] = val
            self.skip_ws()
            if self.pos < self.n and self.text[self.pos] == ",":
                self.pos += 1
                continue
            if self.pos < self.n and self.text[self.pos] == "}":
                self.pos += 1
                return mapping
            raise ValueError(f"expected ',' or '}}' in flow mapping near {self.text[self.pos:]!r}")
        raise ValueError("unclosed '{' in flow mapping")


def parse_inline_value(value: str) -> Any:
    value = value.strip()
    if not value:
        return None
    if value[0] in ("[", "{"):
        return _FlowParser(value).parse()
    if value[0] == '"':
        return _FlowParser(value).parse()
    if value[0] == "'":
        return _FlowParser(value).parse()
    return parse_scalar_token(value)


def split_mapping_entry(text: str) -> tuple[str, str] | None:
    """Split `key: rest` only on `:` outside quotes followed by whitespace or EOL."""
    quote: str | None = None
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if quote == '"':
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                quote = None
            i += 1
            continue
        if quote == "'":
            if ch == "'" and i + 1 < n and text[i + 1] == "'":
                i += 2
                continue
            if ch == "'":
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            i += 1
            continue
        if ch in ("[", "{"):
            # Do not split inside flow collections used as scalar/key
            return None
        if ch == ":" and (i + 1 == n or text[i + 1] in (" ", "\t")):
            raw_key = text[:i].strip()
            rest = text[i + 1 :].strip()
            if not raw_key:
                return None
            if (len(raw_key) >= 2 and raw_key[0] == '"' and raw_key[-1] == '"') or (
                len(raw_key) >= 2 and raw_key[0] == "'" and raw_key[-1] == "'"
            ):
                key = str(parse_inline_value(raw_key))
            else:
                key = raw_key
            return key, rest
        i += 1
    return None


def parse_yaml(text: str) -> Any:
    """Pure-Python YAML subset parser supporting maps, lists, flow collections,
    block scalars (|/>/|-/>-/|+/>+), comments, BOM, CRLF, and ---/... markers."""
    if text.startswith("\ufeff"):
        text = text[1:]
    raw_lines = text.splitlines()
    n = len(raw_lines)

    def line_info(idx: int) -> tuple[int, str]:
        raw = raw_lines[idx]
        stripped = strip_comment(raw)
        if not stripped.strip():
            return -1, ""
        indent = 0
        while indent < len(stripped) and stripped[indent] == " ":
            indent += 1
        if indent < len(stripped) and stripped[indent] == "\t":
            raise ValueError(f"line {idx + 1}: tabs are not accepted in indentation")
        if "\t" in raw[: len(raw) - len(raw.lstrip(" \t"))]:
            raise ValueError(f"line {idx + 1}: tabs are not accepted in indentation")
        return indent, stripped[indent:]

    def skip_ignorable(idx: int) -> int:
        while idx < n:
            indent, content = line_info(idx)
            if indent == -1:
                idx += 1
                continue
            if indent == 0 and content == "---":
                idx += 1
                continue
            break
        return idx

    def is_doc_end(idx: int) -> bool:
        if idx >= n:
            return True
        indent, content = line_info(idx)
        return indent == 0 and content == "..."

    def parse_block_scalar(idx: int, parent_indent: int, header: str) -> tuple[str, int]:
        m = _BLOCK_SCALAR_RE.match(header)
        if not m:
            raise ValueError(f"invalid block scalar header: {header!r}")
        style = m.group(1)
        mods = m.group(2)
        chomp = "clip"
        explicit_indent: int | None = None
        for ch in mods:
            if ch == "-":
                chomp = "strip"
            elif ch == "+":
                chomp = "keep"
            elif ch.isdigit():
                val = int(ch)
                if val == 0:
                    raise ValueError("block scalar indentation indicator cannot be 0")
                explicit_indent = parent_indent + val

        block_indent: int | None = explicit_indent
        collected: list[str] = []

        while idx < n:
            raw = raw_lines[idx]
            if not raw.strip():
                collected.append("")
                idx += 1
                continue
            # Stop on document end marker at column 0
            if raw in ("...", "---") or raw.startswith("... ") or raw.startswith("--- "):
                break
            lead = 0
            while lead < len(raw) and raw[lead] == " ":
                lead += 1
            if lead <= parent_indent:
                break
            if block_indent is None:
                block_indent = lead
            if lead < block_indent:
                break
            collected.append(raw[block_indent:])
            idx += 1

        # Separate trailing blank lines
        trailing_blanks = 0
        while collected and collected[-1] == "":
            collected.pop()
            trailing_blanks += 1

        if not collected:
            result = "\n" * trailing_blanks if chomp == "keep" else ""
            return result, idx

        if style == "|":
            body = "\n".join(collected)
        else:
            # Folded style (`>`): fold single newlines between normal-indented lines
            parts: list[str] = []
            for i, ln in enumerate(collected):
                if i == 0:
                    parts.append(ln)
                    continue
                prev = collected[i - 1]
                more_indented = ln.startswith(" ") or prev.startswith(" ")
                if ln == "":
                    parts.append("\n")
                elif prev == "":
                    # Blank line(s) separate paragraphs; keep newline
                    if len(parts) >= 2 and parts[-1] == "\n" and parts[-2] != "\n":
                        parts.append(ln)
                    else:
                        parts.append(ln)
                elif more_indented:
                    parts.append("\n" + ln)
                else:
                    parts.append(" " + ln)
            body = "".join(parts)

        if chomp == "strip":
            result = body
        elif chomp == "keep":
            result = body + "\n" * (1 + trailing_blanks)
        else:
            result = body + "\n"
        return result, idx

    def is_list_marker(content: str) -> bool:
        return content == "-" or content.startswith("- ")

    def parse_value_after_colon(idx: int, key_indent: int, rest: str) -> tuple[Any, int]:
        if rest and _BLOCK_SCALAR_RE.match(rest):
            return parse_block_scalar(idx, key_indent, rest)
        if rest:
            return parse_inline_value(rest), idx
        nxt = skip_ignorable(idx)
        if nxt >= n or is_doc_end(nxt):
            return None, nxt
        n_indent, n_content = line_info(nxt)
        if n_indent > key_indent:
            return parse_block(nxt, n_indent)
        if n_indent == key_indent and is_list_marker(n_content):
            # Compact YAML sequence aligned with mapping key
            return parse_list(nxt, n_indent)
        return None, idx

    def parse_list(idx: int, indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while True:
            idx = skip_ignorable(idx)
            if idx >= n or is_doc_end(idx):
                break
            cur_indent, content = line_info(idx)
            if cur_indent != indent or not is_list_marker(content):
                break
            body = content[1:].strip()
            idx += 1
            if body == "":
                nxt = skip_ignorable(idx)
                if nxt < n and not is_doc_end(nxt):
                    n_indent, _ = line_info(nxt)
                    if n_indent > indent:
                        child, idx = parse_block(nxt, n_indent)
                        items.append(child)
                        continue
                items.append(None)
                continue
            if _BLOCK_SCALAR_RE.match(body):
                scalar, idx = parse_block_scalar(idx, indent, body)
                items.append(scalar)
                continue
            entry = split_mapping_entry(body)
            if entry is not None:
                key, rest = entry
                node: dict[str, Any] = {}
                # Effective indent of mapping inside `- key: val`
                item_map_indent = indent + (len(content) - len(content[1:].lstrip(" ")))
                val, idx = parse_value_after_colon(idx, item_map_indent, rest)
                node[key] = val
                # Read remaining keys of this list-item mapping
                sibling_indent: int | None = None
                while True:
                    idx = skip_ignorable(idx)
                    if idx >= n or is_doc_end(idx):
                        break
                    c_indent, c_content = line_info(idx)
                    if c_indent <= indent:
                        break
                    if sibling_indent is None:
                        sibling_indent = c_indent
                    if c_indent != sibling_indent:
                        if c_indent < sibling_indent:
                            break
                        raise ValueError(f"line {idx + 1}: unexpected indentation in list mapping: {c_content!r}")
                    if is_list_marker(c_content):
                        break
                    sub_entry = split_mapping_entry(c_content)
                    if sub_entry is None:
                        raise ValueError(f"line {idx + 1}: expected mapping key, got: {c_content!r}")
                    ckey, crest = sub_entry
                    idx += 1
                    cval, idx = parse_value_after_colon(idx, c_indent, crest)
                    node[ckey] = cval
                items.append(node)
                continue
            items.append(parse_inline_value(body))
        return items, idx

    def parse_map(idx: int, indent: int) -> tuple[dict[str, Any], int]:
        node: dict[str, Any] = {}
        while True:
            idx = skip_ignorable(idx)
            if idx >= n or is_doc_end(idx):
                break
            cur_indent, content = line_info(idx)
            if cur_indent != indent:
                if cur_indent < indent:
                    break
                raise ValueError(f"line {idx + 1}: unexpected indentation: {content!r}")
            if is_list_marker(content):
                break
            entry = split_mapping_entry(content)
            if entry is None:
                raise ValueError(f"line {idx + 1}: expected mapping key, got: {content!r}")
            key, rest = entry
            idx += 1
            val, idx = parse_value_after_colon(idx, cur_indent, rest)
            node[key] = val
        return node, idx

    def parse_block(idx: int, indent: int) -> tuple[Any, int]:
        idx = skip_ignorable(idx)
        if idx >= n or is_doc_end(idx):
            return None, idx
        cur_indent, content = line_info(idx)
        if is_list_marker(content):
            return parse_list(idx, cur_indent)
        if split_mapping_entry(content) is not None:
            return parse_map(idx, cur_indent)
        if _BLOCK_SCALAR_RE.match(content):
            return parse_block_scalar(idx + 1, cur_indent, content)
        return parse_inline_value(content), idx + 1

    start = skip_ignorable(0)
    if start >= n or is_doc_end(start):
        return None
    first_indent, _ = line_info(start)
    value, end_idx = parse_block(start, first_indent)
    end_idx = skip_ignorable(end_idx)
    if end_idx < n and not is_doc_end(end_idx):
        _, leftover = line_info(end_idx)
        raise ValueError(f"line {end_idx + 1}: unparsed YAML near {leftover!r}")
    return value


# ---------------------------------------------------------------------------
# Report & Helpers
# ---------------------------------------------------------------------------

class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warns: list[str] = []
        self._legacy_buckets: dict[str, list[str]] = {}

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warns.append(message)

    def legacy_issue(self, category: str, ref: str, strict: bool, detail: str) -> None:
        if strict:
            self.error(detail)
        else:
            self._legacy_buckets.setdefault(category, []).append(ref)

    def finalize_legacy_warns(self) -> None:
        labels = {
            "missing_assistance": "legacy EVs without assistance field",
            "hinted_passed": "legacy EVs with non-independent assistance + result=passed",
            "interview_rubric": "legacy interview EVs with pre-v10 parts/followup/result",
            "execution_ver": "legacy execution EVs without valid VER-NNNN ref",
            "ev_schema": "legacy EVs with pre-v10 schema fields",
            "ks_facet_ok": "legacy KS facets with state=ok backed only by pre-v10 EVs",
            "ks_expression": "legacy KS expression=strong backed by pre-v10 interview EVs",
            "review_ref": "legacy KS/RQ review_ref sync mismatches",
            "plan_cap": "legacy lessons exceeding v10 interaction cap",
            "last_ev": "legacy WORKSPACE.yaml last_ev behind max EV",
        }
        for category, refs in self._legacy_buckets.items():
            uniq = list(dict.fromkeys(refs))
            sample = ", ".join(uniq[:5])
            suffix = f", ... (+{len(uniq) - 5} more)" if len(uniq) > 5 else ""
            label = labels.get(category, category)
            self.warn(
                f"legacy-compat ({len(uniq)}): {label} [{sample}{suffix}] "
                "(use --strict to treat as ERROR)"
            )
        self._legacy_buckets.clear()

    def emit(self, fmt: str = "text", errors_only: bool = False, target: str = "") -> int:
        warns = [] if errors_only else self.warns
        if fmt == "json":
            payload = {
                "target": target,
                "ok": len(self.errors) == 0,
                "errors": self.errors,
                "warns": warns,
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for item in self.errors:
                print("ERROR " + item)
            for item in warns:
                print("WARN " + item)
        return 1 if self.errors else 0


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def parse_semver(raw: Any) -> tuple[int, int, int] | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text[0] in ("v", "V"):
        text = text[1:]
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", text)
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))


def parse_ev_number(ev_id: str) -> int | None:
    m = re.fullmatch(r"EV-(\d+)", str(ev_id).strip(), re.IGNORECASE)
    return int(m.group(1)) if m else None


def lesson_number(name: str | None) -> int | None:
    if not name:
        return None
    m = re.search(r"L?(\d+)", str(name))
    return int(m.group(1)) if m else None


def is_legacy_ev_filename(filename: str) -> bool:
    return bool(re.match(r"^EV-\d+", filename, re.IGNORECASE))


def load_yaml_file(path: Path, report: Report, label: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        report.error(f"{label} unreadable: {exc}")
        return None
    try:
        return parse_yaml(text)
    except Exception as exc:  # noqa: BLE001
        report.error(f"{label} YAML parse failed: {exc}")
        return None


# ---------------------------------------------------------------------------
# Workspace Auto-Discovery (never scrapes doc files)
# ---------------------------------------------------------------------------

def discover_workspace(positional: str | None) -> tuple[Path | None, str | None]:
    """Return (workspace_path, error_message).

    Order:
      1. positional argument
      2. TUTOR_WORKSPACE env var
      3. walk up from CWD for WORKSPACE.yaml
      4. CWD/learning/*/WORKSPACE.yaml (auto-pick iff exactly 1)
    """
    if positional:
        cand = Path(positional)
        if not cand.is_absolute():
            cand = (Path.cwd() / cand).resolve()
        if not cand.is_dir():
            return None, f"workspace directory not found: {cand}"
        return cand, None

    env = os.environ.get("TUTOR_WORKSPACE", "").strip()
    if env:
        cand = Path(env)
        if not cand.is_absolute():
            cand = (Path.cwd() / cand).resolve()
        if not cand.is_dir():
            return None, f"TUTOR_WORKSPACE directory not found: {cand}"
        return cand, None

    cwd = Path.cwd().resolve()
    for ancestor in (cwd, *cwd.parents):
        if (ancestor / "WORKSPACE.yaml").is_file():
            return ancestor, None

    learning_dir = cwd / "learning"
    if learning_dir.is_dir():
        found = sorted(p.parent.resolve() for p in learning_dir.glob("*/WORKSPACE.yaml"))
        if len(found) == 1:
            return found[0], None
        if len(found) > 1:
            listing = "\n  - ".join(str(p) for p in found)
            return (
                None,
                "multiple workspaces found under ./learning/; pass one explicitly "
                f"or set TUTOR_WORKSPACE:\n  - {listing}",
            )

    return (
        None,
        "workspace not found (no WORKSPACE.yaml in current/parent dirs or single ./learning/*). "
        "Pass <workspace_root> or set TUTOR_WORKSPACE.",
    )


# ---------------------------------------------------------------------------
# Deterministic Interview Rubric (matches INTERVIEW-MODE.md 100%)
# ---------------------------------------------------------------------------

def expected_interview_result(parts: dict[str, Any], followup: str) -> str:
    """Deterministic v10 interview result mapping:
    - passed: all 4 parts == pass AND followup == pass
    - failed: conclusion != pass OR reason != pass OR >= 2 parts missing
    - partial: otherwise
    """
    if all(parts.get(k) == "pass" for k in PART_KEYS) and followup == "pass":
        return "passed"
    missing_count = sum(1 for k in PART_KEYS if parts.get(k) == "missing")
    if parts.get("conclusion") != "pass" or parts.get("reason") != "pass" or missing_count >= 2:
        return "failed"
    return "partial"


def interview_ev_passes_strong(ev: dict[str, Any]) -> bool:
    if "corrected" in ev:
        return False
    if ev.get("type") != "interview":
        return False
    if ev.get("assistance") not in (None, "independent"):
        return False
    parts = ev.get("parts")
    if not isinstance(parts, dict):
        return False
    if any(parts.get(k) != "pass" for k in PART_KEYS):
        return False
    return ev.get("followup") == "pass" and ev.get("result") == "passed"


def ev_supports_facet_ok(ev: dict[str, Any]) -> bool:
    if "corrected" in ev:
        return False
    return ev.get("assistance") == "independent" and ev.get("result") == "passed"


# ---------------------------------------------------------------------------
# Collectors & Validators
# ---------------------------------------------------------------------------

def collect_verifications(workspace: Path, report: Report) -> dict[str, dict[str, Any]]:
    """Collect VER-NNNN records from standalone verification(s)/ dirs."""
    ver_map: dict[str, dict[str, Any]] = {}
    for folder_name in ("verification", "verifications"):
        folder = workspace / folder_name
        if not folder.is_dir():
            continue
        paths = sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml"))
        for path in paths:
            data = load_yaml_file(path, report, f"{folder_name}/{path.name}")
            if data is None:
                continue
            _extract_verifications(data, ver_map, f"{folder_name}/{path.name}")
    return ver_map


def _extract_verifications(data: Any, ver_map: dict[str, dict[str, Any]], source: str) -> None:
    if isinstance(data, list):
        for item in data:
            _extract_verifications(item, ver_map, source)
        return
    if not isinstance(data, dict):
        return
    if isinstance(data.get("id"), str) and re.fullmatch(r"VER-\d+", data["id"], re.IGNORECASE):
        ver_map[data["id"].upper()] = {"file": source, "ver": data}
    for key in ("verification", "verifications"):
        val = data.get(key)
        if val is not None:
            _extract_verifications(val, ver_map, source)


def collect_evidence(
    workspace: Path,
    protocol_ver: tuple[int, int, int],
    legacy_through: int | None,
    strict: bool,
    report: Report,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]]]:
    folder = workspace / "evidence"
    by_id: dict[str, dict[str, Any]] = {}
    by_lesson: dict[str, list[dict[str, Any]]] = {}
    ver_map = collect_verifications(workspace, report)

    if not folder.is_dir():
        report.warn("evidence/ missing; evidence checks skipped")
        return by_id, by_lesson, ver_map

    is_legacy_ws = protocol_ver < (10, 0, 0)
    paths = sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml"))

    for path in paths:
        if path.name == ".gitkeep":
            continue
        data = load_yaml_file(path, report, f"evidence/{path.name}")
        if data is None:
            continue
        if not isinstance(data, dict):
            report.error(f"evidence/{path.name} top level is not a mapping")
            continue

        _extract_verifications(data, ver_map, f"evidence/{path.name}")

        items = data.get("evidence")
        if items is None:
            items = data.get("items")
            if items is None and isinstance(data.get("id"), str):
                items = [data]
            elif items is None:
                items = []
        if not isinstance(items, list):
            report.error(f"evidence/{path.name} 'evidence' field is not a list")
            continue

        file_lesson_id = data.get("lesson_id")
        stem_match = re.fullmatch(r"L(\d+)", path.stem, re.IGNORECASE)
        file_lesson_num = int(stem_match.group(1)) if stem_match else lesson_number(str(file_lesson_id or path.stem))
        file_legacy = (
            is_legacy_ws
            or is_legacy_ev_filename(path.name)
            or (legacy_through is not None and file_lesson_num is not None and file_lesson_num <= legacy_through)
        )

        # Active v10 filename <-> lesson_id match check
        if stem_match and file_lesson_id is not None:
            expected_lid = f"L{stem_match.group(1)}"
            if str(file_lesson_id).strip().upper() != expected_lid.upper():
                msg = f"evidence/{path.name} lesson_id={file_lesson_id!r} does not match filename {expected_lid!r}"
                if file_legacy and not strict:
                    report.legacy_issue("ev_schema", path.name, strict, msg)
                else:
                    report.error(msg)
        elif stem_match and file_lesson_id is None and not file_legacy:
            report.error(f"evidence/{path.name} missing lesson_id matching {path.stem}")

        for ev in items:
            if not isinstance(ev, dict) or not ev.get("id"):
                report.warn(f"evidence/{path.name} has an evidence item without id")
                continue
            ev_id = str(ev["id"]).strip()
            if ev_id in by_id:
                report.error(
                    f"evidence/{path.name} duplicates {ev_id} also in {by_id[ev_id]['file']}"
                )
                continue
            ev_lid = str(ev.get("lesson_id") or file_lesson_id or path.stem)
            ev_lnum = lesson_number(ev_lid)
            ev_legacy = file_legacy or (
                legacy_through is not None and ev_lnum is not None and ev_lnum <= legacy_through
            )
            entry = {
                "file": f"evidence/{path.name}",
                "ev": ev,
                "lesson_id": ev_lid,
                "legacy": ev_legacy,
            }
            by_id[ev_id] = entry
            by_lesson.setdefault(ev_lid, []).append(entry)

    return by_id, by_lesson, ver_map


def check_evidence_items(
    by_id: dict[str, dict[str, Any]],
    ver_map: dict[str, dict[str, Any]],
    meta: dict[str, Any],
    protocol_ver: tuple[int, int, int],
    strict: bool,
    report: Report,
) -> None:
    is_legacy_ws = protocol_ver < (10, 0, 0)

    # Check WORKSPACE.yaml last_ev >= max(EV number)
    ev_nums = [n for ev_id in by_id if (n := parse_ev_number(ev_id)) is not None]
    if "last_ev" in meta and meta["last_ev"] is not None:
        try:
            last_ev = int(meta["last_ev"])
        except (TypeError, ValueError):
            report.error(f"WORKSPACE.yaml last_ev={meta['last_ev']!r} is not an integer")
            last_ev = None
        if last_ev is not None and ev_nums:
            max_ev = max(ev_nums)
            if last_ev < max_ev:
                msg = f"WORKSPACE.yaml last_ev={last_ev} < max EV number EV-{max_ev:04d}"
                if is_legacy_ws and not strict:
                    report.legacy_issue("last_ev", f"last_ev={last_ev}<{max_ev}", strict, msg)
                else:
                    report.error(msg)

    for ev_id, entry in sorted(by_id.items()):
        ev = entry["ev"]
        lesson = entry["lesson_id"]
        is_legacy = entry["legacy"]
        corrected = "corrected" in ev

        # type check
        ev_type = ev.get("type")
        if ev_type is not None and ev_type not in ALL_EV_TYPES:
            msg = f"{lesson} {ev_id} invalid type={ev_type!r}"
            if is_legacy and not strict:
                report.legacy_issue("ev_schema", ev_id, strict, msg)
            else:
                report.error(msg)

        # tier check (optional)
        tier = ev.get("tier")
        if tier is not None and tier not in TIERS:
            msg = f"{lesson} {ev_id} invalid tier={tier!r} (expected T1|T2|T3)"
            if is_legacy and not strict:
                report.legacy_issue("ev_schema", ev_id, strict, msg)
            else:
                report.error(msg)

        # result check
        result = ev.get("result")
        if result not in RESULTS:
            msg = f"{lesson} {ev_id} invalid result={result!r} (expected passed|partial|failed)"
            if is_legacy and not strict:
                report.legacy_issue("ev_schema", ev_id, strict, msg)
            else:
                report.error(msg)

        # assistance check
        has_assistance = "assistance" in ev and ev.get("assistance") is not None
        assistance = ev.get("assistance")
        if not has_assistance:
            msg = f"{lesson} {ev_id} missing assistance field"
            if is_legacy and not strict:
                report.legacy_issue("missing_assistance", ev_id, strict, msg)
            else:
                report.error(msg)
        else:
            valid_set = ALL_ASSISTANCE if is_legacy else V10_ASSISTANCE
            if assistance not in valid_set:
                if assistance in ALL_ASSISTANCE and not is_legacy:
                    report.warn(
                        f"{lesson} {ev_id} uses legacy assistance={assistance!r} in v10 lesson "
                        "(prefer independent|hinted|exposed)"
                    )
                else:
                    msg = f"{lesson} {ev_id} invalid assistance={assistance!r}"
                    if is_legacy and not strict:
                        report.legacy_issue("ev_schema", ev_id, strict, msg)
                    else:
                        report.error(msg)

        # Non-independent assistance cannot have result == passed (unless corrected)
        if (
            not corrected
            and has_assistance
            and assistance not in ("independent", "unknown")
            and result == "passed"
        ):
            msg = (
                f"{lesson} {ev_id} assistance={assistance} cannot have result=passed "
                "(only independent attempts pass)"
            )
            if is_legacy and not strict:
                report.legacy_issue("hinted_passed", ev_id, strict, msg)
            else:
                report.error(msg)

        # Execute / execution + passed requires valid VER-NNNN with status == passed
        if not corrected and ev_type in EXECUTION_TYPES and result == "passed":
            ver_ref = ev.get("verification_ref")
            if not isinstance(ver_ref, str) or not re.fullmatch(r"VER-\d+", ver_ref.strip(), re.IGNORECASE):
                msg = (
                    f"{lesson} {ev_id} type={ev_type} result=passed requires "
                    f"verification_ref=VER-NNNN (got {ver_ref!r})"
                )
                if is_legacy and not strict:
                    report.legacy_issue("execution_ver", ev_id, strict, msg)
                else:
                    report.error(msg)
            else:
                ver_key = ver_ref.strip().upper()
                ver_entry = ver_map.get(ver_key)
                if not ver_entry:
                    msg = f"{lesson} {ev_id} verification_ref={ver_key} not found in verification/verifications"
                    if is_legacy and not strict:
                        report.legacy_issue("execution_ver", ev_id, strict, msg)
                    else:
                        report.error(msg)
                elif ver_entry["ver"].get("status") != "passed":
                    msg = (
                        f"{lesson} {ev_id} verification_ref={ver_key} has "
                        f"status={ver_entry['ver'].get('status')!r}, expected 'passed'"
                    )
                    if is_legacy and not strict:
                        report.legacy_issue("execution_ver", ev_id, strict, msg)
                    else:
                        report.error(msg)

        # Exact Interview Rubric check
        if ev_type == "interview":
            parts = ev.get("parts")
            follow = ev.get("followup")
            parts_valid = True
            if not isinstance(parts, dict):
                parts_valid = False
                msg = f"{lesson} {ev_id} interview missing parts mapping"
                if is_legacy and not strict:
                    report.legacy_issue("interview_rubric", ev_id, strict, msg)
                else:
                    report.error(msg)
            else:
                for key in PART_KEYS:
                    val = parts.get(key)
                    if val not in PART_VALUES:
                        parts_valid = False
                        msg = f"{lesson} {ev_id} parts.{key}={val!r} not in pass|partial|missing"
                        if is_legacy and not strict:
                            report.legacy_issue("interview_rubric", ev_id, strict, msg)
                        else:
                            report.error(msg)

            follow_valid = follow in PART_VALUES
            if not follow_valid:
                msg = f"{lesson} {ev_id} interview followup={follow!r} not in pass|partial|missing"
                if is_legacy and not strict:
                    report.legacy_issue("interview_rubric", ev_id, strict, msg)
                else:
                    report.error(msg)

            if parts_valid and follow_valid and not corrected and result in RESULTS:
                expected = expected_interview_result(parts, follow)
                # If rubric would be 'passed' but assistance != independent rightly capped it at 'partial'
                capped_by_assist = (
                    expected == "passed"
                    and has_assistance
                    and assistance not in ("independent", "unknown")
                    and result == "partial"
                )
                if result != expected and not capped_by_assist:
                    msg = (
                        f"{lesson} {ev_id} interview result={result!r} mismatches rubric "
                        f"expected={expected!r} (parts={parts}, followup={follow!r})"
                    )
                    if is_legacy and not strict:
                        report.legacy_issue("interview_rubric", ev_id, strict, msg)
                    else:
                        report.error(msg)


def load_knowledge_states(workspace: Path, report: Report) -> dict[str, dict[str, Any]]:
    folder = workspace / "KNOWLEDGE-STATE"
    found: dict[str, dict[str, Any]] = {}
    if not folder.is_dir():
        report.warn("KNOWLEDGE-STATE/ missing")
        return found
    paths = sorted(folder.glob("*.yaml")) + sorted(folder.glob("*.yml"))
    for path in paths:
        data = load_yaml_file(path, report, f"KNOWLEDGE-STATE/{path.name}")
        if not isinstance(data, dict):
            if data is not None:
                report.error(f"KNOWLEDGE-STATE/{path.name} top level is not a mapping")
            continue
        ks = data.get("knowledge_state") if isinstance(data.get("knowledge_state"), dict) else data
        cap = str(ks.get("id") or path.stem).strip()
        found[cap] = {"file": f"KNOWLEDGE-STATE/{path.name}", "ks": ks}
    return found


def parse_review_queue(workspace: Path) -> tuple[bool, list[dict[str, str]]]:
    """Parse REVIEW-QUEUE.md table rows (header-aware for v10 6-col & legacy 5/6-col tables)."""
    path = workspace / "REVIEW-QUEUE.md"
    if not path.is_file():
        return False, []
    text = path.read_text(encoding="utf-8")
    rows: list[dict[str, str]] = []
    col_map: dict[str, int] = {}

    for line in text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        # Skip markdown table separator rows like |---|---|
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue

        # Detect header row to map columns dynamically (v10 6-col & legacy 5/6-col)
        if not re.fullmatch(r"RQ-\d+", cells[0], re.IGNORECASE):
            detected: dict[str, int] = {}
            for idx, raw_hdr in enumerate(cells):
                hdr = raw_hdr.strip("`").strip().lower()
                if hdr in ("id", "rq", "rq_id", "编号") and "id" not in detected:
                    detected["id"] = idx
                elif (
                    hdr in ("knowledge_id", "capability_id", "知识", "知识 id", "知识id", "能力", "能力 id")
                    or "knowledge" in hdr
                    or "知识" in hdr
                ) and "knowledge_id" not in detected:
                    detected["knowledge_id"] = idx
                elif ("facet" in hdr or "分面" in hdr) and "facet" not in detected:
                    detected["facet"] = idx
                elif (hdr in ("due", "due_date", "到期", "日期") or "due" in hdr) and "due" not in detected:
                    detected["due"] = idx
                elif hdr in ("action", "做什么", "任务", "动作") and "action" not in detected:
                    detected["action"] = idx
                elif hdr in ("status", "状态") and "status" not in detected:
                    detected["status"] = idx
            if "status" in detected or ("id" in detected and "knowledge_id" in detected):
                col_map = detected
            continue

        id_idx = col_map.get("id", 0)
        kid_idx = col_map.get("knowledge_id", 1)
        facet_idx = col_map.get("facet")
        due_idx = col_map.get("due", 3 if facet_idx is not None else 2)
        action_idx = col_map.get("action", 4 if facet_idx is not None else 3)
        status_idx = col_map.get("status")

        rq_id = cells[id_idx].upper() if id_idx < len(cells) else cells[0].upper()
        kid = cells[kid_idx].strip("`").strip() if kid_idx < len(cells) else ""
        facet = cells[facet_idx].strip("`").strip() if facet_idx is not None and facet_idx < len(cells) else ""
        due = cells[due_idx] if due_idx < len(cells) else ""
        action = cells[action_idx] if action_idx < len(cells) else ""
        if status_idx is not None and status_idx < len(cells):
            status_raw = cells[status_idx]
        elif len(cells) >= 5:
            status_raw = cells[-1]
        else:
            status_raw = ""

        status_norm = status_raw.strip("`").strip().lower()
        # Prefix-aware classification (handles done（EV-0070）, done(...), failed（...）, etc.)
        is_closed = False
        for pref in RQ_CLOSED_PREFIXES:
            if status_norm == pref or (
                status_norm.startswith(pref)
                and len(status_norm) > len(pref)
                and not status_norm[len(pref)].isalnum()
            ):
                is_closed = True
                break
        is_hibernating = (
            not is_closed
            and (
                status_norm == RQ_HIBERNATING_PREFIX
                or (
                    status_norm.startswith(RQ_HIBERNATING_PREFIX)
                    and len(status_norm) > len(RQ_HIBERNATING_PREFIX)
                    and not status_norm[len(RQ_HIBERNATING_PREFIX)].isalnum()
                )
            )
        )
        rows.append(
            {
                "id": rq_id,
                "knowledge_id": kid,
                "facet": facet,
                "due": due,
                "action": action,
                "status_raw": status_raw,
                "state": "closed" if is_closed else ("hibernating" if is_hibernating else "active"),
            }
        )
    return True, rows


def check_knowledge_states_and_rq(
    workspace: Path,
    ks_map: dict[str, dict[str, Any]],
    by_id: dict[str, dict[str, Any]],
    protocol_ver: tuple[int, int, int],
    strict: bool,
    report: Report,
) -> None:
    is_legacy_ws = protocol_ver < (10, 0, 0)
    rq_exists, rq_rows = parse_review_queue(workspace)

    # Index active (non-closed: active + hibernating) RQ rows
    active_rq_by_id: dict[str, dict[str, str]] = {}
    active_rq_by_kid: dict[str, list[str]] = {}
    active_non_hibernating = 0

    for row in rq_rows:
        if row["state"] == "closed":
            continue
        if row["state"] == "active":
            active_non_hibernating += 1
        rq_id = row["id"]
        kid = row["knowledge_id"]
        active_rq_by_id[rq_id] = row
        active_rq_by_kid.setdefault(kid, []).append(rq_id)
        if ks_map and kid not in ks_map:
            report.error(
                f"REVIEW-QUEUE {rq_id} knowledge_id={kid!r} has no KNOWLEDGE-STATE file"
            )

    if active_non_hibernating > ACTIVE_RQ_CAP:
        report.warn(
            f"REVIEW-QUEUE has {active_non_hibernating} active non-hibernating items "
            f"(cap is {ACTIVE_RQ_CAP})"
        )

    for cap, entry in sorted(ks_map.items()):
        ks = entry["ks"]
        ks_file = entry["file"]

        # Valid status / stability / expression
        status = ks.get("status")
        if status is not None and status not in KS_STATUS:
            msg = f"{ks_file} invalid status={status!r} (expected exposed|familiar|functional|transferable)"
            if is_legacy_ws and not strict:
                report.legacy_issue("ev_schema", cap, strict, msg)
            else:
                report.error(msg)

        stability = ks.get("stability")
        if stability is not None and stability not in KS_STABILITY:
            msg = f"{ks_file} invalid stability={stability!r} (expected unknown|fragile|stable)"
            if is_legacy_ws and not strict:
                report.legacy_issue("ev_schema", cap, strict, msg)
            else:
                report.error(msg)

        dims = ks.get("dimensions") if isinstance(ks.get("dimensions"), dict) else {}
        expression = ks.get("expression") if ks.get("expression") is not None else dims.get("expression")
        if expression is not None and expression not in KS_EXPRESSION:
            msg = f"{ks_file} invalid expression={expression!r} (expected untested|partial|strong)"
            if is_legacy_ws and not strict:
                report.legacy_issue("ev_schema", cap, strict, msg)
            else:
                report.error(msg)

        # Check facets
        for facet in as_list(ks.get("facets")):
            if not isinstance(facet, dict):
                continue
            fid = str(facet.get("id") or "?")
            fstate = facet.get("state")
            if fstate is not None and fstate not in FACET_STATES:
                msg = f"{ks_file} facet {fid} invalid state={fstate!r}"
                if is_legacy_ws and not strict:
                    report.legacy_issue("ev_schema", f"{cap}/{fid}", strict, msg)
                else:
                    report.error(msg)
                continue
            if fstate != "ok":
                continue

            ev_ids = [str(x).strip() for x in as_list(facet.get("evidence_ids")) if str(x).strip()]
            if not ev_ids:
                msg = f"{cap}/{fid} state=ok has empty evidence_ids"
                if is_legacy_ws and not strict:
                    report.legacy_issue("ks_facet_ok", f"{cap}/{fid}", strict, msg)
                else:
                    report.error(msg)
                continue

            loaded_entries = []
            unloaded_ids = []
            for eid in ev_ids:
                ev_entry = by_id.get(eid)
                if ev_entry:
                    loaded_entries.append(ev_entry)
                else:
                    unloaded_ids.append(eid)

            if unloaded_ids:
                report.warn(
                    f"{cap}/{fid} state=ok cites unloaded EV(s) {','.join(unloaded_ids)}; "
                    "independence not verified"
                )
            if not loaded_entries:
                continue

            if any(ev_supports_facet_ok(e["ev"]) for e in loaded_entries):
                continue

            # None of the loaded EVs is independent + passed
            all_legacy = all(e["legacy"] for e in loaded_entries)
            msg = (
                f"{cap}/{fid} state=ok but none of {','.join(ev_ids)} is "
                "assistance=independent + result=passed"
            )
            if (all_legacy or is_legacy_ws) and not strict:
                report.legacy_issue("ks_facet_ok", f"{cap}/{fid}", strict, msg)
            else:
                report.error(msg)

        # Check expression == strong
        if expression == "strong":
            cited: list[str] = []
            for facet in as_list(ks.get("facets")):
                if isinstance(facet, dict) and facet.get("id") == "interview-expression":
                    cited.extend(str(x).strip() for x in as_list(facet.get("evidence_ids")))
            for line in as_list(ks.get("evidence")):
                m = re.search(r"EV-\d+", str(line))
                if m:
                    ev_e = by_id.get(m.group(0))
                    if ev_e and ev_e["ev"].get("type") == "interview":
                        cited.append(m.group(0))
            transition = ks.get("last_transition")
            if isinstance(transition, dict):
                for eid in as_list(transition.get("reason_evidence_ids")):
                    ev_e = by_id.get(str(eid))
                    if ev_e and ev_e["ev"].get("type") == "interview":
                        cited.append(str(eid))
            # Also check any loaded interview EV for this cap
            for eid, ev_e in by_id.items():
                if ev_e["ev"].get("type") == "interview" and ev_e["ev"].get("capability_id") == cap:
                    if eid not in cited:
                        cited.append(eid)
            cited = list(dict.fromkeys(c for c in cited if c))
            loaded_interviews = [
                by_id[eid]
                for eid in cited
                if eid in by_id and by_id[eid]["ev"].get("type") == "interview"
            ]
            if not any(interview_ev_passes_strong(e["ev"]) for e in loaded_interviews):
                all_legacy = (not loaded_interviews and is_legacy_ws) or (
                    bool(loaded_interviews) and all(e["legacy"] for e in loaded_interviews)
                )
                msg = (
                    f"{cap} expression=strong has no loaded passing interview EV "
                    "(need all 4 parts=pass, followup=pass, result=passed, independent)"
                )
                if (all_legacy or is_legacy_ws) and not strict:
                    report.legacy_issue("ks_expression", cap, strict, msg)
                else:
                    report.error(msg)

        # Bidirectional review_ref check: Direction 1 (KS -> RQ)
        if rq_exists:
            raw_ref = ks.get("review_ref")
            ks_refs = [
                str(r).strip().upper()
                for r in as_list(raw_ref)
                if r is not None and str(r).strip() and str(r).strip().lower() != "null"
            ]
            for rref in ks_refs:
                rq_row = active_rq_by_id.get(rref)
                if not rq_row:
                    msg = f"{cap} review_ref={rref} is not an active item in REVIEW-QUEUE.md"
                    if is_legacy_ws and not strict:
                        report.legacy_issue("review_ref", f"{cap}->{rref}", strict, msg)
                    else:
                        report.error(msg)
                elif rq_row["knowledge_id"] != cap:
                    msg = (
                        f"{cap} review_ref={rref} points to REVIEW-QUEUE item owned by "
                        f"{rq_row['knowledge_id']!r}"
                    )
                    if is_legacy_ws and not strict:
                        report.legacy_issue("review_ref", f"{cap}->{rref}", strict, msg)
                    else:
                        report.error(msg)

            # Direction 2 (Active RQ -> KS.review_ref)
            for rq_id in active_rq_by_kid.get(cap, []):
                if rq_id not in ks_refs:
                    msg = (
                        f"REVIEW-QUEUE active {rq_id} targets {cap!r}, "
                        f"but {ks_file} review_ref={raw_ref!r} does not reference {rq_id}"
                    )
                    if is_legacy_ws and not strict:
                        report.legacy_issue("review_ref", f"{rq_id}->{cap}", strict, msg)
                    else:
                        report.error(msg)


def interview_enabled(workspace: Path) -> bool:
    mission = workspace / "MISSION.md"
    if not mission.is_file():
        return False
    text = mission.read_text(encoding="utf-8")
    section = re.search(r"(?:面试线|面试模式|Interview\s+Track)(.*?)(\n## |\Z)", text, re.S | re.I)
    if section:
        body = section.group(1)
        if "不适用" in body or re.search(r"\bnot\s+applicable\b|\boff\b", body, re.I):
            return False
        if re.search(r"S-I\d", body) or re.search(r"适用|模拟口述|模拟面|求职", body):
            return True
    for line in text.splitlines():
        if "面试线" in line and "不适用" in line:
            return False
    if re.search(r"\*\*S-I\d+", text):
        return True
    return False


def check_plans_and_caps(
    workspace: Path,
    by_lesson: dict[str, list[dict[str, Any]]],
    protocol_ver: tuple[int, int, int],
    legacy_through: int | None,
    strict: bool,
    report: Report,
) -> None:
    is_legacy_ws = protocol_ver < (10, 0, 0)
    int_on = interview_enabled(workspace)

    # Check per-lesson interaction cap on active v10 lessons
    for lesson_key, entries in sorted(by_lesson.items()):
        lnum = lesson_number(lesson_key)
        is_legacy = (
            is_legacy_ws
            or all(e["legacy"] for e in entries)
            or (legacy_through is not None and lnum is not None and lnum <= legacy_through)
        )
        scoring = [
            e["ev"]
            for e in entries
            if e["ev"].get("type") in ALL_EV_TYPES and "corrected" not in e["ev"]
        ]
        if len(scoring) > BLOCK_CAP:
            msg = f"{lesson_key} scoring interactions {len(scoring)} > {BLOCK_CAP}"
            if is_legacy and not strict:
                report.legacy_issue("plan_cap", lesson_key, strict, msg)
            else:
                report.error(msg)

    lessons_dir = workspace / "lessons"
    if not lessons_dir.is_dir():
        return
    for path in sorted(lessons_dir.glob("*.plan.md")):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            report.error(f"lessons/{path.name} unreadable: {exc}")
            continue
        lnum = lesson_number(path.name)
        is_legacy = is_legacy_ws or (legacy_through is not None and lnum is not None and lnum <= legacy_through)
        if not is_legacy and not int_on and re.search(r"(面试口述(?!：不排|：关|不排)|E-F)", text):
            report.warn(f"lessons/{path.name} interview mode is off but plan mentions oral/E-F")


def check_workspace(workspace: Path, strict: bool = False) -> Report:
    report = Report()
    if not workspace.is_dir():
        report.error(f"workspace not found: {workspace}")
        return report
    ws_file = workspace / "WORKSPACE.yaml"
    if not ws_file.is_file():
        report.error(f"WORKSPACE.yaml missing under {workspace}")
        return report

    meta = load_yaml_file(ws_file, report, "WORKSPACE.yaml")
    if not isinstance(meta, dict):
        if meta is not None:
            report.error("WORKSPACE.yaml top level is not a mapping")
        meta = {}

    raw_proto = meta.get("protocol")
    proto_ver = parse_semver(raw_proto)
    if proto_ver is None:
        if raw_proto is not None:
            report.warn(f"WORKSPACE.yaml protocol={raw_proto!r} is not semver; assuming legacy mode")
        proto_ver = (0, 0, 0)

    legacy_through: int | None = None
    if meta.get("legacy_through_lesson") is not None:
        try:
            legacy_through = int(meta["legacy_through_lesson"])
        except (TypeError, ValueError):
            report.error(
                f"WORKSPACE.yaml legacy_through_lesson={meta['legacy_through_lesson']!r} "
                "must be an integer"
            )

    by_id, by_lesson, ver_map = collect_evidence(workspace, proto_ver, legacy_through, strict, report)
    check_evidence_items(by_id, ver_map, meta, proto_ver, strict, report)
    ks_map = load_knowledge_states(workspace, report)
    check_knowledge_states_and_rq(workspace, ks_map, by_id, proto_ver, strict, report)
    check_plans_and_caps(workspace, by_lesson, proto_ver, legacy_through, strict, report)
    report.finalize_legacy_warns()
    return report


# ---------------------------------------------------------------------------
# Skill Self-Check (`--check-skill`)
# ---------------------------------------------------------------------------

_MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")


def _strip_fenced_code_blocks(text: str) -> list[tuple[int, str]]:
    """Return (1-based line_no, line) excluding fenced ``` code blocks."""
    out: list[tuple[int, str]] = []
    in_fence = False
    for idx, line in enumerate(text.splitlines(), start=1):
        if re.match(r"^\s*```", line):
            in_fence = not in_fence
            continue
        if not in_fence:
            out.append((idx, line))
    return out


def check_skill(root: Path) -> Report:
    report = Report()
    if not root.is_dir():
        report.error(f"skill directory not found: {root}")
        return report

    # 1. Verify the 5 core .md files exist
    for doc in CORE_SKILL_DOCS:
        if not (root / doc).is_file():
            report.error(f"missing core skill file: {doc}")

    # 2. Verify zero broken local .md links across all .md files in skill root & scripts/
    md_files = sorted(root.glob("*.md"))
    scripts_dir = root / "scripts"
    if scripts_dir.is_dir():
        md_files.extend(sorted(scripts_dir.glob("*.md")))

    for md_path in md_files:
        rel_src = md_path.relative_to(root).as_posix()
        try:
            text = md_path.read_text(encoding="utf-8")
        except OSError as exc:
            report.error(f"{rel_src} unreadable: {exc}")
            continue
        for line_no, line in _strip_fenced_code_blocks(text):
            # Remove inline backtick spans before matching markdown links
            cleaned = re.sub(r"`[^`]*`", "", line)
            for m in _MD_LINK_RE.finditer(cleaned):
                raw_target = m.group(1).strip().strip("<>")
                # Drop optional link title: `file.md "title"`
                target = raw_target.split()[0] if raw_target else ""
                if not target or target.startswith(("#", "http://", "https://", "mailto:", "file://")):
                    continue
                target_path = target.split("#", 1)[0]
                if not target_path.lower().endswith(".md"):
                    continue
                if any(ch in target_path for ch in ("<", ">", "*", "{", "}")):
                    continue
                resolved = (md_path.parent / target_path).resolve()
                if not resolved.is_file():
                    report.error(f"{rel_src}:{line_no} broken local markdown link: {target}")

    # 3. Verify zero leaked private strings across skill docs, assets, and scripts
    #    (skip check-workspace.py itself which defines the leak patterns)
    scan_files: list[Path] = list(md_files)
    for sub in ("assets", "scripts"):
        sub_dir = root / sub
        if not sub_dir.is_dir():
            continue
        for p in sorted(sub_dir.iterdir()):
            if not p.is_file() or p.suffix.lower() == ".md":
                continue
            if p.name == Path(__file__).name:
                continue
            if p.suffix.lower() in (".py", ".ps1", ".sh", ".js", ".css", ".html", ".yaml", ".yml", ".json", ".txt"):
                scan_files.append(p)

    for path in scan_files:
        rel = path.relative_to(root).as_posix()
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            report.error(f"{rel} unreadable: {exc}")
            continue
        for line_no, line in enumerate(text.splitlines(), start=1):
            for token in FORBIDDEN_LEAKS:
                if token in line:
                    report.error(f"{rel}:{line_no} contains leaked private string {token!r}")

    return report


# ---------------------------------------------------------------------------
# Comprehensive Self-Test Suite
# ---------------------------------------------------------------------------

def snapshot(root: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    files = sorted(p for p in root.rglob("*") if p.is_file())
    for path in files:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(path.read_bytes())
    return digest.hexdigest(), len(files)


def write_clean_v10_fixture(root: Path) -> None:
    (root / "evidence").mkdir(parents=True)
    (root / "KNOWLEDGE-STATE").mkdir()
    (root / "lessons").mkdir()
    (root / "WORKSPACE.yaml").write_text(
        "timezone: Asia/Shanghai\nprotocol: v10.0\nlast_ev: 4\nlast_session: 2026-10-25\n",
        encoding="utf-8",
    )
    (root / "MISSION.md").write_text(
        "# Mission\n\n## Interview Track\n\n- **S-I1** Explain locking cleanly\n",
        encoding="utf-8",
    )
    (root / "REVIEW-QUEUE.md").write_text(
        "# Review Queue\n\n"
        "| id | knowledge_id | due | action | status |\n"
        "|----|--------------|-----|--------|--------|\n"
        "| RQ-0001 | locking-read | 2026-10-10 | old check | done（EV-0001） |\n"
        "| RQ-0002 | locking-read | 2026-10-12 | old fail | failed（EV-0001，reason） |\n"
        "| RQ-0003 | locking-read | 2026-10-28 | boundary check | scheduled |\n",
        encoding="utf-8",
    )
    (root / "evidence" / "L0001.yaml").write_text(
        "\n".join(
            [
                'lesson_id: "L0001"',
                'capability_ids: ["locking-read"]',
                "evidence:",
                '  - id: "EV-0001"',
                '    task_id: "0001-P1"',
                '    capability_id: "locking-read"',
                '    facet_id: "range-waits"',
                '    type: "produce"',
                '    tier: "T2"',
                '    result: "passed"',
                '    source: "lesson"',
                '    assistance: "independent"',
                '    observed_at: "2026-10-25T10:00:00+08:00"',
                '    summary: "Wrote locking read independently."',
                '  - id: "EV-0002"',
                '    task_id: "0001-P2"',
                '    capability_id: "locking-read"',
                '    facet_id: "range-waits"',
                '    type: "execute"',
                '    tier: "T1"',
                '    result: "passed"',
                '    source: "lesson"',
                '    assistance: "independent"',
                '    verification_ref: "VER-0001"',
                '    summary: "Executed in sandbox."',
                '  - id: "EV-0003"',
                '    task_id: "0001-E1"',
                '    capability_id: "locking-read"',
                '    facet_id: "interview-expression"',
                '    type: "interview"',
                '    tier: "T3"',
                '    result: "passed"',
                '    source: "examiner"',
                '    assistance: "independent"',
                "    parts:",
                '      conclusion: "pass"',
                '      reason: "pass"',
                '      boundary: "pass"',
                '      example: "pass"',
                '    followup: "pass"',
                '    summary: "All four parts and followup passed."',
                '  - id: "EV-0004"',
                '    task_id: "0001-P3"',
                '    capability_id: "locking-read"',
                '    facet_id: "range-waits"',
                '    type: "diagnose"',
                '    tier: "T3"',
                '    result: "partial"',
                '    source: "lesson"',
                '    assistance: "hinted"',
                '    summary: "Needed a hint; rightly recorded as partial."',
                "verifications:",
                '  - id: "VER-0001"',
                '    status: "passed"',
                '    method: "sandbox"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    (root / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
        "\n".join(
            [
                'id: "locking-read"',
                'name: "Locking read basics"',
                'mission_ids: ["S1"]',
                'status: "functional"',
                'stability: "unknown"',
                "verified_execution: true",
                'expression: "strong"',
                "facets:",
                '  - id: "range-waits"',
                '    claim: "FOR UPDATE holds lock until commit"',
                '    state: "ok"',
                '    last_verified: "2026-10-25"',
                '    evidence_ids: ["EV-0001"]',
                '  - id: "interview-expression"',
                '    claim: "Can explain locking read cleanly"',
                '    state: "ok"',
                '    last_verified: "2026-10-25"',
                '    evidence_ids: ["EV-0003"]',
                'review_ref: "RQ-0003"',
                'last_examined: "2026-10-25"',
                "",
            ]
        ),
        encoding="utf-8",
    )


def write_legacy_v9_fixture(root: Path) -> None:
    (root / "evidence").mkdir(parents=True)
    (root / "KNOWLEDGE-STATE").mkdir()
    (root / "WORKSPACE.yaml").write_text(
        "timezone: Asia/Shanghai\nprotocol: v9.1.1\nlast_ev: 2\n",
        encoding="utf-8",
    )
    (root / "REVIEW-QUEUE.md").write_text(
        "| id | 知识 | due | action | status |\n"
        "|---|---|---|---|---|\n"
        "| RQ-0001 | old-cap | 2026-09-01 | check | done（EV-0001） |\n"
        "| RQ-0002 | old-cap | 2026-09-02 | check | failed（EV-0002，partial） |\n",
        encoding="utf-8",
    )
    (root / "evidence" / "EV-0001-lesson0001.yaml").write_text(
        "\n".join(
            [
                'lesson_id: "L0001"',
                "evidence:",
                '  - id: "EV-0001"',
                '    task_id: "0001-P1"',
                '    capability_id: "old-cap"',
                '    facet_id: "f1"',
                '    type: "prediction"',
                '    result: "passed"',
                '    source: "lesson"',
                '  - id: "EV-0002"',
                '    task_id: "0001-P2"',
                '    capability_id: "old-cap"',
                '    facet_id: "f1"',
                '    type: "interview"',
                '    result: "passed"',
                '    source: "lesson"',
                '    assistance: "light_hint"',
                "    parts:",
                '      conclusion: "pass"',
                '      reason: "pass"',
                '      boundary: "pass"',
                '      example: "failed"',
                '    followup: "missing"',
                "",
            ]
        ),
        encoding="utf-8",
    )
    (root / "KNOWLEDGE-STATE" / "old-cap.yaml").write_text(
        "\n".join(
            [
                "knowledge_state:",
                '  id: "old-cap"',
                '  status: "functional"',
                '  stability: "fragile"',
                "  dimensions:",
                '    expression: "strong"',
                "  facets:",
                '    - id: "f1"',
                '      state: "ok"',
                '      evidence_ids: ["EV-0001"]',
                "  review_ref: null",
                "",
            ]
        ),
        encoding="utf-8",
    )


def self_test() -> int:
    failures: list[str] = []

    def assert_eq(name: str, actual: Any, expected: Any) -> None:
        if actual != expected:
            failures.append(f"{name}: expected {expected!r}, got {actual!r}")

    def assert_true(name: str, cond: bool, detail: str = "") -> None:
        if not cond:
            failures.append(f"{name}: assertion failed" + (f" ({detail})" if detail else ""))

    # 1. YAML Parser edge cases
    yaml_sample = (
        "\ufeff---\r\n"
        "# full line comment\r\n"
        "url: https://example.com/docs#anchor-1 # trailing comment\r\n"
        "ref: locking-read#range-waits\r\n"
        'escaped: "say \\"hi\\" \\\\ ok"\r\n'
        "single: 'it''s fine'\r\n"
        'flow_list: ["a, b", "c", 42, true, null]\r\n'
        'flow_dict: {status: "exposed", stability: "unknown", nested: [1, 2]}\r\n'
        "literal: |\r\n"
        "  line 1 # not a comment\r\n"
        "  line 2\r\n"
        "literal_strip: |-\r\n"
        "  trimmed\r\n"
        "folded: >-\r\n"
        "  hello\r\n"
        "  world\r\n"
        "items:\r\n"
        "  -\r\n"
        "      deep_key: 123\r\n"
        "  - https://example.org/item#frag\r\n"
        "...\r\n"
    )
    parsed = parse_yaml(yaml_sample)
    assert_eq("yaml-url-anchor", parsed["url"], "https://example.com/docs#anchor-1")
    assert_eq("yaml-cap-hash-facet", parsed["ref"], "locking-read#range-waits")
    assert_eq("yaml-escaped", parsed["escaped"], 'say "hi" \\ ok')
    assert_eq("yaml-single-quote", parsed["single"], "it's fine")
    assert_eq("yaml-flow-list", parsed["flow_list"], ["a, b", "c", 42, True, None])
    assert_eq(
        "yaml-flow-dict",
        parsed["flow_dict"],
        {"status": "exposed", "stability": "unknown", "nested": [1, 2]},
    )
    assert_eq("yaml-literal", parsed["literal"], "line 1 # not a comment\nline 2\n")
    assert_eq("yaml-literal-strip", parsed["literal_strip"], "trimmed")
    assert_eq("yaml-folded", parsed["folded"], "hello world")
    assert_eq("yaml-arbitrary-indent", parsed["items"][0], {"deep_key": 123})
    assert_eq("yaml-list-url", parsed["items"][1], "https://example.org/item#frag")

    # Malformed YAML must raise
    for bad_name, bad_text in (
        ("yaml-unclosed-list", "evidence: [\n  - id: ["),
        ("yaml-tab-indent", "a:\n\tb: 1"),
        ("yaml-unclosed-dict", "a: {x: 1"),
    ):
        try:
            parse_yaml(bad_text)
            failures.append(f"{bad_name}: expected ValueError")
        except ValueError:
            pass

    # 2. Exact Interview Rubric matrix
    assert_eq(
        "rubric-passed",
        expected_interview_result(
            {"conclusion": "pass", "reason": "pass", "boundary": "pass", "example": "pass"},
            "pass",
        ),
        "passed",
    )
    assert_eq(
        "rubric-followup-missing-is-partial",
        expected_interview_result(
            {"conclusion": "pass", "reason": "pass", "boundary": "pass", "example": "pass"},
            "missing",
        ),
        "partial",
    )
    assert_eq(
        "rubric-one-missing-example-is-partial",
        expected_interview_result(
            {"conclusion": "pass", "reason": "pass", "boundary": "pass", "example": "missing"},
            "pass",
        ),
        "partial",
    )
    assert_eq(
        "rubric-two-missing-is-failed",
        expected_interview_result(
            {"conclusion": "pass", "reason": "pass", "boundary": "missing", "example": "missing"},
            "pass",
        ),
        "failed",
    )
    assert_eq(
        "rubric-reason-partial-is-failed",
        expected_interview_result(
            {"conclusion": "pass", "reason": "partial", "boundary": "pass", "example": "pass"},
            "pass",
        ),
        "failed",
    )
    assert_eq(
        "rubric-conclusion-missing-is-failed",
        expected_interview_result(
            {"conclusion": "missing", "reason": "pass", "boundary": "pass", "example": "pass"},
            "pass",
        ),
        "failed",
    )

    def run_v10(name: str, mutate, expect_errors: list[str], expect_zero_errors: bool = False, expect_warns: list[str] = ()):
        with tempfile.TemporaryDirectory(prefix="tutor-v10-") as tmp:
            root = Path(tmp)
            write_clean_v10_fixture(root)
            if mutate:
                mutate(root)
            before, n1 = snapshot(root)
            rep = check_workspace(root, strict=False)
            after, n2 = snapshot(root)
            if before != after or n1 != n2:
                failures.append(f"{name}: validator mutated workspace files!")
            if expect_zero_errors and len(rep.errors) != 0:
                failures.append(f"{name}: expected 0 errors, got {len(rep.errors)}: {rep.errors}")
            err_blob = "\n".join(rep.errors)
            warn_blob = "\n".join(rep.warns)
            for token in expect_errors:
                if token not in err_blob:
                    failures.append(f"{name}: missing expected error {token!r} in:\n{err_blob}")
            for token in expect_warns:
                if token not in warn_blob:
                    failures.append(f"{name}: missing expected warn {token!r} in:\n{warn_blob}")

    # 3. Clean v10 fixture MUST have exact 0 errors and 0 warns
    with tempfile.TemporaryDirectory(prefix="tutor-clean-") as tmp:
        root = Path(tmp)
        write_clean_v10_fixture(root)
        b1, c1 = snapshot(root)
        rep = check_workspace(root)
        b2, c2 = snapshot(root)
        assert_eq("clean-v10-readonly", (b1, c1), (b2, c2))
        assert_eq("clean-v10-zero-errors", len(rep.errors), 0)
        assert_eq("clean-v10-zero-warns", len(rep.warns), 0)

    # 4. Individual v10 error rules
    run_v10(
        "duplicate-ev",
        lambda r: (r / "evidence" / "L0002.yaml").write_text(
            'lesson_id: "L0002"\nevidence:\n  - id: "EV-0001"\n    type: "recall"\n    result: "passed"\n    assistance: "independent"\n',
            encoding="utf-8",
        ),
        ["duplicates EV-0001"],
    )
    run_v10(
        "last-ev-behind",
        lambda r: (r / "WORKSPACE.yaml").write_text("protocol: v10.0\nlast_ev: 2\n", encoding="utf-8"),
        ["last_ev=2 < max EV number EV-0004"],
    )
    run_v10(
        "lesson-id-mismatch",
        lambda r: (r / "evidence" / "L0001.yaml").write_text(
            (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace('lesson_id: "L0001"', 'lesson_id: "L0099"'),
            encoding="utf-8",
        ),
        ["does not match filename 'L0001'"],
    )
    run_v10(
        "hinted-passed",
        lambda r: (r / "evidence" / "L0001.yaml").write_text(
            (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace(
                'id: "EV-0004"\n    task_id: "0001-P3"\n    capability_id: "locking-read"\n    facet_id: "range-waits"\n    type: "diagnose"\n    tier: "T3"\n    result: "partial"',
                'id: "EV-0004"\n    task_id: "0001-P3"\n    capability_id: "locking-read"\n    facet_id: "range-waits"\n    type: "diagnose"\n    tier: "T3"\n    result: "passed"',
            ),
            encoding="utf-8",
        ),
        ["EV-0004 assistance=hinted cannot have result=passed"],
    )
    run_v10(
        "execute-missing-ver",
        lambda r: (r / "evidence" / "L0001.yaml").write_text(
            (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace('verification_ref: "VER-0001"', "verification_ref: null"),
            encoding="utf-8",
        ),
        ["EV-0002 type=execute result=passed requires verification_ref=VER-NNNN"],
    )
    run_v10(
        "execute-failed-ver",
        lambda r: (r / "evidence" / "L0001.yaml").write_text(
            (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace('status: "passed"', 'status: "failed"'),
            encoding="utf-8",
        ),
        ["verification_ref=VER-0001 has status='failed'"],
    )
    run_v10(
        "interview-rubric-mismatch",
        lambda r: (r / "evidence" / "L0001.yaml").write_text(
            (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace('followup: "pass"', 'followup: "missing"'),
            encoding="utf-8",
        ),
        ["EV-0003 interview result='passed' mismatches rubric expected='partial'"],
    )
    run_v10(
        "bidirectional-review-ref-missing-on-ks",
        lambda r: (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace('review_ref: "RQ-0003"', "review_ref: null"),
            encoding="utf-8",
        ),
        ["REVIEW-QUEUE active RQ-0003 targets 'locking-read'"],
    )
    run_v10(
        "bidirectional-review-ref-closed-rq",
        lambda r: (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace('review_ref: "RQ-0003"', 'review_ref: "RQ-0001"'),
            encoding="utf-8",
        ),
        ["locking-read review_ref=RQ-0001 is not an active item"],
    )
    run_v10(
        "rq-over-cap-warn-only",
        lambda r: (
            (r / "REVIEW-QUEUE.md").write_text(
                "| id | knowledge_id | due | action | status |\n"
                "|---|---|---|---|---|\n"
                "| RQ-0003 | locking-read | 2026-10-28 | a | scheduled |\n"
                "| RQ-0004 | locking-read | 2026-10-28 | b | scheduled |\n"
                "| RQ-0005 | locking-read | 2026-10-28 | c | scheduled |\n"
                "| RQ-0006 | locking-read | 2026-10-28 | d | scheduled |\n"
                "| RQ-0007 | locking-read | 2026-10-28 | e | scheduled |\n"
                "| RQ-0008 | locking-read | 2026-10-28 | f | hibernating |\n",
                encoding="utf-8",
            ),
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
                (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace(
                    'review_ref: "RQ-0003"',
                    'review_ref: ["RQ-0003", "RQ-0004", "RQ-0005", "RQ-0006", "RQ-0007", "RQ-0008"]',
                ),
                encoding="utf-8",
            ),
        ),
        [],
        expect_zero_errors=True,
        expect_warns=["5 active non-hibernating items (cap is 4)"],
    )
    run_v10(
        "facet-ok-without-independent-pass",
        lambda r: (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace(
                'evidence_ids: ["EV-0001"]', 'evidence_ids: ["EV-0004"]'
            ),
            encoding="utf-8",
        ),
        ["locking-read/range-waits state=ok but none of EV-0004 is assistance=independent + result=passed"],
    )
    run_v10(
        "rq-done-and-failed-prefix-not-active",
        lambda r: (r / "REVIEW-QUEUE.md").write_text(
            "| id | knowledge_id | due | action | status |\n"
            "|---|---|---|---|---|\n"
            "| RQ-0001 | deleted-cap | 2026-10-01 | old | done（EV-0001） |\n"
            "| RQ-0002 | deleted-cap-2 | 2026-10-02 | old | done(EV-0001) |\n"
            "| RQ-0004 | deleted-cap-3 | 2026-10-03 | old | failed（EV-0001，reason） |\n"
            "| RQ-0003 | locking-read | 2026-10-28 | check | scheduled |\n",
            encoding="utf-8",
        ),
        [],
        expect_zero_errors=True,
    )
    run_v10(
        "rq-v10-six-column-header-aware",
        lambda r: (
            (r / "REVIEW-QUEUE.md").write_text(
                "| id | knowledge_id | facet | due | action | status |\n"
                "|---|---|---|---|---|---|\n"
                "| RQ-0001 | locking-read | range-waits | 2026-04-08 | 补全回表判断 | done（EV-0018） |\n"
                "| RQ-0002 | locking-read | range-waits | 2026-04-09 | 换维重练 | failed（EV-0019，缺边界） |\n"
                "| RQ-0004 | locking-read | range-waits | 2026-04-10 | 久别冬眠项 | hibernating |\n"
                "| RQ-0003 | locking-read | range-waits | 2026-04-15 | 边界变式 | scheduled |\n",
                encoding="utf-8",
            ),
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
                (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace(
                    'review_ref: "RQ-0003"', 'review_ref: ["RQ-0003", "RQ-0004"]'
                ),
                encoding="utf-8",
            ),
        ),
        [],
        expect_zero_errors=True,
    )
    run_v10(
        "rq-v10-six-column-over-cap-warn",
        lambda r: (
            (r / "REVIEW-QUEUE.md").write_text(
                "| id | knowledge_id | facet | due | action | status |\n"
                "|---|---|---|---|---|---|\n"
                "| RQ-0001 | locking-read | range-waits | 2026-04-08 | a | done（EV-0001） |\n"
                "| RQ-0003 | locking-read | range-waits | 2026-04-10 | b | scheduled |\n"
                "| RQ-0004 | locking-read | range-waits | 2026-04-11 | c | scheduled |\n"
                "| RQ-0005 | locking-read | range-waits | 2026-04-12 | d | scheduled |\n"
                "| RQ-0006 | locking-read | range-waits | 2026-04-13 | e | scheduled |\n"
                "| RQ-0007 | locking-read | range-waits | 2026-04-14 | f | scheduled |\n"
                "| RQ-0008 | locking-read | range-waits | 2026-04-15 | g | hibernating |\n",
                encoding="utf-8",
            ),
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
                (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace(
                    'review_ref: "RQ-0003"',
                    'review_ref: ["RQ-0003", "RQ-0004", "RQ-0005", "RQ-0006", "RQ-0007", "RQ-0008"]',
                ),
                encoding="utf-8",
            ),
        ),
        [],
        expect_zero_errors=True,
        expect_warns=["5 active non-hibernating items (cap is 4)"],
    )
    run_v10(
        "corrected-block-suppresses-ev-error-but-not-facet-ok",
        lambda r: (
            (r / "evidence" / "L0001.yaml").write_text(
                (r / "evidence" / "L0001.yaml").read_text(encoding="utf-8").replace(
                    '    summary: "Needed a hint; rightly recorded as partial."',
                    '    summary: "System corrected."\n    corrected:\n      reason: "bookkeeping fix"',
                ).replace(
                    '    type: "diagnose"\n    tier: "T3"\n    result: "partial"',
                    '    type: "diagnose"\n    tier: "T3"\n    result: "passed"',
                ),
                encoding="utf-8",
            ),
            (r / "KNOWLEDGE-STATE" / "locking-read.yaml").write_text(
                (r / "KNOWLEDGE-STATE" / "locking-read.yaml").read_text(encoding="utf-8").replace(
                    'evidence_ids: ["EV-0001"]', 'evidence_ids: ["EV-0004"]'
                ),
                encoding="utf-8",
            ),
        ),
        ["locking-read/range-waits state=ok"],
    )
    run_v10(
        "missing-workspace-yaml",
        lambda r: (r / "WORKSPACE.yaml").unlink(),
        ["WORKSPACE.yaml missing"],
    )

    # 5. Legacy v9 non-retroactive (exit 0) vs --strict (exit 1) + read-only SHA-256
    with tempfile.TemporaryDirectory(prefix="tutor-legacy-") as tmp:
        root = Path(tmp)
        write_legacy_v9_fixture(root)
        b1, c1 = snapshot(root)
        rep_legacy = check_workspace(root, strict=False)
        rep_strict = check_workspace(root, strict=True)
        b2, c2 = snapshot(root)
        assert_eq("legacy-readonly", (b1, c1), (b2, c2))
        assert_eq("legacy-default-zero-errors", len(rep_legacy.errors), 0)
        assert_true("legacy-default-has-summary-warns", len(rep_legacy.warns) > 0, "expected legacy-compat warns")
        assert_true("legacy-strict-has-errors", len(rep_strict.errors) >= 3, str(rep_strict.errors))

    # 6. legacy_through_lesson on a v10 workspace
    with tempfile.TemporaryDirectory(prefix="tutor-lthrough-") as tmp:
        root = Path(tmp)
        write_legacy_v9_fixture(root)
        (root / "WORKSPACE.yaml").write_text(
            "protocol: v10.0\nlegacy_through_lesson: 1\nlast_ev: 2\n",
            encoding="utf-8",
        )
        rep_lt = check_workspace(root, strict=False)
        assert_eq("legacy-through-lesson-zero-errors", len(rep_lt.errors), 0)

    # 7. --check-skill on synthetic clean & leaky skill dirs
    with tempfile.TemporaryDirectory(prefix="tutor-skill-") as tmp:
        sroot = Path(tmp)
        for doc in CORE_SKILL_DOCS:
            (sroot / doc).write_text(f"# {doc}\n\nSee [SKILL.md](SKILL.md).\n", encoding="utf-8")
        rep_ok = check_skill(sroot)
        assert_eq("check-skill-clean", len(rep_ok.errors), 0)
        (sroot / "SKILL.md").write_text(
            "# SKILL\n\nBroken [link](DOES-NOT-EXIST.md)\nLeak: " + FORBIDDEN_LEAKS[0] + "\n",
            encoding="utf-8",
        )
        rep_bad = check_skill(sroot)
        blob_bad = "\n".join(rep_bad.errors)
        assert_true("check-skill-broken-link", "broken local markdown link" in blob_bad, blob_bad)
        assert_true("check-skill-leak", "leaked private string" in blob_bad, blob_bad)

    # 8. CLI --help exits 0 (capture output cleanly) & --format json works
    parser = build_arg_parser()
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            parser.parse_args(["--help"])
    except SystemExit as exc:
        assert_eq("cli-help-exit-0", exc.code, 0)
    assert_true("cli-help-output", "check-workspace.py" in buf.getvalue())

    with tempfile.TemporaryDirectory(prefix="tutor-json-") as tmp:
        root = Path(tmp)
        write_clean_v10_fixture(root)
        jbuf = io.StringIO()
        with contextlib.redirect_stdout(jbuf):
            rc = check_workspace(root).emit(fmt="json", target=str(root))
        assert_eq("json-emit-rc", rc, 0)
        payload = json.loads(jbuf.getvalue())
        assert_eq("json-emit-ok", payload["ok"], True)
        assert_eq("json-emit-errors", payload["errors"], [])

    if failures:
        print("SELF-TEST FAIL")
        for f in failures:
            print("  - " + f)
        return 1
    print("SELF-TEST PASS")
    return 0


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="check-workspace.py",
        description="Read-only Tutor v10 workspace and skill validator.",
    )
    parser.add_argument(
        "workspace_root",
        nargs="?",
        default=None,
        help="Path to workspace directory (auto-discovered if omitted).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in validator & parser self-test suite.",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat legacy v9 compatibility issues as ERROR instead of WARN.",
    )
    parser.add_argument(
        "--errors-only",
        action="store_true",
        help="Suppress WARN messages from output.",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Output format (default: text).",
    )
    parser.add_argument(
        "--check-skill",
        action="store_true",
        help="Validate the Tutor skill directory (core docs, local links, zero private leaks).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test()

    if args.check_skill:
        target = Path(args.workspace_root).resolve() if args.workspace_root else skill_root()
        if not target.is_dir():
            print(f"ERROR skill directory not found: {target}", file=sys.stderr)
            return 2
        rep = check_skill(target)
        return rep.emit(fmt=args.format, errors_only=args.errors_only, target=str(target))

    workspace, err = discover_workspace(args.workspace_root)
    if err or workspace is None:
        if args.format == "json":
            print(json.dumps({"target": args.workspace_root or "", "ok": False, "errors": [err], "warns": []}, ensure_ascii=False, indent=2))
        else:
            print(f"ERROR {err}", file=sys.stderr)
        return 2

    rep = check_workspace(workspace, strict=args.strict)
    return rep.emit(fmt=args.format, errors_only=args.errors_only, target=str(workspace))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
