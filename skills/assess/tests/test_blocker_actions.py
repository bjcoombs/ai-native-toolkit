"""The next Step's unmet gate as a Top 3 action that holds slot 1 (lib/report/blocker_actions.py, #1646)."""
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from assess_finalize import FinalizeValidationError, finalize_run
from lib.card_facts import blocking_gates
from lib.exec_summary import summarised
from lib.profiles import run_level
from lib.report.action_identity import match_prior_action
from lib.report.blocker_actions import ACTION_KEYS, build_blocker_actions, slot_one_errors, stamp_blockers
from lib.scoring.headline import headline
from lib.scoring.level_tally import default_model
from test_assess_finalize import _seed_log_md
from test_top_card import KNOWN, _cond, _level

MODEL = default_model()
CI_FIX = ("Add a CI step that runs your tests (pytest, npm test, make test) on pull requests, "
          "without || true, continue-on-error or allow_failure. A linter alone does not count.")


def _blocker(state: str = "unmet", **extra: Any) -> dict[str, Any]:
    return {"kind": "gate", "gate": "ci_runs_tests", "condition": "layer-5-ci.1", "state": state, **extra}


def _no_ci_test_step(blocker: dict[str, Any] | None = None) -> dict[str, Any]:
    """Step 2 held; Step 3 blocked because no CI step runs the tests (layer-5-ci.1 unmet)."""
    conds = [_cond("layer-0-instructions.1"), _cond("layer-0-instructions.2"),
             {**_cond("layer-5-ci.1", "unmet"), "why": "A check that never stops a merge checks nothing."}]
    return _level(2, {"step": 3, "blockers": [blocker or _blocker()]}, conds)


# One score-2 row above a three-way tie: only rank 1 is prescribed (#1647).
ATTENTION = [{"path": "src/m0.py", "findings": ["lying_map", "unactioned_intent"], "score": 2},
             *({"path": f"src/m{n}.py", "findings": ["lying_map"], "score": 1} for n in range(1, 4))]
PRESCRIBED = [{"path": "src/m0.py", "action": "Fix or delete the doc.", "findings": ["lying_map"], "rank": 1}]


def test_an_unmet_gate_becomes_an_action_with_the_manifest_fix_and_its_condition() -> None:
    [action] = build_blocker_actions(_no_ci_test_step())
    assert action["condition"] == "layer-5-ci.1"
    assert action["gate"] == "ci_runs_tests"
    assert action["step"] == 3
    assert action["action"] == CI_FIX  # the check manifest's fix, never the writer's words
    # the repository's own terms first; the re-run criterion follows, never alone
    assert action["done_when"] == ("CI turns red on a broken check; the next `/assess` run reads `layer-5-ci.1` met, "
                                   "so the CI runs tests gate holds")
    assert action["why"] == "A check that never stops a merge checks nothing."


@pytest.mark.parametrize("blocker", [
    _blocker("not_measured", reason="needs_full_run"),  # not measured is not failed
    _blocker("met", polarity="hazard"),
    _blocker("declined"),
    _blocker("unmet", disposition="excluded_by_owner"),
])
def test_a_gate_not_measured_held_by_a_hazard_declined_or_excluded_gives_no_action(blocker: dict[str, Any]) -> None:
    assert build_blocker_actions(_no_ci_test_step(blocker)) == []


def test_no_action_at_the_top_step_or_without_a_level_result() -> None:
    assert build_blocker_actions(_level(4, None)) == []
    assert build_blocker_actions(None) == []
    assert build_blocker_actions({"available": False, "reason": "level failed"}) == []


def test_every_unmet_gate_in_step_order_and_a_caller_gate_reads_the_fixed_task() -> None:
    level = _level(2, {"step": 3, "blockers": [
        _blocker("not_measured", reason="needs_full_run"),
        {"kind": "gate", "gate": "review", "condition": "layer-7-review.1", "state": "unmet"},
        {"kind": "gate", "gate": "own_gate", "condition": "own-row.1", "state": "unmet"},
    ]}, [_cond("layer-7-review.1", "unmet"), _cond("own-row.1", "unmet")])
    actions = build_blocker_actions(level)
    assert [a["condition"] for a in actions] == ["layer-7-review.1", "own-row.1"]
    assert actions[0]["action"] == "Commit an AI review step in CI, or review merged changes before they land."
    assert actions[1]["action"] == "Make the own_gate gate hold."
    assert actions[1]["why"] == ""
    assert actions[1]["done_when"] == "the next `/assess` run reads `own-row.1` met, so the own_gate holds"


def test_counts_only_keeps_the_ids_and_the_step_and_drops_the_words() -> None:
    from lib.counts_only.content_free import counts_only
    [kept] = counts_only({"blocker_actions": build_blocker_actions(_no_ci_test_step())})["blocker_actions"]
    assert kept == {"condition": "layer-5-ci.1", "gate": "ci_runs_tests", "step": 3}


def test_a_leading_hazard_or_decline_keeps_slot_one_free() -> None:
    review = {"kind": "gate", "gate": "review", "condition": "layer-7-review.1", "state": "unmet"}
    conds = [_cond("layer-7-review.1", "unmet")]
    for lead in (_blocker("met", polarity="hazard"), _blocker("declined")):
        assert build_blocker_actions(_level(2, {"step": 3, "blockers": [lead, review]}, conds)) == []
    # a leading gate not measured does not hold the slot: the first measured gate does
    unread = _blocker("not_measured", reason="needs_full_run")
    [only] = build_blocker_actions(_level(2, {"step": 3, "blockers": [unread, review]}, conds))
    assert only["condition"] == "layer-7-review.1"


def test_the_fix_follows_the_runs_model_criteria() -> None:
    # a caller's model that reuses the row id with a criterion the manifest does not list
    own = copy.deepcopy(MODEL)
    row = next(r for r in own["rows"] if r["id"] == "layer-5-ci")
    row["levels"][0]["criteria"] = [{**row["levels"][0]["criteria"][0], "signal": "own_block.value"}]
    [action] = build_blocker_actions(_no_ci_test_step(), own)
    assert action["action"] == "Make the ci_runs_tests gate hold."


def test_the_shipped_gate_state_is_worded_only_for_the_shipped_criteria() -> None:
    own = copy.deepcopy(MODEL)
    row = next(r for r in own["rows"] if r["id"] == "layer-5-ci")
    row["levels"][0]["criteria"] = [{**row["levels"][0]["criteria"][0], "signal": "own_block.value"}]
    [changed] = build_blocker_actions(_no_ci_test_step(), own)
    assert changed["done_when"] == ("the next `/assess` run reads `layer-5-ci.1` met, "
                                    "so the CI runs tests gate holds")
    [kept] = build_blocker_actions(_no_ci_test_step(), copy.deepcopy(MODEL))
    assert kept["done_when"].startswith("CI turns red on a broken check; ")


@pytest.mark.parametrize("prior_key", ["actions", "completed"])
def test_a_done_blocker_action_reopens_while_the_gate_still_reads_unmet(tmp_assess_dir: Path, prior_key: str) -> None:
    level = _no_ci_test_step()
    first = _as_action(build_blocker_actions(level)[0])
    done = {"rank": 1, **first, "status": "done", "completed_sha": "a" * 40}
    (tmp_assess_dir / "actions.json").write_text(
        json.dumps({"schema": 2, "actions": [], prior_key: [done]}), encoding="utf-8")
    _seed(tmp_assess_dir, level, first)
    finalize_run(assess_dir=tmp_assess_dir)
    written = json.loads((tmp_assess_dir / "actions.json").read_text(encoding="utf-8"))["actions"]
    assert next(a for a in written if a["rank"] == 1)["status"] == "reopened"
    card = json.loads((tmp_assess_dir / "run-context.json").read_text(encoding="utf-8"))["headline"]
    assert card["call_to_action"] == f"Start here: {CI_FIX}"


def test_action_keys_match_finalize() -> None:
    from assess_finalize import ACTION_REQUIRED_KEYS
    assert ACTION_KEYS == ACTION_REQUIRED_KEYS


def test_the_same_level_gives_the_same_actions_twice() -> None:
    assert build_blocker_actions(_no_ci_test_step()) == build_blocker_actions(_no_ci_test_step())


def _ctx(level: dict[str, Any]) -> dict[str, Any]:
    return {"level": level, "attention": ATTENTION, "attention_low_signal": True,
            "prescribed_actions": PRESCRIBED, "blocker_actions": build_blocker_actions(level)}


def _top3(first: dict[str, Any]) -> list[dict[str, Any]]:
    rest = [{"rank": 2, "action": "Fix or delete the doc.", "files": ["src/m0.py"],
             "done_when": "`src/m0.py` matches its doc", "first_step": "x", "scope_fence": "y"}]
    return [{"rank": 1, **first}, *rest]


def _as_action(blocker: dict[str, Any]) -> dict[str, Any]:
    return {"action": blocker["action"], "condition": blocker["condition"], "done_when": blocker["done_when"],
            "scope_fence": "only the CI workflow"}


def test_slot_one_must_hold_the_blocker_unless_a_prescribed_action_moves_it() -> None:
    ctx = _ctx(_no_ci_test_step())
    blocker = ctx["blocker_actions"][0]
    assert slot_one_errors(_top3(_as_action(blocker)), ctx) == []
    # a prescribed action at rank 1 that does not move the condition
    moved = [{**a, "rank": 3 - a["rank"]} for a in _top3(_as_action(blocker))]
    [error] = slot_one_errors(moved, ctx)
    assert "layer-5-ci.1" in error and "rank 1" in error
    # a prescribed action that names the condition already moves it: the blocker needs no slot
    other = {"rank": 1, "action": "Tidy the docs.", "files": ["src/m1.py"]}
    prescribed = {"rank": 1, "action": "Fix or delete the doc.", "files": ["src/m0.py"], "condition": "layer-5-ci.1",
                  "done_when": "`src/m0.py` matches its doc", "scope_fence": "the doc only"}
    assert slot_one_errors([prescribed, {**other, "rank": 2}], ctx) == []
    # the condition on an action that is neither the blocker nor prescribed does not hold the slot
    unrelated = {**prescribed, "action": "Tidy the docs.", "files": ["src/m2.py"]}
    assert slot_one_errors([unrelated], ctx) != []
    # the blocker's own words hold it, whatever their spacing
    assert slot_one_errors([{**unrelated, "action": f"  {blocker['action']} "}], ctx) == []
    # the condition anywhere below rank 1 does not hold the slot: the card reads rank 1
    assert slot_one_errors([other, {**prescribed, "rank": 2}], ctx) != []
    # a rank 1 that carries the condition but would be dropped for a missing key is refused
    [lacking] = slot_one_errors([{k: v for k, v in prescribed.items() if k != "scope_fence"}], ctx)
    assert "scope_fence" in lacking
    # no blocker action (not measured, or the scan degraded) and no actions: nothing to hold
    assert slot_one_errors(moved, _ctx(_no_ci_test_step(_blocker("not_measured")))) == []
    assert slot_one_errors(moved, {**ctx, "blocker_actions": {"available": False, "reason": "x"}}) == []
    assert slot_one_errors([], ctx) == []


def _seed(assess_dir: Path, level: dict[str, Any], first: dict[str, Any]) -> dict[str, Any]:
    _seed_log_md(assess_dir)
    card = summarised(headline(level, MODEL), level, KNOWN, MODEL, None, None, "abc1234", None)  # type: ignore[arg-type]
    ctx = {**_ctx(level), "headline": card, "stats_summary": {"top_hotspots": []}}
    (assess_dir / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    (assess_dir / "assess-report.md").write_text(f"# Codebase Assessment: demo\n\n{card['summary_markdown']}\n",
                                                 encoding="utf-8")
    (assess_dir / "finalize-input.json").write_text(
        json.dumps({"top_action": "x", "hotspot_actions": {}, "actions": _top3(first)}), encoding="utf-8")
    return ctx


def test_after_finalize_rank_one_is_the_blocker_and_the_card_names_its_gate(tmp_assess_dir: Path) -> None:
    level = _no_ci_test_step()
    ctx = _seed(tmp_assess_dir, level, _as_action(build_blocker_actions(level)[0]))
    finalize_run(assess_dir=tmp_assess_dir)
    written = json.loads((tmp_assess_dir / "actions.json").read_text(encoding="utf-8"))["actions"]
    rank1 = next(a for a in written if a["rank"] == 1)
    assert rank1["condition"] == "layer-5-ci.1"
    card = json.loads((tmp_assess_dir / "run-context.json").read_text(encoding="utf-8"))["headline"]
    lines = card["summary_lines"]
    blocks = next(line for line in lines if line.startswith("Blocks Step 3:"))
    start = next(line for line in lines if line.startswith("Start here:"))
    done = next(line for line in lines if line.startswith("Done when:"))
    # Blocks names the gate the blocker action holds, and Start here and Done when are that action
    assert blocking_gates(level)[0]["gate"] == ctx["blocker_actions"][0]["gate"]
    assert "CI does not turn red when a check breaks" in blocks
    assert start == f"Start here: {CI_FIX}"
    assert "the CI runs tests gate holds" in done
    report = (tmp_assess_dir / "assess-report.md").read_text(encoding="utf-8")
    assert start in report and blocks in report


def test_finalize_refuses_a_top3_whose_rank_one_skips_the_blocker(tmp_assess_dir: Path) -> None:
    level = _no_ci_test_step()
    _seed(tmp_assess_dir, level, {"action": "Tidy the docs.", "files": ["src/m1.py"], "done_when": "`x` passes",
                                                "scope_fence": "docs only"})
    with pytest.raises(FinalizeValidationError, match="layer-5-ci.1"):
        finalize_run(assess_dir=tmp_assess_dir)
    assert not (tmp_assess_dir / "actions.json").exists()


def test_a_not_measured_next_step_gate_does_not_take_slot_one(tmp_assess_dir: Path) -> None:
    level = _no_ci_test_step(_blocker("not_measured", reason="needs_full_run"))
    ctx = _seed(tmp_assess_dir, level, {"action": "Tidy the docs.", "files": ["src/m1.py"], "done_when": "`x` passes",
                                                "scope_fence": "docs only"})
    assert ctx["blocker_actions"] == []
    finalize_run(assess_dir=tmp_assess_dir)
    written = json.loads((tmp_assess_dir / "actions.json").read_text(encoding="utf-8"))["actions"]
    assert "condition" not in next(a for a in written if a["rank"] == 1)


def _over_budget(lines: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """A level held at Step 2 by the launch budget, and its blocker action as rank 1."""
    level = run_level({
        "layer_grades": {"instruction_file_present": True},
        "agent_environment": {"available": True, "check": {"named_total": 1}},
        "instruction_claims": {"total": 0, "failed": 0, "unchecked": 0, "failures": []},
        "nested_instructions": {"available": True, "budget": {"claude_code": {"lines": lines, "files": ["AGENTS.md"]}}},
    }, None)
    return dict(level), _as_action(build_blocker_actions(level)[0])


@pytest.mark.parametrize(("left", "read"), [("claimed", "claimed"), ("done", "reopened")])
def test_a_partial_fix_keeps_the_blocker_actions_lifecycle(tmp_assess_dir: Path, left: str, read: str) -> None:
    """The action text carries measured values (#1746), so its identity is the gate and condition."""
    contract = tmp_assess_dir / "actions.json"
    level, first = _over_budget(230)
    _seed(tmp_assess_dir, level, first)
    finalize_run(assess_dir=tmp_assess_dir)
    payload = json.loads(contract.read_text(encoding="utf-8"))
    entry = next(a for a in payload["actions"] if a["rank"] == 1)
    assert entry["blocker_gate"] == "instructions"
    assert "blocker_gate" not in next(a for a in payload["actions"] if a["rank"] == 2)
    entry.update(status=left, claimed_by="executor-1")
    contract.write_text(json.dumps(payload), encoding="utf-8")
    level, second = _over_budget(215)
    assert second["action"] != first["action"]
    _seed(tmp_assess_dir, level, second)
    finalize_run(assess_dir=tmp_assess_dir)
    written = next(a for a in json.loads(contract.read_text(encoding="utf-8"))["actions"] if a["rank"] == 1)
    assert (written["status"], written["claimed_by"]) == (read, "executor-1")


def test_only_a_blocker_action_is_stamped_with_its_gate() -> None:
    level, first = _over_budget(230)
    ctx = {"blocker_actions": build_blocker_actions(level)}
    other = {"rank": 2, "action": "Fix or delete the doc.", "condition": first["condition"], "blocker_gate": "x"}
    stamped = stamp_blockers([{"rank": 1, **first}, other, "junk"], ctx)
    assert stamped[0]["blocker_gate"] == "instructions"
    assert "blocker_gate" not in stamped[1] and stamped[2] == "junk"
    assert stamp_blockers([other], {}) == [{k: v for k, v in other.items() if k != "blocker_gate"}]


def test_a_still_unmet_blocker_below_rank_one_never_stays_done(tmp_assess_dir: Path) -> None:
    level = _level(2, {"step": 3, "blockers": [
        _blocker(), {"kind": "gate", "gate": "review", "condition": "layer-7-review.1", "state": "unmet"}]},
        [_cond("layer-5-ci.1", "unmet"), _cond("layer-7-review.1", "unmet")])
    first, second = (_as_action(b) for b in build_blocker_actions(level))
    done = {"rank": 2, **second, "blocker_gate": "review", "status": "done", "completed_sha": "a" * 40}
    contract = tmp_assess_dir / "actions.json"
    contract.write_text(json.dumps({"schema": 2, "actions": [done]}), encoding="utf-8")
    _seed(tmp_assess_dir, level, first)
    path = tmp_assess_dir / "finalize-input.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["actions"][1] = {"rank": 2, **second}
    path.write_text(json.dumps(data), encoding="utf-8")
    finalize_run(assess_dir=tmp_assess_dir)
    written = json.loads(contract.read_text(encoding="utf-8"))["actions"]
    assert next(a for a in written if a["rank"] == 2)["status"] == "reopened"


def _shared_condition() -> dict[str, Any]:
    """Two gates blocking on one condition, so their action texts are the same."""
    blockers = [{"kind": "gate", "gate": g, "condition": "layer-7-review.1", "state": "unmet"}
                for g in ("review", "wide_review")]
    return {"blocker_actions": build_blocker_actions(
        _level(3, {"step": 4, "blockers": blockers}, [_cond("layer-7-review.1", "unmet")]))}


def test_two_gates_on_one_condition_keep_their_own_identity() -> None:
    ctx = _shared_condition()
    review, wide = (_as_action(b) for b in ctx["blocker_actions"])
    assert review["action"] == wide["action"] and review["done_when"] != wide["done_when"]
    stamped = stamp_blockers([{"rank": 2, **review}, {"rank": 1, **wide}], ctx)
    assert [a["blocker_gate"] for a in stamped] == ["review", "wide_review"]
    # done_when reworded: each still takes a gate of its own, in rank order
    reworded = [{"rank": n, **review, "done_when": "x"} for n in (1, 2)]
    assert [a["blocker_gate"] for a in stamp_blockers(reworded, ctx)] == ["review", "wide_review"]
    prior = {"blocker\x00review\x00layer-7-review.1": [], f"action\x00{review['action']}": [
        {"blocker_gate": "review", "claimed_by": "executor-1", **review}]}
    assert match_prior_action(prior, stamped[1]) == {}  # never the other gate's claimant
