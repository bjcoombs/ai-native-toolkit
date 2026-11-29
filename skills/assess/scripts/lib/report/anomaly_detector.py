"""Detect anomalies in /assess run output.

Pure inspection of a run-context dict. No LLM, no file IO. Deterministic.

The detail strings on each Anomaly are SAFE-TO-SHARE: counts and grades only,
never paths or code. They form the body of self-feedback issues filed against
the toolkit repo.

Inspects a run-context dict for suspicious results (e.g. zero files scored, implausible
CCN) and returns typed `Anomaly` records. Detail strings are sanitised (counts and
grades only, no paths or code) so they are safe to include in self-feedback issues.
`COMPLEXITY_UNRELIABLE` fires when `stats_summary.complexity_unreliable` is non-empty
(`scc_coverage.py`); its detail counts files and languages and gives the largest NLOC.
`ZERO_FILES_SCORED` fires on `files_scored` 0 and on a null `files_scored` (no
`complexity-stats.json`, detail `files_scored=null`, #959).
`SCC_UNREAD_FILES` fires when `stats_summary.scc_unread` counts tracked files scc did not
score, or could not count them (`files` null); its detail names the count, languages and scc
version. `FILES_SCORED_FELL` fires when the fall from `prior_files_scored` to `files_scored`
is at least `FALL_MIN_FILES` files and at least `FALL_MIN_SHARE` of the prior count; its
detail names both runs' tool versions (#1772).
"""
from __future__ import annotations

from dataclasses import dataclass

from lib.instructions.agent_instructions_grader import F_GRADE_CUTOFF
from lib.run_context_types import JsonDict

# A fall in files scored is large when it is both this many files and this share
# of the prior count: one tenth, at least ten files.
FALL_MIN_FILES = 10
FALL_MIN_SHARE = 0.1


@dataclass(frozen=True)
class Anomaly:
    code: str
    description: str
    detail: str  # sanitized - no paths, no code


def _tools(versions: JsonDict) -> str:
    return ", ".join(f"{name} {versions.get(name, 'none')}" for name in ("lizard", "scc"))


def _missing_files(context: JsonDict) -> list[Anomaly]:
    """Files gone from the treemap: unread by scc, or a large fall since last run."""
    found: list[Anomaly] = []
    stats = context.get("stats_summary", {})
    unread = stats.get("scc_unread")
    if unread and unread.get("files") != 0:
        count = unread.get("files")
        parts = ["files=unknown" if count is None else f"files={count}"]
        if count is not None:
            langs = ", ".join(f"{k} {v}" for k, v in unread.get("languages", {}).items())
            parts.append(f"languages={langs}")
        parts.append(f"scc_version={unread.get('scc_version') or 'unknown'}")
        found.append(Anomaly(
            code="SCC_UNREAD_FILES",
            description="Tracked files of a language scc scores are missing from the treemap.",
            detail=", ".join(parts),
        ))
    before, after = stats.get("prior_files_scored"), stats.get("files_scored")
    if before and after is not None:
        fall = before - after
        if fall >= FALL_MIN_FILES and fall >= before * FALL_MIN_SHARE:
            found.append(Anomaly(
                code="FILES_SCORED_FELL",
                description="Far fewer files were scored than in the previous run.",
                detail=f"files_scored {before} -> {after}; "
                       f"prior: {_tools(context.get('prior_tool_versions') or {})}; "
                       f"current: {_tools(context.get('tool_versions') or {})}",
            ))
    return found


def detect_anomalies(context: JsonDict) -> list[Anomaly]:
    """Inspect a run-context dict and return any anomalies found."""
    found: list[Anomaly] = []
    stats = context.get("stats_summary", {})
    instruction_files = context.get("instruction_files", {})
    diff = context.get("diff", {})

    files_scored = stats.get("files_scored", 0)
    ccn = stats.get("ccn", {})
    hotspots = stats.get("top_hotspots", [])

    if files_scored is None:  # no complexity-stats.json: the treemap step wrote nothing (#959)
        found.append(Anomaly(
            code="ZERO_FILES_SCORED",
            description="Treemap wrote no complexity-stats.json, so the scored-file count is unknown.",
            detail="files_scored=null",
        ))
        files_scored = 0
    elif files_scored == 0:
        found.append(Anomaly(
            code="ZERO_FILES_SCORED",
            description="Treemap reported 0 files scored.",
            detail="files_scored=0",
        ))

    if files_scored > 5 and ccn.get("p95", 0) == 0 and ccn.get("max", 0) == 0:
        found.append(Anomaly(
            code="ZERO_COMPLEXITY",
            description="All complexity metrics are zero despite files being scored.",
            detail=f"files_scored={files_scored}, ccn_p95=0, ccn_max=0",
        ))

    if files_scored > 200 and len(hotspots) == 0:
        found.append(Anomaly(
            code="EMPTY_HOTSPOTS",
            description="Large repo but no hotspots emerged.",
            detail=f"files_scored={files_scored}, hotspots_count=0",
        ))

    # Iterate over all present instruction files - the same check applies to each.
    for filename, file_info in instruction_files.items():
        # The size penalty (#560) and content penalties (#512) grade a long monolith of
        # directives, a tree and an overview F by design. The F is explained
        # only when the file scored above the F cutoff before those penalties
        # (``score_before_penalties``, unclamped); an F the content earned is
        # still suspicious. Older run contexts lack the key and fall back to
        # the stored score, which never reads as explained.
        subscores = file_info.get("subscores") or {}
        before = subscores.get("score_before_penalties", file_info.get("score", 0))
        explained = before >= F_GRADE_CUTOFF
        if file_info.get("grade") == "F" and file_info.get("line_count", 0) > 200 and not explained:
            # Use the file's basename for the detail so we don't leak any
            # repo-relative directory structure (e.g. .github/copilot-instructions.md).
            kind = filename.rsplit("/", 1)[-1]
            found.append(Anomaly(
                code="INSTRUCTION_FILE_GRADE_MISMATCH",
                description=f"{kind} is substantial but graded F.",
                detail=f"file={kind}, line_count={file_info.get('line_count')}, grade=F",
            ))

    unreliable = stats.get("complexity_unreliable") or []
    if unreliable:
        # scc under-counted these files (lib.complexity.scc_coverage, issue #590). Counts
        # only: the paths stay in stats_summary.complexity_unreliable.
        languages = {row.get("language") for row in unreliable}
        found.append(Anomaly(
            code="COMPLEXITY_UNRELIABLE",
            description="scc complexity is implausibly low for some files; their ccn is not a ranking signal.",
            detail=f"files={len(unreliable)}, languages={len(languages)}, "
                   f"max_loc={max(int(row.get('loc', 0)) for row in unreliable)}",
        ))

    found.extend(_missing_files(context))

    hotspot_count = len(hotspots)
    new_count = diff.get("new", 0)
    persistent_count = diff.get("persistent", 0)
    prior_exists = context.get("prior_stats_exists", False)
    if prior_exists and hotspot_count > 5 and new_count == hotspot_count and persistent_count == 0:
        found.append(Anomaly(
            code="ALL_NEW_HOTSPOTS",
            description="All hotspots are new (none persisted). Stats rotation may have failed.",
            detail=f"hotspot_count={hotspot_count}, new_count={new_count}, persistent_count=0",
        ))

    return found
