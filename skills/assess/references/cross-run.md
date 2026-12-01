Reference for `/assess` (`SKILL.md`, relative to this skill dir). Read at Step 3.5.

# Cross-run context (Step 3.5)

Before the report is written, check what changed since the last run (the findings-writer renders this into the report's diff section):

```bash
jq '.diff, .diff_detail' "$REPO_ROOT/.assess/run-context.json"
```

If `prior` was None (first run), skip this section in the report.

**Check `diff_reliable` first.** The reliability check is schema- and version-aware, not a blunt exact-version match: a MINOR/PATCH plugin bump keeps `diff_reliable: true` and the trend armed, but the diff is voided (`diff_reliable: false`, with `diff_version_note` naming the cause) when the stats `schema_version` changed, a complexity backend moved (`lizard`/`scc` version delta - the note names the tool), the prior snapshot never stamped a version, or the plugin MAJOR version changed. A MAJOR bump also sets `diff_trend_reset: true` - the report renders an explicit "Trend baseline reset" disclosure so a suppressed diff isn't misread as an unchanged run. **Suppress the "What Changed Since Last Run" section** whenever `diff_reliable` is false and surface the `diff_version_note` (as the deterministic renderer already does) rather than the transition lists. Otherwise, populate the section:

- **Graduated** (good): list paths from `diff_detail.graduated` - hotspots this run scored that fell out of the top list
- **Retired** (neither good nor bad): list paths from `diff_detail.retired`, with `moved_to` where set - the path is no longer tracked, so it was moved or deleted. Never call these graduated
- **Not measured** (unknown): list paths from `diff_detail.not_measured` - the file is still there but this run did not score it. Never call these graduated
- **Regressed** (bad): list paths from `diff_detail.regressed` with their `max_fn_ccn_delta` / `ccn_delta` / `commits_delta`. A file regresses when its worst function's ccn rose, when its summed ccn rose by more than its worst function fell, or - with the worst function flat or unmeasured (`max_fn_ccn_delta: null`, e.g. scc-scored files) - when its summed ccn rose or it grew >50 LOC across >2 commits
- **Restructured** (good): list paths from `diff_detail.restructured` - summed ccn rose but the worst function fell by at least as much, the trace of splitting a function into named helpers. Never call these regressions: the sum rises because each extracted helper adds its own +1
- **New** (watch): list paths from `diff_detail.new`
- **Persistent** (structural debt if N runs in a row): list paths from `diff_detail.persistent`

The wiki files at `.assess/index.md` and `.assess/hotspots/*.md` are already updated by `assess_core.py` - you don't need to write them. You only write the prose summary in `assess-report.md`.
