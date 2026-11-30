"""Write this run's wiki: the hotspot pages, index.md and the log.md entry.

The deterministic half of the compounding ``.assess/`` wiki. Pages carry
placeholders the LLM fills later through ``assess_finalize``. The core briefing
claims no model refinement: finalize rewrites only the actions it is handed (#1777).

Writes this run's wiki through `wiki_writer`: `write_run_wiki` writes a page per current
top hotspot (status from the stats diff, first-flagged date, the `Has test file` row
from `_has_sibling_test`, marker debt and accretion in the briefing; "Stale promissory
markers: not run under profile <name>" when a scan plan left that scan out, #1268), retires orphan and
excluded-before-finalize pages, stamps and indexes the hotspots that left the top list (graduated, not
measured or retired, #1774), saves `first-flagged.json`, replaces a superseded unfinalized log entry and
appends this run's (opening with the `since_last_run` bullets when given, #1083),
then verifies the log chain. The hot-file test index comes in as
`hot_test_index`, built once by the scan table and shared with `test_focus`. It
returns a `RunWiki` (the retired and dropped paths, the chain verdict) for
`run_publish.publish_run` to copy into run-context.json. Tests: `tests/test_run_wiki.py`,
`tests/test_sibling_tests.py`, `tests/test_log_supersede.py`.
"""

from __future__ import annotations

from collections.abc import Callable
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from lib.artifact_schema import ARTIFACT_SCHEMA_VERSION
from lib.testing.sibling_tests import TestIndex, has_sibling_test, shared_name_keys
from lib.testing.test_focus import hot_file_is_test
from lib.complexity.stats_diff import StatsDiff, hotspot_commits
from lib.report.hotspot_pages import (
    GRADUATED_STATUS,
    NOT_MEASURED_STATUS,
    retired_status,
    stamp_departed,
)
from lib.report.wiki_state import (
    drop_superseded_log_entry,
    retire_excluded_unfinalized,
    save_first_flagged,
    sweep_superseded_history,
)
from lib.report.wiki_writer import (
    LOG_PLACEHOLDER,
    UNFINALIZED_ACTIONS_POINTER,
    find_log_entry,
    read_log_entries,
    rewrite_log_entry,
    HotspotEntry,
    LogEntry,
    append_log_entry,
    format_ccn,
    prune_orphan_hotspots,
    read_hotspot_page_entries,
    write_hotspot_page,
    write_index,
    verify_log_chain,
)


def _has_sibling_test(
    repo_root: Path, rel_path: str, shared_names: frozenset[str] = frozenset(),
    index: TestIndex | None = None,
) -> bool | None:
    """Best-effort: does this file have a test file?

    Delegates to ``lib.testing.sibling_tests.has_sibling_test``, the one resolver the
    ``test_focus`` signal also reads, so the hotspot page's ``Has test file`` row
    and the focus table agree. ``True``/``False`` from a filesystem check of the
    naming idioms (``foo.ts`` next to ``foo.test.ts``, ``FooTest.java``, an
    adjacent ``__tests__/``, a mirrored ``tests/`` tree, ..., or a test file
    that imports it, as a split test does); ``None`` only when
    the file isn't on disk (a since-deleted path in a stats snapshot).

    A hot file that is itself a test credits itself; one only named like a test
    (a library module such as ``lib/testing/test_focus.py`` that defines no test)
    is source and needs a real test, as in the focus table (``hot_file_is_test``,
    #1859).
    """
    return has_sibling_test(repo_root, rel_path, shared_names, index,
                            self_credit=hot_file_is_test(rel_path, repo_root))


def _marker_debt_sentence(debt: dict[str, Any] | None) -> str:
    """One briefing sentence accusing a hotspot of its own stale promises, or saying the scan
    did not run (``{"not_run": "not run under profile citizen"}``, #1268): never none."""
    if not debt:
        return ""
    if "not_run" in debt:
        return f"Stale promissory markers: {debt['not_run']}. "
    families = ", ".join(debt["families"])
    return (
        f"Carries {debt['count']} stale promissory marker(s) "
        f"({families}; oldest survived {debt['max_survived']} edits to this file). "
    )


def _hotspot_status_map(diff: StatsDiff) -> dict[str, str]:
    """Which ranked paths are new, regressed, restructured, persistent."""
    status_map: dict[str, str] = {}
    for h in diff.new:
        status_map[h.path] = "new"
    for h in diff.regressed:
        status_map[h.path] = "regressed"
    for h in diff.restructured:
        status_map[h.path] = "restructured"
    for h in diff.persistent:
        status_map[h.path] = "persistent"
    return status_map


def _write_current_hotspot_page(
    h: dict[str, Any], *, assess_dir: Path, repo_root: Path, run_date: str, run_id: str,
    status_map: dict[str, str], first_flagged_map: dict[str, str],
    hot_shared_names: frozenset[str], hot_test_index: TestIndex | None,
    marker_debt_by_file: dict[str, Any], accretion_by_file: dict[str, Any],
) -> HotspotEntry:
    """Write one current top hotspot's wiki page and return its index entry.

    Mutates ``first_flagged_map`` when the path has no recorded date yet.
    """
    path = h["path"]
    # Preserve the original first_flagged date across runs. A path missing
    # from the map is either genuinely new this run (stamp today) or it was
    # present in the prior snapshot but we have no recorded date - e.g. the
    # prior stats were seeded without first-flagged.json. In the latter case
    # it predates this run, so an honest "unknown" beats a wrong today.
    if path not in first_flagged_map:
        first_flagged_map[path] = (
            run_date if status_map.get(path) == "new" else "unknown"
        )
    first_flagged = first_flagged_map[path]
    status = status_map.get(path, "active")
    commits = hotspot_commits(h)
    loc = h.get("loc", 0)
    ccn = h.get("ccn", 0)
    max_fn_ccn = h.get("max_fn_ccn")
    max_fn_name = h.get("max_fn_name")
    worst_fn = (
        f" (worst function `{max_fn_name}` {format_ccn(max_fn_ccn)})"
        if max_fn_ccn is not None and max_fn_name else ""
    )
    entry = HotspotEntry(
        path=path,
        first_flagged=first_flagged,
        last_seen=run_date,
        status=status,
        ccn=ccn,
        loc=loc,
    )
    write_hotspot_page(
        assess_dir,
        path=path,
        first_flagged=first_flagged,
        last_seen=run_date,
        status=status,
        loc=loc,
        ccn=ccn,
        commits=commits,
        has_tests=_has_sibling_test(repo_root, path, hot_shared_names,
                                    hot_test_index),
        briefing=(
            f"Hotspot ({status}). "
            f"{loc} LOC, "
            f"aggregate cyclomatic complexity {format_ccn(ccn)}{worst_fn}, "
            f"{commits} commits in churn window. "
            + _marker_debt_sentence(marker_debt_by_file.get(path))
        ).rstrip(),
        actions=UNFINALIZED_ACTIONS_POINTER,
        accretion_data=accretion_by_file.get(path),
        run_id=run_id,
        schema_version=ARTIFACT_SCHEMA_VERSION,
        max_fn_ccn=max_fn_ccn,
        max_fn_name=max_fn_name,
    )
    return entry


def _write_current_hotspot_pages(
    current: dict[str, Any], *, assess_dir: Path, repo_root: Path, run_date: str,
    run_id: str, status_map: dict[str, str], first_flagged_map: dict[str, str],
    superseded: dict[str, Any] | None, marker_debt_by_file: dict[str, Any],
    accretion_by_file: dict[str, Any], hot_test_index: TestIndex | None,
) -> list[HotspotEntry]:
    """Write a page per current top hotspot; return the entries.

    Sweeps the superseded run's history before the first page is written.
    """
    hotspot_entries: list[HotspotEntry] = []
    # Same flat-tree disambiguation the test_focus block applies to these files.
    hot_shared_names = shared_name_keys(
        h["path"] for h in current.get("top_hotspots", []))
    sweep_superseded_history(assess_dir, superseded)
    for h in current.get("top_hotspots", []):
        hotspot_entries.append(_write_current_hotspot_page(
            h, assess_dir=assess_dir, repo_root=repo_root, run_date=run_date,
            run_id=run_id, status_map=status_map,
            first_flagged_map=first_flagged_map,
            hot_shared_names=hot_shared_names, hot_test_index=hot_test_index,
            marker_debt_by_file=marker_debt_by_file,
            accretion_by_file=accretion_by_file,
        ))
    return hotspot_entries


def _departed_hotspot_entries(
    assess_dir: Path, diff: StatsDiff, current: dict[str, Any],
    first_flagged_map: dict[str, str], run_date: str,
) -> list[HotspotEntry]:
    """Index entries for the hotspots that left the top list this run.

    Status and last-seen date are read from the page `stamp_departed` just wrote,
    so the two agree. A graduated file was scored, so it carries current metrics;
    the others keep the page's, from the last run that ranked them.
    """
    current_locs, current_ccns = _current_metrics_by_path(current)
    pages = read_hotspot_page_entries(assess_dir)
    departed = [
        *((h.path, GRADUATED_STATUS, run_date) for h in diff.graduated),
        *((h.path, NOT_MEASURED_STATUS, "unknown") for h in diff.not_measured),
        *((h.path, retired_status(h.moved_to), "unknown") for h in diff.retired),
    ]
    entries = []
    for path, status, last_seen in departed:
        page = pages.get(path)
        scored = status == GRADUATED_STATUS
        entries.append(HotspotEntry(
            path=path,
            # A departed path was a prior hotspot; with no recorded date (a
            # moved file's moves to its new path) the page holds it, else
            # "unknown", not today.
            first_flagged=first_flagged_map.get(
                path, page.first_flagged if page else "unknown"),
            last_seen=page.last_seen if page else last_seen,
            status=page.status if page else status,
            ccn=current_ccns.get(path) if scored else page.ccn if page else None,
            loc=current_locs.get(path) if scored else page.loc if page else None,
        ))
    return entries


def _current_metrics_by_path(current: dict[str, Any]) -> tuple[dict[str, int], dict[str, int]]:
    """Per-path LOC and CCN merged across the three top-N lists in ``current``.

    The first list that carries a metric for a path wins; a metric absent from
    every list stays absent (the wiki renders it as "-", never a zero).
    """
    current_locs: dict[str, int] = {}
    current_ccns: dict[str, int] = {}
    for src_key in ("top_hotspots", "top_complex", "top_large"):
        for entry in current.get(src_key, []):
            path = entry.get("path")
            if not path:
                continue
            loc = entry.get("loc")
            ccn = entry.get("ccn")
            if loc is not None and path not in current_locs:
                current_locs[path] = int(loc)
            if ccn is not None and path not in current_ccns:
                current_ccns[path] = int(ccn)
    return current_locs, current_ccns


@dataclass(frozen=True)
class RunWiki:
    """What writing the wiki hands back to the run-context assembly."""

    pruned_hotspots: list[str]
    retired_excluded: list[str]
    dropped_first_flagged: list[str]
    log_valid: bool
    log_broken_at: int | None


def write_run_wiki(
    current: dict[str, Any], *, assess_dir: Path, repo_root: Path, run_date: str,
    run_id: str, diff: StatsDiff, first_flagged_map: dict[str, str],
    superseded: dict[str, Any] | None, marker_debt_by_file: dict[str, Any],
    accretion_by_file: dict[str, dict[str, Any]], excluded_unfinalized: list[str],
    excluded_as_generated: Callable[[str], bool], scope_rel: str | None,
    instructions_grade: str | None, plugin_version: str,
    hot_test_index: TestIndex | None, readiness: str = "Step not measured",
    since_last_run: str = "",
) -> RunWiki:
    """Write the hotspot pages, index.md and this run's log.md entry.

    Mutates ``first_flagged_map`` (new dates stamped, retired entries dropped)
    and persists it to ``first-flagged.json``. ``hot_test_index`` is the one
    repository test index (``lib.testing.sibling_tests.build_test_index``) for every hot
    file's parallel-tree probe, built by the scan table and shared with the
    ``test_focus`` block.
    """
    status_map = _hotspot_status_map(diff)

    # Wiki: hotspot pages for current top hotspots
    hotspot_entries = _write_current_hotspot_pages(
        current, assess_dir=assess_dir, repo_root=repo_root, run_date=run_date,
        run_id=run_id, status_map=status_map,
        first_flagged_map=first_flagged_map, superseded=superseded,
        marker_debt_by_file=marker_debt_by_file,
        accretion_by_file=accretion_by_file, hot_test_index=hot_test_index,
    )

    # Stamp the pages of the hotspots that left the top list (#1774), so a moved
    # file's page names its new path before the pruner sees it.
    retired_departed = stamp_departed(
        assess_dir, run_date=run_date,
        graduated=[h.path for h in diff.graduated],
        not_measured=[h.path for h in diff.not_measured],
        retired=[(h.path, h.moved_to) for h in diff.retired],
    )

    # Prune orphan hotspot pages: any page from a prior run whose source file no
    # longer exists on disk is stamped retired (history preserved) so no active
    # page keeps describing a deleted file. Runs after the current top hotspots
    # are (re)written, so a file that is still a live hotspot has just had its
    # page refreshed and won't be touched.
    pruned_hotspots = sorted(
        {*retired_departed, *prune_orphan_hotspots(assess_dir, repo_root)})
    retired_excluded, dropped_first_flagged = retire_excluded_unfinalized(
        assess_dir, excluded_unfinalized, first_flagged_map,
    )

    # Also surface departed hotspots in the index. A graduated row carries the
    # file's current metrics from the three top-N lists in `current` - falling
    # out of `top_hotspots` does NOT mean its LOC or CCN dropped to zero, and a
    # metric in no list stays None, rendered "-" (issue #52 Bug 1).
    hotspot_entries.extend(_departed_hotspot_entries(
        assess_dir, diff, current, first_flagged_map, run_date))

    # Persist the updated first-flagged map for future runs
    save_first_flagged(assess_dir, first_flagged_map)

    write_index(
        assess_dir, hotspot_entries, last_updated=run_date,
        run_id=run_id, schema_version=ARTIFACT_SCHEMA_VERSION,
        scope=scope_rel, never_assessed=excluded_unfinalized,
        excluded_as_generated=excluded_as_generated,
    )

    # The Top action is the one placeholder left for finalize (LOG_PLACEHOLDER);
    # the readiness line is the deterministic headline summary (#747).
    top_action = LOG_PLACEHOLDER
    log_entry = LogEntry(
        run_date=run_date,
        files_scored=current.get("files_scored", 0),
        readiness=readiness,
        since_last_run=since_last_run,
        instructions_grade=instructions_grade,
        graduated_count=len(diff.graduated),
        regressed_count=len(diff.regressed),
        restructured_count=len(diff.restructured),
        new_count=len(diff.new),
        persistent_count=len(diff.persistent),
        retired_count=len(diff.retired),
        not_measured_count=len(diff.not_measured),
        top_action=top_action,
        plugin_version=plugin_version,
        run_id=run_id,
        schema_version=ARTIFACT_SCHEMA_VERSION,
    )
    drop_superseded_log_entry(assess_dir, superseded)
    append_log_entry(assess_dir, log_entry)

    # log.md integrity: verify the chained checksums after the append. A break
    # (an earlier entry edited after the fact) is disclosed in log.md itself and
    # surfaced here so the report/gate can render it - a lying history is exactly
    # the self-description-under-no-pressure failure the toolkit guards against.
    log_valid, log_broken_at = verify_log_chain(assess_dir)

    return RunWiki(
        pruned_hotspots=pruned_hotspots,
        retired_excluded=retired_excluded,
        dropped_first_flagged=dropped_first_flagged,
        log_valid=log_valid,
        log_broken_at=log_broken_at,
    )


_READINESS_LINE = re.compile(r"^- \*\*Readiness:\*\* .*$", re.MULTILINE)


def refresh_log_readiness(assess_dir: Path, run_id: str | None, readiness: str) -> bool:
    """Rewrite the readiness line of this run's ``log.md`` entry (#747).

    The opt-in mutation pass recounts the level, so the headline summary the core
    wrote into the entry can move; the entry is found by its ``assess:run_id``
    stamp and re-chained through ``rewrite_log_entry``. Returns False (nothing
    written) when the run has no id, no stamped entry, no readiness line, or the
    line already reads ``readiness``.
    """
    if not run_id:
        return False
    idx = find_log_entry(assess_dir, run_id)
    if idx is None:
        return False
    text = read_log_entries(assess_dir)[idx]
    new = _READINESS_LINE.sub(lambda _m: f"- **Readiness:** {readiness}", text, count=1)
    if new == text:
        return False
    rewrite_log_entry(assess_dir, idx, new)
    return True

