<!-- assess:run_id=20261129115739-cca11864 artifact_schema_version=1.44.0 -->
# Hotspot: `skills/assess/scripts/complexity-treemap.py`

_First flagged: 2026-05-31. Last seen: 2026-11-29. Status: regressed._

## Current metrics

| Metric | Value |
|--------|-------|
| LOC | 799 |
| Cyclomatic complexity (file aggregate) | 206 |
| Worst function | `write_stats` (16) |
| Commits in churn window | 89 |
| Has test file | yes |

## History across runs

| Run date | Run | LOC | CCN | Commits | Status |
|----------|-----|-----|-----|---------|--------|
| 2026-09-19 | - | 788 | 199.0 | 22 | regressed |
| 2026-10-07 | f520a0c5 | 795 | 200 | 25 | regressed |
| 2026-10-07 | e950cb1b | 817 | 204 | 26 | regressed |
| 2026-10-07 | 4ace52ea | 846 | 214 | 29 | regressed |
| 2026-10-08 | 417634ee | 848 | 214 | 31 | persistent |
| 2026-10-08 | d0c68d2e | 848 | 214 | 32 | persistent |
| 2026-10-08 | de900b5c | 847 | 214 | 33 | persistent |
| 2026-10-08 | 32cb78d4 | 847 | 214 | 33 | persistent |
| 2026-10-11 | 0d249381 | 847 | 214 | 34 | persistent |
| 2026-11-20 | 2e2af36e | 818 | 201 | 45 | persistent |
| 2026-11-20 | d1e8fc2e | 818 | 201 | 49 | persistent |
| 2026-11-24 | 7fa74e4a | 808 | 203 | 81 | regressed |
| 2026-11-29 | cca11864 | 799 | 206 | 89 | regressed |

## Briefing for editing this file

Use this briefing when about to modify `skills/assess/scripts/complexity-treemap.py`:

Hotspot (regressed). 799 LOC, aggregate cyclomatic complexity 206 (worst function `write_stats` 16), 89 commits in churn window. (Briefing refined by LLM via assess_finalize - see Suggested actions below.)

## Suggested actions

This file is flagged but outside this run's Top 3. See the report's Top 3 Actions, or run a focused /assess pass for file-specific guidance.
