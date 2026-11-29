"""A hazard or a decline keeps its Start here after finalize (#1757).

When a hazard or a repository decline blocks the first measured gate of the next Step, the card
words that blocker. The Top 3 holds no blocker action for it, so finalize must not reword
the two lines from an unrelated attention row.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import lib.scoring.level_tally as lt
from assess_finalize import finalize_run
from cumulative_gates_fixture import step3_signals
from lib.exec_summary import summarised
from lib.run.decline_markers import AGENTS_MARKER
from lib.scoring.headline import headline
from lib.scoring.level_result_types import DeclineRecord
from lib.scoring.levels import MaturityModel
from lib.top_card import CardAction, start_lines
from test_level_declines_hazards import _hazard_model, _signals

ROWS = [{"rank": n, "action": f"split src/module_{n}.py", "first_step": f"open `src/module_{n}.py`",
         "done_when": f"`src/module_{n}.py` is under 500 lines", "scope_fence": "that file only",
         "files": [f"src/module_{n}.py"]} for n in (1, 2, 3)]
STALE: CardAction = {"start": "`old step`", "done_when": "the old thing is done"}


def _hazard() -> tuple[MaturityModel, Any]:
    """An invented model whose next Step's CI gate is blocked by a met hazard."""
    model = _hazard_model()
    return model, lt.level_result(model, _signals(10))


def _declined() -> tuple[MaturityModel, Any]:
    record: DeclineRecord = {"source": AGENTS_MARKER, "conditions": None, "declined_by": "maintainer-a",
                             "declined_at": "2026-11-20", "version": "3.0.0", "reason": "Invented."}
    model = lt.default_model()
    return model, lt.level_result(model, step3_signals(), declines=[record])


def _finalize(tmp_path: Path, model: MaturityModel, level: Any) -> tuple[dict[str, Any], str, dict[str, Any]]:
    block = summarised(headline(level, model), level, None, model, None, None, "abc1234", STALE)  # type: ignore[arg-type]
    ctx = {"run_id": "r1", "level": level, "headline": block, "blocker_actions": [],
           "stats_summary": {"top_hotspots": []},
           "mutation_not_run_cap": {"applies": False, "mutation_run": True, "max_layer6_band": "Present"}}
    (tmp_path / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    (tmp_path / "assess-report.md").write_text(f"# R\n\n{block['summary_markdown']}\n\n## Top 3 Actions\n",
                                               encoding="utf-8")
    (tmp_path / "finalize-input.json").write_text(json.dumps(
        {"run_id": "r1", "top_action": "a", "hotspot_actions": {}, "actions": ROWS}), encoding="utf-8")
    finalize_run(assess_dir=tmp_path)
    card = json.loads((tmp_path / "run-context.json").read_text(encoding="utf-8"))["headline"]
    actions = json.loads((tmp_path / "actions.json").read_text(encoding="utf-8"))
    return card, (tmp_path / "assess-report.md").read_text(encoding="utf-8"), actions


@pytest.mark.parametrize("build,start,done", [
    (_hazard, "Start here: Clear the hazard skip.1.",
     "Done when: the next `/assess` run no longer reads the hazard skip.1."),
    (_declined, "Start here: nothing, while the repository declines agents.",
     "Done when: the decline is lifted"),
])
def test_finalize_keeps_the_blockers_own_start_here(tmp_path: Path, build: Any, start: str, done: str) -> None:
    model, level = build()
    card, report, actions = _finalize(tmp_path, model, level)
    assert card["call_to_action"].startswith(start)
    assert any(line.startswith(done) for line in card["summary_lines"])
    for text in (card["summary_markdown"], report):
        assert start in text and done in text
        assert "module_" not in text and "old step" not in text
        assert text.count("Start here") == 1 and text.count("Done when") == 1
    # the Top 3 is written as given
    assert [(a["rank"], a["action"]) for a in actions["actions"]] == [(r["rank"], r["action"]) for r in ROWS]


def test_an_unmet_first_gate_still_reads_the_first_action() -> None:
    signals = step3_signals()  # the next Step's gates are measured and unmet, with no hazard or decline
    level = lt.level_result(lt.default_model(), signals)
    assert level["next_step"]["blockers"][0]["state"] == "unmet"  # type: ignore[index]
    assert start_lines(level, STALE) == ("Start here: `old step`", "Done when: the old thing is done.")


def test_a_hazard_behind_an_unmet_first_gate_leaves_the_action_in_place() -> None:
    _, level = _hazard()
    unmet = {"kind": "gate", "gate": "instructions", "condition": "instr.1", "state": "unmet"}
    level["next_step"]["blockers"].insert(0, unmet)
    assert start_lines(level, STALE)[0] == "Start here: `old step`"


def test_disabled_hook_files_are_never_told_to_remove_the_agents_marker() -> None:
    """A model may gate on the hook condition, which disabled hook files decline."""
    level = {"next_step": {"step": 2, "blockers": [
        {"kind": "gate", "gate": "hooks", "condition": "ops.2", "state": "declined"}]},
        "declined": [{"id": "ops.2", "source": "hooks_disabled"}]}
    start, done = start_lines(level, STALE)
    assert start == ("Start here: nothing, while the repository's agent hooks are disabled. To lift the "
                     "decline, remove the `.disabled` suffix from those hook files.")
    assert done == "Done when: the decline is lifted and the next `/assess` run reads ops.2 met."
