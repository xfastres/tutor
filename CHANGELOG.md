# Changelog

All notable changes to **Tutor** are documented in this file.

## [v10.0.0] - 2026-12-31

### Architecture & Token Hygiene
- **85%+ Context Reduction**: Consolidated 20 fragmented Markdown files (~196 KB) into 5 cleanly partitioned, single-source-of-truth files (~26 KB total; 1–2 files loaded per typical session): `SKILL.md`, `TEACHING-ENGINE.md`, `STATE-AND-MEMORY.md`, `INTERVIEW-MODE.md`, and `HTML-AND-TOOLS.md`.
- **Zero-Contradiction State Model**:
  - Decoupled `assistance` (`independent | hinted | exposed`) from `source` (`lesson | examiner | review | transfer_reuse | mock`), resolving the v9 deadlock between in-lesson teaching and independent progression while keeping Retrieval Fluency distinct from Storage Strength (`stability: unknown → stable`).
  - Removed 6 redundant `KNOWLEDGE-STATE` `dimensions`; streamlined `evidence/LNNNN.yaml` to 5 types (`recall | produce | diagnose | execute | interview`) plus optional `tier` (`T1 | T2 | T3`).
  - Unified deterministic 4-part Interview Mode rubric (`passed` / `partial` / `failed`) across docs and validator.
- **Sanitized & Domain-Agnostic**: Removed all hardcoded domain/environment examples across skill docs and scripts; added MIT `LICENSE`, expanded `.gitignore`, and enforced LF/CRLF policy in `.gitattributes`.

### Pedagogy: The 7-Step Learning Flywheel
- **First-Principles Decomposition**: New-topic onboarding (`我想学 X`) now runs a 2-minute decomposition into 5–10 observable sub-skills (`S1..Sn`) and proposes the highest-leverage entry chunk.
- **3-Tier Output System (`T1` / `T2` / `T3`) & 60%–80% Sweet-Spot Calibration**: `T2` key-line fill-in-the-blank becomes the generative default (~70% less mechanical typing), `T1` full production is capped at ≤1 per session, and `T3` short-phrase/critique/Feynman checks cover mechanisms and warm-ups.
- **Auto-Detected Long-Hiatus Return (`RETURN` Mode)**: Automatically activates when `today - last_session >= 14 days` — zero-guilt opening, automatic debt hibernation (`hibernating`, thaw ≤1/session), and Day-1 guardrails (0 T1, 0 formal Examiner, 0 Mock).
- **2× Failure Plateau Breaker**: Hard rule forbidding a 3rd identical drill after 2 failures; mandates switching across 5 orthogonal dimensions (Slow-Motion Trace, Bug-Spotting, Single-Variable Counter-Example, Gold-Standard Diff + unscored micro-blank, Constraint Flip) before parking as `REPAIR:`.
- **Feynman Plain-Language Check & Unknowns Notebook**: Added lightweight T3 jargon-free checks and a positive `## 未知笔记本（Unknowns）` section in `NOTES.md`.
- **Adaptive Spacing Ladder**: Formalized the `1d → 3d → 7d → 30d` spacing baseline alongside the 2-Channel Memory model and active queue cap (≤4).

### Tooling & Interactive HTML Frontend
- **New Canonical Validator (`scripts/check-workspace.py`)**: Zero-dependency Python 3.9+ read-only validator with `argparse` CLI (`--self-test`, `--strict`, `--errors-only`, `--format text|json`, `--check-skill`), full pure-Python YAML parser, Semver protocol parsing, non-retroactive legacy v9.x compatibility (`legacy_through_lesson`), and backward-compatible `scripts/check-gates.py` shim.
- **Cross-Agent Installers (`scripts/install.ps1` & `scripts/install.sh`)**: Added `--antigravity` / `-Antigravity`, `--all` / `-All`, `--check`, `--dry-run`, `--help`, self-target guards, and target-verified safe uninstall.
- **Tufte-Inspired Calm Craft UI & `.cloze` Widget (`assets/`)**: Refined `lesson.css` (warm paper light / calm ink dark, `:is(body, main)` selector compatibility, `.table-wrap` responsive scrolling), added Tier 2 `.cloze` interactive fill-in-the-blank widget in `practice.js`, fixed `details.answer` overwrite & `file://` clipboard fallback, and normalized `theme.js` line endings with locale-aware toggle labels.

---

## [v9.5.1] - 2026-10

- Pure structural trim without behavior changes: deduplicated rule summaries across core docs, moved migration notes out of daily path, and removed inline version tags.

## [v9.5.0] - 2026-10

- **One Primary Table per Lesson**: Shared one table/context across explanation and P1–P4, generating new tasks by varying decisive variables rather than switching schemas.
- Required explicit reason when real-context examples cannot be used; added one-time local sandbox proposal after 2 consecutive sessions without behavioral verification.
- Capped oral interview practice at 1 per lesson (default at E-F; rotates to opening only on decayed R0 facet or prior oral failure).

## [v9.4.1] - 2026-10

- Streamlined explicit-intent openings (state last win and proceed directly without option menus).
- Aligned Examiner task counts with teaching depth (`micro` / `standard` / `deep`) and narrowed `deep` escalation to concurrency/locking/production trade-offs or active `S-I*` capabilities.

## [v9.4.0] - 2026-10

- **Teaching Over Testing**: Made Interview Mode opt-in (off by default); refined entry routing so ambiguous prompts never trigger surprise exams.
- Introduced explicit teaching depths (`micro` / `standard` / `deep`) and split 15-minute sessions into Check-in vs. Short New Concept.

## [v9.3.0] - 2026-10

- **Retention & Return Experience**: Introduced Win-First opening (last achievement before optional debt), 2–3 timed choices, Real Context section in `MISSION.md`, unscored appetizer predictions, 15-minute check-in tier, and peak-middle / win-end pacing.
- Added cross-agent symlink/junction installers (`scripts/install.ps1` and `scripts/install.sh`).

## [v9.2.0] - 2026-10

- **Response-Cost Management**: Enforced one question per turn, explicit pass-line contracts (`过线：…`), immediate credit for passed items, max 1 unseen-variant retry after ≤200-char remediation, zero-penalty `learner_stop`, and non-retroactive rule updates.
- Added quiet bookkeeping self-correction without re-testing the learner.

## [v9.1.2] - 2026-10

- Consolidated scored interaction limits into a single source of truth and introduced the first read-only workspace validation script (`scripts/check-gates.py`).

## [v9.1.1] - 2026-10

- Resolved audit edge cases around oral scoring, fixed 5-question Mock Interview structure, prioritized `decayed` facets in opening review, and prevented explanations from leaking scored task conclusions.

## [v9.1.0] - 2026-10

- **Explain-then-Practice**: Split `NEW_CONCEPT` (Teaching Block first) from `PRACTICE`/`REVIEW`, added the 7-element Teaching Block contract, introduced the opt-in Interview Bank pipeline, spiral `used_in` reuse, per-lesson batched `evidence/LNNNN.yaml`, and separate Explain vs. Review HTML pages.

## [v9.0.0] - 2026-10

- Renamed skill from `teach` to `tutor`; introduced dialogue-first delivery, `.plan.md` sidecar files, facet-level stability decay, 2-channel review architecture, and read-only execution hygiene.

## [v8.0 – v8.6.1] - 2026-09

- Introduced end-of-lesson Examiner, adaptive spaced review, interleaved reuse, Evidence protocol, honest execution & hint thresholds, and responsive/printable HTML theme assets.

## [v5.0 – v7.0] - 2026-08

- Established core persistent workspace (`MISSION.md`, `REVIEW-QUEUE.md`, `assets/lesson.css`), semantic verification over keyword matching, 3–6 step practice ladder, and session closing checklists.
