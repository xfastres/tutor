#!/usr/bin/env bash
# Link the Tutor v10 skill into folders scanned by common AI coding agents.
#
# Default targets (user level):
#   ~/.agents/skills/tutor       Cursor, Codex, Antigravity (.agents/skills standard)
#   ~/.claude/skills/tutor       Claude Code
#   ~/.codex/skills/tutor        Codex CLI
#
# Options:
#   --cursor        Also ~/.cursor/skills/tutor (and DIR/.cursor/skills/tutor with --project)
#   --antigravity   Also ~/.gemini/antigravity/skills/tutor (+ ~/.gemini/config/skills/tutor if present)
#   --all           Default + --cursor + --antigravity
#   --project DIR   Also DIR/.agents/skills/tutor and DIR/.claude/skills/tutor
#   --check         Read-only status check (ok|self|missing|conflict|broken)
#   --dry-run       Preview actions with zero filesystem mutations
#   --uninstall     Remove ONLY symlinks whose target resolves to this skill directory
#   -h, --help      Show usage and exit 0
#
# Exit codes:
#   0  Success (or all targets ok/self under --check)
#   1  Conflict, broken link, error, or missing target under --check
#   2  Invalid arguments, missing SKILL.md, or invalid --project path
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: install.sh [--cursor] [--antigravity] [--all] [--project DIR] [--check] [--dry-run] [--uninstall] [--help]

Targets:
  Default:        ~/.agents/skills/tutor, ~/.claude/skills/tutor, ~/.codex/skills/tutor
  --cursor        Add ~/.cursor/skills/tutor (and DIR/.cursor/skills/tutor with --project)
  --antigravity   Add ~/.gemini/antigravity/skills/tutor (+ ~/.gemini/config/skills/tutor if config dir exists)
  --all           Include default + --cursor + --antigravity
  --project DIR   Add DIR/.agents/skills/tutor, DIR/.claude/skills/tutor (+ .cursor if --cursor/--all)

Modes:
  --check         Read-only status (ok|self|missing|conflict|broken); exit 0 iff all ok/self
  --dry-run       Preview actions with zero filesystem mutations
  --uninstall     Remove ONLY symlinks pointing to this skill directory
  -h, --help      Show this message and exit 0
EOF
}

USE_CURSOR=0
USE_ANTIGRAVITY=0
PROJECT=""
HAS_PROJECT=0
CHECK=0
DRY_RUN=0
UNINSTALL=0

while [ $# -gt 0 ]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    --cursor)
      USE_CURSOR=1
      ;;
    --antigravity)
      USE_ANTIGRAVITY=1
      ;;
    --all)
      USE_CURSOR=1
      USE_ANTIGRAVITY=1
      ;;
    --project)
      if [ $# -lt 2 ]; then
        echo "ERROR --project requires a directory" >&2
        exit 2
      fi
      HAS_PROJECT=1
      PROJECT="$2"
      shift
      ;;
    --project=*)
      HAS_PROJECT=1
      PROJECT="${1#*=}"
      ;;
    --check)
      CHECK=1
      ;;
    --dry-run)
      DRY_RUN=1
      ;;
    --uninstall)
      UNINSTALL=1
      ;;
    *)
      echo "ERROR unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
  shift
done

if [ "$CHECK" -eq 1 ] && [ "$UNINSTALL" -eq 1 ]; then
  echo "ERROR --check and --uninstall cannot be combined" >&2
  exit 2
fi

SRC="$(cd "$(dirname "$0")/.." && pwd -P)"
if [ ! -f "$SRC/SKILL.md" ]; then
  echo "ERROR SKILL.md not found next to scripts/: $SRC" >&2
  exit 2
fi

# Resolve canonical path of an existing dir/symlink target without failing under set -e
resolve_existing_dir() {
  local p="$1"
  (cd "$p" 2>/dev/null && pwd -P) || return 1
}

# Canonicalize a path even if its leaf does not exist yet (parent may exist)
canonical_target_path() {
  local p="$1"
  local dir base resolved_dir
  dir="$(dirname "$p")"
  base="$(basename "$p")"
  if resolved_dir="$(resolve_existing_dir "$dir")"; then
    printf '%s/%s\n' "${resolved_dir%/}" "$base"
  else
    printf '%s\n' "${p%/}"
  fi
}

TARGETS=()
add_target() {
  local cand="$1"
  local existing
  for existing in "${TARGETS[@]+"${TARGETS[@]}"}"; do
    if [ "$existing" = "$cand" ]; then
      return 0
    fi
  done
  TARGETS+=("$cand")
}

add_target "$HOME/.agents/skills/tutor"
add_target "$HOME/.claude/skills/tutor"
add_target "$HOME/.codex/skills/tutor"

if [ "$USE_CURSOR" -eq 1 ]; then
  add_target "$HOME/.cursor/skills/tutor"
fi

if [ "$USE_ANTIGRAVITY" -eq 1 ]; then
  add_target "$HOME/.gemini/antigravity/skills/tutor"
  if [ -d "$HOME/.gemini/config" ]; then
    add_target "$HOME/.gemini/config/skills/tutor"
  fi
fi

if [ "$HAS_PROJECT" -eq 1 ]; then
  trimmed="${PROJECT#"${PROJECT%%[![:space:]]*}"}"
  trimmed="${trimmed%"${trimmed##*[![:space:]]}"}"
  if [ -z "$trimmed" ] || [ ! -d "$PROJECT" ]; then
    echo "ERROR --project requires a non-empty existing directory: $PROJECT" >&2
    exit 2
  fi
  PROJ="$(cd "$PROJECT" && pwd -P)"
  add_target "$PROJ/.agents/skills/tutor"
  add_target "$PROJ/.claude/skills/tutor"
  if [ "$USE_CURSOR" -eq 1 ]; then
    add_target "$PROJ/.cursor/skills/tutor"
  fi
fi

HAD_ERROR=0

for t in "${TARGETS[@]}"; do
  canon_t="$(canonical_target_path "$t")"

  # Self-target guard: target path IS the skill source itself
  if [ "$canon_t" = "$SRC" ] || { [ -d "$t" ] && [ ! -L "$t" ] && [ "$(resolve_existing_dir "$t" || true)" = "$SRC" ]; }; then
    if [ "$UNINSTALL" -eq 1 ]; then
      echo "self     $t (source directory, not touched)"
    else
      echo "self     $t"
    fi
    continue
  fi

  # Classify state: ok | broken | conflict-link | conflict-dir | missing
  state="missing"
  link_resolved=""
  link_raw=""

  if [ -L "$t" ]; then
    link_raw="$(readlink "$t" || true)"
    if [ ! -e "$t" ]; then
      state="broken"
    else
      link_resolved="$(resolve_existing_dir "$t" || true)"
      if [ "$link_resolved" = "$SRC" ]; then
        state="ok"
      else
        state="conflict-link"
      fi
    fi
  elif [ -e "$t" ]; then
    state="conflict-dir"
  fi

  if [ "$CHECK" -eq 1 ]; then
    case "$state" in
      ok)            echo "ok       $t -> $link_resolved" ;;
      missing)       echo "missing  $t"; HAD_ERROR=1 ;;
      broken)        echo "broken   $t -> $link_raw"; HAD_ERROR=1 ;;
      conflict-link) echo "conflict $t -> ${link_resolved:-$link_raw} (different source)"; HAD_ERROR=1 ;;
      conflict-dir)  echo "conflict $t (real folder)"; HAD_ERROR=1 ;;
    esac
    continue
  fi

  if [ "$UNINSTALL" -eq 1 ]; then
    case "$state" in
      ok)
        if [ "$DRY_RUN" -eq 1 ]; then
          echo "[dry-run] remove  $t"
        else
          rm "$t"
          echo "removed  $t"
        fi
        ;;
      broken)
        echo "skip     $t -> $link_raw (broken link to other target, not touched)"
        ;;
      conflict-link)
        echo "skip     $t -> ${link_resolved:-$link_raw} (different source, not touched)"
        ;;
      conflict-dir)
        echo "skip     $t (real folder, not touched)"
        ;;
      missing)
        echo "absent   $t"
        ;;
    esac
    continue
  fi

  # Default install mode
  case "$state" in
    ok)
      echo "ok       $t"
      ;;
    broken)
      echo "broken   $t -> $link_raw (remove it first)"
      HAD_ERROR=1
      ;;
    conflict-link)
      echo "conflict $t -> ${link_resolved:-$link_raw} (different source; remove it first)"
      HAD_ERROR=1
      ;;
    conflict-dir)
      echo "conflict $t (real folder; move it away first)"
      HAD_ERROR=1
      ;;
    missing)
      if [ "$DRY_RUN" -eq 1 ]; then
        echo "[dry-run] link    $t -> $SRC"
      else
        mkdir -p "$(dirname "$t")"
        ln -s "$SRC" "$t"
        echo "linked   $t -> $SRC"
      fi
      ;;
  esac
done

if [ "$CHECK" -eq 0 ] && [ "$UNINSTALL" -eq 0 ] && [ "$DRY_RUN" -eq 0 ] && [ "$HAD_ERROR" -eq 0 ]; then
  echo
  echo "Invoke with: /tutor 继续   (or: 用 tutor skill，继续)"
  echo "If an agent does not list the skill, tell it: 读 $SRC/SKILL.md"
fi

if [ "$HAD_ERROR" -ne 0 ]; then
  exit 1
fi
exit 0
