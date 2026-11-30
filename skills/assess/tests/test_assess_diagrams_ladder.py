"""Tests for the Step ladder (issue #1102): lib/assess_diagrams_ladder.py.

The golden ``tests/fixtures/assess_diagrams/expected-step-ladder.svg`` locks the render at
Step 3 (``test_assess_diagrams.py`` checks it); these tests place the run at each Step of
the shipped model and read the rungs and gates back out of the SVG.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET

import pytest

from assess_diagrams_fixture import LEVEL
from lib import assess_diagrams_ladder as ladder
from lib.scoring.headline import GATE_CHANGE
from lib.scoring.level_result_types import ConditionResult, LevelResult
from lib.scoring.level_tally import default_model
from lib.scoring.levels import StepDef
from lib.vocabulary import IN_PLACE, banned_hits
from svg_cascade import overridden_text_attributes

SVG_NS = "{http://www.w3.org/2000/svg}"
STEPS: list[StepDef] = default_model()["steps"]
# The Step whose gates read each shipped gate id (#1641: cumulative foundations).
GATE_STEP = {g["id"]: s["step"] for s in reversed(STEPS) for g in s["gates"]}
# The conditions each shipped gate reads, the Step whose gate it is: the lowest Step reading it.
GATE_CONDITIONS: dict[str, int] = {}
for _s in STEPS:
    for _g in _s["gates"]:
        for _n in range(1, _g["level"] + 1):
            GATE_CONDITIONS.setdefault(f"{_g['row']}.{_n}", _s["step"])


def _at(step: int) -> LevelResult:
    """A level result at ``step``: the gates below it met, the ones above not yet."""
    conditions: list[ConditionResult] = [
        {"id": cid, "row": cid.rpartition(".")[0], "level": int(cid.rpartition(".")[2]), "grade": "verified",
         "counted": True,
         "state": "met" if gate_step <= step else "unmet"}
        for cid, gate_step in GATE_CONDITIONS.items()]
    top = max(s["step"] for s in STEPS)
    gate = {2: "instructions", 3: "ci_runs_tests", 4: "coverage_gate"}.get(step + 1, "")  # each Step's first new gate
    nxt = None if step == top else {"step": step + 1,
                                     "blockers": [{"kind": "gate", "gate": gate}]}
    level = copy.deepcopy(LEVEL)
    level.update({"conditions": conditions, "step": step, "next_step": nxt})  # type: ignore[typeddict-item]
    return level


def _rungs(content: str) -> dict[int, str]:
    root = ET.fromstring(content.encode("utf-8"))
    return {int(r.attrib["data-step"]): r.attrib["data-state"]
            for r in root.iter(f"{SVG_NS}rect") if "data-step" in r.attrib}


def _gates(content: str) -> dict[int, bool]:
    root = ET.fromstring(content.encode("utf-8"))
    return {int(p.attrib["data-gate-to"]): p.attrib.get("data-next") == "true"
            for p in root.iter(f"{SVG_NS}path") if "data-gate-to" in p.attrib}


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_the_run_is_marked_on_its_step_and_the_next_gate_is_highlighted(step: int) -> None:
    content = ladder.render_ladder(_at(step), STEPS)
    rungs = _rungs(content)
    assert sorted(rungs) == [1, 2, 3, 4]
    assert [n for n, state in rungs.items() if state == "here"] == [step]
    assert all(state == "reached" for n, state in rungs.items() if n < step)
    assert all(state == "ahead" for n, state in rungs.items() if n > step)
    assert content.count("You are here") == 1
    gates = _gates(content)
    assert sorted(gates) == [2, 3, 4]  # one gate band between each pair of rungs
    assert [to for to, is_next in gates.items() if is_next] == ([] if step == 4 else [step + 1])
    assert overridden_text_attributes(content) == []
    assert not banned_hits(content)


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_each_rung_names_its_step_and_what_an_agent_can_do(step: int) -> None:
    content = ladder.render_ladder(_at(step), STEPS)
    for s in STEPS:
        assert f"Step {s['step']} · {s['name']}" in content
        assert f">{_first_sentence(s['decides'])}</text>" in content  # the model's words, verbatim (#1779)


def _first_sentence(text: str) -> str:
    return text.split(". ", 1)[0].rstrip(".") + "."


def test_the_step_sentence_is_the_first_sentence_of_the_models_decides() -> None:
    """#1779: one sentence per Step, so the ladder and the Step table cannot drift."""
    assert not hasattr(ladder, "STEP_MEANING")
    for s in STEPS:
        assert ladder.meaning(s) == _first_sentence(s["decides"])
    assert ladder.meaning({"step": 2, "name": "Further", "gates": []}) == ""


def test_a_step_without_decides_falls_back_to_its_name() -> None:
    steps: list[StepDef] = [{"step": 1, "name": "Start", "gates": []},
                            {"step": 2, "name": "Further", "gates": [{"id": "own_gate", "row": "r", "level": 1}]}]
    level = _at(1)
    level["next_step"] = {"step": 2, "blockers": [{"kind": "gate", "gate": "own_gate"}]}
    assert ladder.ladder_in_place(level, steps) == f"{IN_PLACE} Step 1 of 2, Start."


def _card_denominator(level: LevelResult, step: int) -> int:
    from lib.top_card import card_facts
    model = default_model()
    holding = next(f["text"] for f in card_facts(level, model, {"available": True, "first_run": True})
                   if f["fact_id"] == "holding")
    match = re.search(rf"of (\d+) Step {step} gates held", holding)
    assert match, holding
    return int(match.group(1))


@pytest.mark.parametrize("step", [1, 2, 3])
def test_drawn_gates_plus_carried_ones_equal_the_cards_count(step: int) -> None:
    """#1779: the card counts every gate of the next Step; the ladder draws the new ones and
    says how many it carries from the Steps below, so the two counts reconcile."""
    level = _at(step)
    content = ladder.render_ladder(level, STEPS)
    root = ET.fromstring(content.encode("utf-8"))
    band = next(p for p in root.iter(f"{SVG_NS}path") if p.attrib.get("data-gate-to") == str(step + 1))
    drawn = len(ladder.new_gates(STEPS, step + 1))
    carried = int(band.attrib.get("data-carried", "0"))
    assert drawn + carried == _card_denominator(level, step + 1)
    if carried:
        assert ladder.carried_line(STEPS, step + 1, level) in content


def test_the_carried_line_names_where_the_gates_come_from() -> None:
    assert ladder.carried_line(STEPS, 2, _at(1)) == ""
    assert ladder.carried_line(STEPS, 3, _at(2)) == "plus 1 gate carried from Step 2, 1 in place"
    assert ladder.carried_line(STEPS, 4, _at(3)) == "plus 5 gates carried from Steps 2 and 3, 5 in place"
    assert ladder.carried_line(STEPS, 4, _at(2)) == "plus 5 gates carried from Steps 2 and 3, 1 in place"


@pytest.mark.parametrize("step", [1, 2, 3, 4])
def test_gate_words_come_from_gate_change_and_say_whether_they_hold(step: int) -> None:
    content = ladder.render_ladder(_at(step), STEPS)
    for gate_id, words in GATE_CHANGE.items():
        gate_step = GATE_STEP[gate_id]
        state = "in place" if gate_step <= step else "not yet"
        assert f"{words} ({state})" in content


@pytest.mark.parametrize("step, caption", [
    (1, "Step 2, Supervised agent changes, opens when instructions name a check in 200 lines, no claim untrue."),
    (2, "Step 3, Unattended agent changes, opens when CI turns red on a broken check."),
    (3, "Step 4, Autonomous loops, opens when a coverage gate is enforced."),
    (4, "This is the top Step; it holds while its gates hold."),
])
def test_in_place_and_caption(step: int, caption: str) -> None:
    level = _at(step)
    name = next(s["name"] for s in STEPS if s["step"] == step)
    decides = next(s["decides"] for s in STEPS if s["step"] == step)
    assert ladder.ladder_in_place(level, STEPS) == (
        f"{IN_PLACE} Step {step} of 4, {name}. {_first_sentence(decides)}")
    assert ladder.ladder_caption(level, STEPS) == caption


def test_the_caption_names_gates_and_never_a_count() -> None:
    """#1083: a Step reads its gates only, so the caption, like the headline, names no count."""
    level = _at(3)
    assert level["next_step"] is not None
    assert ladder.ladder_caption(level, STEPS) == "Step 4, Autonomous loops, opens when a coverage gate is enforced."
    assert "practice" not in ladder.ladder_caption(level, STEPS)
    level["next_step"]["blockers"] = []
    assert ladder.ladder_caption(level, STEPS) == "Step 4, Autonomous loops, opens when its gates hold."


@pytest.mark.parametrize("state, read", [
    ("not_measured", "not measured"), ("not_applicable", "excluded by owner"),
    ("declined", "not yet"), ("unmet", "not yet"), ("met", "in place"),
])
def test_a_gate_the_run_could_not_read_never_reads_not_yet(state: str, read: str) -> None:
    level = _at(2)
    ci = next(c for c in level["conditions"] if c["id"] == "layer-5-ci.1")
    ci["state"] = state
    assert ladder.gate_state(level, ladder.new_gates(STEPS, 3)[0]) == read
    assert f"CI turns red on a broken check ({read})" in ladder.render_ladder(level, STEPS)


def test_a_gate_above_level_one_reads_its_first_condition_not_met_like_the_engine() -> None:
    level = _at(1)
    level["conditions"] += [
        {"id": "r.1", "row": "r", "level": 1, "grade": "verified", "counted": True, "state": "not_measured"},
        {"id": "r.2", "row": "r", "level": 2, "grade": "verified", "counted": True, "state": "unmet"},
    ]
    assert ladder.gate_state(level, {"id": "g", "row": "r", "level": 2}) == "not measured"
    level["conditions"][-2]["state"] = "met"
    assert ladder.gate_state(level, {"id": "g", "row": "r", "level": 2}) == "not yet"


def test_the_caption_says_why_a_next_gate_is_open_as_the_headline_does() -> None:
    level = _at(2)
    assert level["next_step"] is not None
    level["next_step"]["blockers"] = [{"kind": "gate", "gate": "ci_runs_tests", "state": "not_measured",
                                       "reason": "needs_platform"}]
    assert ladder.ladder_caption(level, STEPS) == ("Step 3, Unattended agent changes, opens when CI turns red on a broken check "
                                                   "(not measured here: needs GitHub or GitLab access).")


def test_new_gates_are_the_ones_a_step_adds() -> None:
    assert [g["id"] for g in ladder.new_gates(STEPS, 2)] == ["instructions"]
    assert [g["id"] for g in ladder.new_gates(STEPS, 3)] == ["ci_runs_tests", "review", "linters", "secrets_guard"]
    assert [g["id"] for g in ladder.new_gates(STEPS, 4)] == ["coverage_gate", "wide_review", "agent_permissions",
                                                             "boundaries"]


def test_a_model_of_its_own_draws_its_own_steps() -> None:
    steps: list[StepDef] = [
        {"step": 1, "name": "Start", "gates": []},
        {"step": 2, "name": "Further",
         "gates": [{"id": "own_gate", "row": "r", "level": 1}]},
    ]
    level = _at(1)
    level["next_step"] = {"step": 2, "blockers": [{"kind": "gate", "gate": "own_gate"}]}
    content = ladder.render_ladder(level, steps)
    assert sorted(_rungs(content)) == [1, 2]
    assert "Step 2 · Further" in content and "the own_gate gate holds (not yet)" in content
    assert ladder.ladder_caption(level, steps) == "Step 2, Further, opens when the own_gate gate holds."


def test_the_report_skips_the_ladder_without_steps() -> None:
    from lib import assess_diagrams as ad
    [drawn] = [d for d in ad.build_diagrams({"level": LEVEL}, steps=[]) if d["file"] == ladder.LADDER_FILE]
    assert drawn["svg"] is None and drawn["skipped"] == "the maturity model defines no Steps."
    [none] = [d for d in ad.build_diagrams({}) if d["file"] == ladder.LADDER_FILE]
    assert none["svg"] is None and "no level result" in (none["skipped"] or "")


def test_two_renders_are_byte_identical() -> None:
    assert ladder.render_ladder(_at(2), STEPS) == ladder.render_ladder(_at(2), STEPS)


def _one_file_from_step_3() -> LevelResult:
    """#1333: Step 1, the check command missing from the instruction file, the Step 3 gates already held."""
    level = _at(1)
    for c in level["conditions"]:
        if GATE_CONDITIONS[c["id"]] == 3 or c["id"] == "layer-0-instructions.1":
            c["state"] = "met"
    assert level["next_step"] is not None
    level["next_step"]["blockers"][0].update({"condition": "layer-0-instructions.2", "state": "unmet"})
    level.update({"ceiling_step": 3, "held_above": ["ci_runs_tests", "review", "linters", "secrets_guard"]})
    return level


def test_held_gates_above_the_step_read_already_in_place() -> None:
    content = ladder.render_ladder(_one_file_from_step_3(), STEPS)
    assert f"{GATE_CHANGE['ci_runs_tests']} ({ladder.ALREADY})" in content
    assert f"{GATE_CHANGE['instructions']} (not yet)" in content
    assert f"{GATE_CHANGE['coverage_gate']} (not yet)" in content
    # a gate held at or below the run's Step stays "in place"
    assert f"{GATE_CHANGE['instructions']} (in place)" in ladder.render_ladder(_at(2), STEPS)


def test_the_step_one_change_reaches_is_marked() -> None:
    content = ladder.render_ladder(_one_file_from_step_3(), STEPS)
    root = ET.fromstring(content.encode("utf-8"))
    marked = [int(r.attrib["data-step"]) for r in root.iter(f"{SVG_NS}rect") if r.attrib.get("data-one-change")]
    assert marked == [3] and ladder.ONE_CHANGE in content
    assert ladder.ONE_CHANGE not in ladder.render_ladder(_at(1), STEPS)
    assert _rungs(content) == {1: "here", 2: "ahead", 3: "ahead", 4: "ahead"}


# A conservative average glyph width for 12px bold sans-serif text, the gate lines' font.
GLYPH_PX = 6.6


def test_every_gate_line_fits_the_drawing_with_its_longest_state() -> None:
    """#1641: one gate per line, and each line, with the longest state a gate can read, ends
    inside the drawing, measured at a conservative average glyph width."""
    start = ladder.RUNG_X + 30 + 18  # the gate band's text start (``_gate_band``)
    longest = max(("in place", "not yet", "not measured", "not applicable", "excluded by owner", ladder.ALREADY),
                  key=len)
    for gate_id, words in GATE_CHANGE.items():
        line = f"Next gates: {words} ({longest});"
        assert start + GLYPH_PX * len(line) <= ladder.WIDTH, gate_id


def test_every_step_sentence_fits_inside_its_rung() -> None:
    """#1779: the rung sentence comes from the model's ``decides``, so a longer one must still fit the rung."""
    for s in STEPS:
        sentence = ladder.meaning(s)
        assert ladder.RUNG_X + 14 + GLYPH_PX * len(sentence) <= ladder.RUNG_X + ladder.RUNG_W, s["step"]


def _held_on_card(level: LevelResult, step: int) -> int:
    from lib.top_card import card_facts
    holding = next(f["text"] for f in card_facts(level, default_model(), {"available": True, "first_run": True})
                   if f["fact_id"] == "holding")
    match = re.search(rf"Holding: (\d+) of \d+ Step {step} gates held", holding)
    assert match, holding
    return int(match.group(1))


@pytest.mark.parametrize("state", ["met_hazard", "not_applicable", "not_measured"])
def test_gates_in_place_plus_carried_in_place_equal_the_cards_held_count(state: str) -> None:
    """#1779: the engine blocks a gate on any condition not met and on a met hazard that names it
    (``level_tally._gate_blocker``); the ladder reads the same, so its in-place counts add up to H."""
    from lib.scoring.level_tally import gate_blockers
    level = _at(3)
    if state == "met_hazard":
        level["conditions"].append({"id": "hz.1", "row": "hz", "level": 1, "grade": "verified", "counted": True,
                                    "state": "met", "polarity": "hazard", "blocks": "ci_runs_tests"})  # type: ignore[typeddict-unknown-key]
    else:
        next(c for c in level["conditions"] if c["id"] == "layer-0-instructions.2")["state"] = state  # type: ignore[typeddict-item]
    step4 = [s for s in STEPS if s["step"] == 4]
    level["next_step"] = {"step": 4, "blockers": gate_blockers(step4, level["conditions"])}  # type: ignore[typeddict-item]
    drawn = sum(1 for g in ladder.new_gates(STEPS, 4) if ladder.gate_state(level, g) == "in place")
    carried = ladder.carried_line(STEPS, 4, level)
    match = re.search(r", (\d+) in place$", carried)
    assert match, carried
    assert drawn + int(match.group(1)) == _held_on_card(level, 4)
