"""A run stored by 4.0.0 is never read as a repository's fall when re-scored (#1816).

``fixtures/fleet_rescore_4_0_0.json`` holds one invented repository, scanned twice at one
commit: ``v4_0_0`` by the scanner at the ``v4.0.0`` tag and ``fresh`` by the current one,
each trimmed to the blocks the default model reads.
"""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any, cast

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import lib.fleet.fleet_front as front
import lib.fleet.fleet_rescore as fr
import lib.fleet.fleet_step_movement as movement
from lib.fleet.fleet_compare import FleetRun
from lib.fleet.fleet_data import Privacy, level_results, step_fields
from lib.fleet.fleet_page_assets import SCRIPT as PAGE_SCRIPT
from lib.fleet.fleet_stamp import build_stamp
from lib.fleet.runner import FLEET_ROW_VERSION, FleetRow
from lib.scoring.level_signals import load_default_levels
from lib.signal_meaning import MEANING_CHANGES, older_scan

SCANS: dict[str, Any] = json.loads(
    (Path(__file__).parent / "fixtures" / "fleet_rescore_4_0_0.json").read_text(encoding="utf-8"))
MODEL = load_default_levels()
REPO, HEAD, OTHER = "grp/widgets", "a" * 40, "b" * 40
FRESH_STEP = 3  # what a fresh scan of the commit reads under the default model
STORED_STEP = 4  # an invented Step the earlier run kept under its own rules


def _row(scans: dict[str, Any], *, head: str = HEAD, dirty: bool = False, version: int = 4) -> FleetRow:
    return {"fleet_row_version": FLEET_ROW_VERSION, "repo": REPO, "group": "grp", "status": "ok",
            "reason": None, "signals_schema_version": version, "scans": scans, "active": True,
            "head_sha": head, "dirty": dirty}


OLD = _row(SCANS["v4_0_0"])
NEW = _row(SCANS["fresh"], version=max(MEANING_CHANGES))
# a current scan whose instruction file holds a false claim: Step 1, as the 4.0.0 block re-scores
FELL = SCANS["fresh"] | {"instruction_claims": {**SCANS["fresh"]["instruction_claims"], "total": 1, "failed": 1}}


def _data(row: FleetRow) -> dict[str, Any]:
    fields = step_fields(MODEL, [row], level_results(MODEL, [row]))[REPO]
    return {"repos": [{"key": REPO, "status": "ok", "reason": None, **fields}]}


def _earlier(row: FleetRow, step: int | None = STORED_STEP, *, platform: bool = False,
             stored: bool = True) -> FleetRun:
    stamp = build_stamp([row], toolkit_commit=None, plugin_version="4.0.0", today=date(2026, 11, 1),
                        window="6mo", levels_version=MODEL["version"], counts_only=True,
                        paths_hashed=False, scans=None)
    if platform:
        stamp = cast(Any, {**stamp, "platform": True})
    return FleetRun(stamp, [row], [], None, {REPO: step} if stored else None)


def _cells(earlier: FleetRun, now: FleetRow) -> dict[tuple[str, str], tuple[int, int]]:
    moves = movement.step_moves(MODEL, earlier, _data(now), rows=[now])
    return {(c["then"], c["now"]): (c["count"], c["rule_only"]) for c in moves["cells"]}


def test_the_fixture_is_the_4_0_0_shape() -> None:
    assert sorted(SCANS["v4_0_0"]["instruction_claims"]) == ["failed", "failures", "total", "verified"]
    assert "ci_hazards" not in SCANS["v4_0_0"] and SCANS["fresh"]["instruction_claims"]["unchecked"] == 0
    assert _data(NEW)["repos"][0]["step"] == FRESH_STEP
    assert _data(OLD)["repos"][0]["step"] < FRESH_STEP  # re-scored as stored, it reads lower


def test_an_unchanged_commit_moves_by_the_rules_only() -> None:
    assert _cells(_earlier(OLD), NEW) == {(str(STORED_STEP), str(FRESH_STEP)): (1, 1)}


@pytest.mark.parametrize("earlier, now", [
    (_earlier(OLD), _row(SCANS["fresh"], head=OTHER)),  # the commit changed
    (_earlier(OLD), _row(SCANS["fresh"], dirty=True)),
    (_earlier(_row(SCANS["v4_0_0"], dirty=True)), NEW),
    (_earlier(OLD, platform=True), NEW),  # platform settings change without a commit
    (_earlier(OLD, stored=False), _row(SCANS["fresh"], head=OTHER)),  # no stored Step at all
    # a re-score equal to this run's Step would hide a real fall behind "by rules"
    (_earlier(OLD), _row(FELL, head=OTHER)),
])
def test_a_move_the_stored_scan_cannot_settle_is_not_comparable(earlier: FleetRun, now: FleetRow) -> None:
    moves = movement.step_moves(MODEL, earlier, _data(now), rows=[now])
    [cell] = moves["cells"]
    assert cell["then"] == movement.NOT_COMPARABLE and cell["count"] == 1 and cell["rule_only"] == 0
    moved = front.movement(moves)
    assert (moved["up"], moved["down"], moved["same"], moved["not_comparable"]) == (0, 0, 0, 1)
    assert "1 repository not comparable" in movement.in_place(moves)
    said = "1 repository not comparable: an older scan."
    assert said in front.front_section({**front.front_screen(None, None), "skipped": None, "moved": moved}, 1)
    assert '" not comparable: an older scan."' in PAGE_SCRIPT  # the page's copy of the sentence
    svg = movement.render(moves)
    assert "Not comparable" in svg and "older scanner" in svg


def test_a_current_shape_earlier_scan_still_shows_a_real_fall() -> None:
    now = _row(FELL, head=OTHER, version=max(MEANING_CHANGES))
    earlier = _earlier(NEW, step=FRESH_STEP)
    assert _cells(earlier, now) == {(str(FRESH_STEP), "1"): (1, 0)}
    assert "older scanner" not in movement.render(movement.step_moves(MODEL, earlier, _data(now), rows=[now]))


def test_an_older_scan_is_found_by_its_shape_or_a_meaning_change() -> None:
    assert older_scan(SCANS["v4_0_0"], 4, 4)  # before the release folds the version bump
    assert not older_scan(SCANS["fresh"], 4, 4)
    assert older_scan(SCANS["fresh"], 3, 4)  # a version whose meaning changes are listed
    assert older_scan(SCANS["fresh"], None, 4)
    assert not older_scan({}, 1, 1)
    degraded = {"instruction_claims": {"available": False, "reason": "error"}}
    assert not older_scan(degraded, 4, 4)  # a current scan that failed lacks the count too
    assert older_scan(degraded, 3, 4)


def test_rescore_leaves_the_step_of_an_older_scan_unmeasured() -> None:
    def again(row: FleetRow) -> int | None:
        stored = cast(Any, {"run": {}, "views": [], "repos": [
            {**_data(row)["repos"][0], "key": Privacy().key(REPO), "rows": [], "units": []}]})
        data = fr.rescore(stored, [row], MODEL, Privacy().key)
        assert data is not None
        return data["repos"][0]["step"]

    assert again(OLD) is None  # never a Step 1 the achievements replay reads as reached or lost
    assert again(NEW) == FRESH_STEP
