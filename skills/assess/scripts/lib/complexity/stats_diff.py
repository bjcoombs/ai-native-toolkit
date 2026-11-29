"""Compare current complexity stats against a prior run.

Identifies hotspot transitions:
    graduated:    was in prior top_hotspots, scored by this run, absent from current
    not_measured: was in prior top_hotspots, not scored by this run
    retired:      was in prior top_hotspots, path no longer tracked (moved or deleted)
    regressed:    in both, and its worst function got worse - or, with the worst
                  function flat or unknown, the aggregate ccn or LOC-and-churn
                  got worse
    restructured: in both, the aggregate grew but the worst function fell by at
                  least as much - the shape an extract-helper refactor leaves
    new:          in current top_hotspots, absent from prior
    persistent:   in both, roughly unchanged

Why the worst function decides: a file's ``ccn`` is a sum over its functions, so
splitting one 51-ccn function into five named helpers raises the sum (each
helper adds its own +1) while the complexity a reader must hold at once falls.
Keying regression on the sum told a contributor that the refactor the report
recommends made the file worse. ``max_fn_ccn`` is that per-function worst; it is
null for file-level backends (scc), where the aggregate rule still applies.

No LLM calls. Pure set operations + arithmetic.

Compares current complexity stats against a prior run and classifies hotspot
transitions: graduated, not measured, retired, regressed, restructured, new and
persistent. Pure set operations + arithmetic, no LLM.

A hotspot that left the top list graduates only when the sidecar's `files` list
shows this run scored it (#1774); otherwise, including a sidecar with no such
list, it is `not_measured`. `retire_departed` then moves the paths the caller
says are gone to `retired`, with the new path where one is known. A file earlier
recorded as not measured is passed back as `unmeasured`, so it graduates once a
run scores it.

Regression keys on the worst single function (`max_fn_ccn`), not the file's `ccn`,
because `ccn` is a sum over functions: extracting helpers raises it while the worst
function falls (`assess_core.py` went 238 -> 249 summed, 51 -> 12 worst). The rule:

| Worst function (`max_fn_ccn_delta`) | Aggregate (`ccn` up, or >50 LOC across >2 commits) | Status |
|---|---|---|
| rose | any | regressed |
| fell, by at least the `ccn` rise | worsened | restructured |
| fell, by less than the `ccn` rise | worsened | regressed |
| fell | not worsened | persistent |
| flat, or null (scc / older sidecar) | worsened | regressed |
| flat, or null | not worsened | persistent |

Flat-worst with a rising sum stays regressed on purpose: a new function added beside
an unchanged worst one is accretion, not restructuring. The bound on `restructured`
closes the same loophole from the other side: an extraction raises the sum by about
+1 per helper, far less than the worst function falls, so trimming the worst 16 -> 15
while adding +100 of new functions still regresses. `restructured` never reaches
`diff_detail.regressed`, so `assess_gate.py`'s `fail_on_regression` does not fire on
a helper extraction.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from lib.run_context_types import JsonDict


@dataclass(frozen=True)
class HotspotTransition:
    path: str
    ccn_delta: float = 0
    commits_delta: int = 0
    loc_delta: int = 0
    # Change in the worst single function's ccn; None when either snapshot
    # lacks a per-function breakdown (scc-scored files, older sidecars).
    max_fn_ccn_delta: float | None = None


@dataclass(frozen=True)
class RetiredTransition(HotspotTransition):
    # Where git's rename map says the file went; None for a deletion or an
    # unrecorded move.
    moved_to: str | None = None


@dataclass
class StatsDiff:
    graduated: list[HotspotTransition] = field(default_factory=list)
    regressed: list[HotspotTransition] = field(default_factory=list)
    restructured: list[HotspotTransition] = field(default_factory=list)
    new: list[HotspotTransition] = field(default_factory=list)
    persistent: list[HotspotTransition] = field(default_factory=list)
    not_measured: list[HotspotTransition] = field(default_factory=list)
    retired: list[RetiredTransition] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        return {
            "graduated": len(self.graduated),
            "regressed": len(self.regressed),
            "restructured": len(self.restructured),
            "new": len(self.new),
            "persistent": len(self.persistent),
            "not_measured": len(self.not_measured),
            "retired": len(self.retired),
        }


def load_stats(path: Path) -> JsonDict | None:
    """Load stats JSON from path, or None if file doesn't exist."""
    if not path.exists():
        return None
    stats: JsonDict = json.loads(path.read_text(encoding="utf-8"))
    return stats


def hotspot_commits(h: JsonDict) -> int:
    """Commit count for a hotspot entry.

    Reads `commits` (current field name), falling back to the legacy `churn`
    key so a prior snapshot written by an older plugin still compares cleanly.
    """
    val = h.get("commits")
    if val is None:
        val = h.get("churn", 0)
    return int(val or 0)


def diff_stats(
    *, prior: JsonDict | None, current: JsonDict, unmeasured: Iterable[str] = (),
) -> StatsDiff:
    """Compute hotspot transitions between two stats snapshots.

    ``unmeasured`` names files an earlier run recorded as not measured; they are
    classified again beside the prior top list.
    """
    diff = StatsDiff()

    current_hotspots = {h["path"]: h for h in current.get("top_hotspots", [])}

    if prior is None:
        diff.new = [HotspotTransition(path=p) for p in current_hotspots]
        return diff

    prior_hotspots = {h["path"]: h for h in prior.get("top_hotspots", [])}

    scored = {row["path"] for row in current.get("files", [])}
    for path in dict.fromkeys([*prior_hotspots, *unmeasured]):
        if path not in current_hotspots:
            departed = diff.graduated if path in scored else diff.not_measured
            departed.append(HotspotTransition(path=path))

    for path, current_h in current_hotspots.items():
        if path not in prior_hotspots:
            diff.new.append(HotspotTransition(path=path))
            continue

        prior_h = prior_hotspots[path]
        transition = HotspotTransition(
            path=path,
            ccn_delta=current_h.get("ccn", 0) - prior_h.get("ccn", 0),
            commits_delta=hotspot_commits(current_h) - hotspot_commits(prior_h),
            loc_delta=current_h.get("loc", 0) - prior_h.get("loc", 0),
            max_fn_ccn_delta=_max_fn_delta(prior_h, current_h),
        )
        classify(transition, diff)

    return diff


def retire_departed(
    diff: StatsDiff, *, gone: Callable[[str, bool], bool],
    moved_to: Callable[[str], str | None],
) -> None:
    """Move every departed hotspot whose path is gone to ``diff.retired``.

    ``gone(path, scored)`` says whether the repository no longer holds the path;
    ``moved_to`` names where it went, or None.
    """
    for departed, scored in ((diff.graduated, True), (diff.not_measured, False)):
        lost = [t.path for t in departed if gone(t.path, scored)]
        diff.retired.extend(RetiredTransition(path=p, moved_to=moved_to(p)) for p in lost)
        departed[:] = [t for t in departed if t.path not in lost]


def _max_fn_delta(prior_h: JsonDict, current_h: JsonDict) -> float | None:
    """Worst-function ccn change, or None when either side has no breakdown."""
    before, after = prior_h.get("max_fn_ccn"), current_h.get("max_fn_ccn")
    if before is None or after is None:
        return None
    delta: float = after - before
    return delta


def _aggregate_worsened(t: HotspotTransition) -> bool:
    """The file-level rule: higher summed ccn, OR >50 LOC growth across >2 commits.

    The compound branch is a churn proxy - a single large edit isn't a regression.
    """
    return t.ccn_delta > 0 or (t.loc_delta > 50 and t.commits_delta > 2)


def classify(t: HotspotTransition, diff: StatsDiff) -> None:
    """File a still-ranked hotspot under regressed, restructured or persistent.

    The worst function leads: up is regressed. Down with a worsened aggregate is
    restructured only while the sum rose by no more than the worst fell - an
    extraction adds about +1 per helper (assess_core.py: sum +11, worst -39).
    A sum that outgrew the fall (trim the worst 16 -> 15, add +100 of new
    functions) is accretion under cover and regresses. Flat or unknown falls
    back to the aggregate rule, so a new function beside an unchanged worst
    one still regresses.
    """
    worst = t.max_fn_ccn_delta
    if worst is not None and worst > 0:
        diff.regressed.append(t)
    elif worst is not None and worst < 0 and not _aggregate_worsened(t):
        diff.persistent.append(t)
    elif worst is not None and worst < 0 and t.ccn_delta <= -worst:
        diff.restructured.append(t)
    elif _aggregate_worsened(t):
        diff.regressed.append(t)
    else:
        diff.persistent.append(t)
