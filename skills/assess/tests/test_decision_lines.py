"""lib/scoring/decision_lines.py: the ``decides`` and ``blind_to`` lines on rows and Steps (#1643).

Every row and Step of a shipped model (``levels/default.toml`` and both profiles) carries both
lines; a caller's own ``--levels`` model may carry neither and still loads and scores as before.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from typing import Any

import pytest

from lib.plain_english import critical_words, lint
from lib.scoring.decision_lines import LINE_KEYS
from lib.scoring.evidence_classes import criteria_classes
from lib.scoring.level_tally import DEFAULT_LEVELS
from lib.scoring.levels import LevelsError, MaturityModel, evaluate, load_levels, parse_levels

SHIPPED = (DEFAULT_LEVELS, *sorted((DEFAULT_LEVELS.parent / "profiles").glob("*.toml")))
CLASS_PHRASES = ("static evidence", "runtime evidence", "practice evidence")

CUSTOM: dict[str, Any] = {
    "version": "invented-1",
    "rows": [{"id": "owner-file", "title": "Owner file", "scope": "team", "aggregation": "min",
              "levels": [{"level": 1, "truth": ["docs"],
                          "criteria": [{"signal": "owner.present", "op": "eq", "value": True}]}]}],
    "steps": [{"step": 1, "name": "Start"},
              {"step": 2, "name": "Owned", "gates": [{"id": "owner", "row": "owner-file", "level": 1}]}],
}


def _lines(model: MaturityModel) -> list[tuple[str, str, Any]]:
    """Each (where, key, value) of a row's or Step's line, ``None`` when it is absent."""
    out: list[tuple[str, str, Any]] = []
    for row in model["rows"]:
        out += [(f"row {row['id']}", key, row.get(key)) for key in LINE_KEYS]
    for step in model.get("steps", []):
        out += [(f"step {step['step']}", key, step.get(key)) for key in LINE_KEYS]
    return out


def test_the_line_keys_are_decides_and_blind_to() -> None:
    assert LINE_KEYS == ("decides", "blind_to")


def test_the_shipped_models_are_the_default_and_both_profiles() -> None:
    assert [p.name for p in SHIPPED] == ["default.toml", "citizen.toml", "handover.toml"]


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_every_shipped_row_and_step_carries_both_lines(path: Path) -> None:
    model = load_levels(path)
    assert model.get("steps"), path.name
    missing = [(where, key) for where, key, value in _lines(model)
               if not isinstance(value, str) or not value.strip()]
    assert missing == [], (path.name, missing)


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_every_shipped_line_is_plain_english_with_no_critical_word(path: Path) -> None:
    for where, key, value in _lines(load_levels(path)):
        assert lint(value) == [], (path.name, where, key)
        assert critical_words(value) == [], (path.name, where, key)


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_every_shipped_blind_to_names_the_evidence_class_that_would_show_it(path: Path) -> None:
    for where, key, value in _lines(load_levels(path)):
        if key == "blind_to":
            assert any(phrase in value.lower() for phrase in CLASS_PHRASES), (path.name, where)


@pytest.mark.parametrize("path", SHIPPED[1:], ids=lambda p: p.name)
def test_a_profile_row_keeps_the_default_rows_lines_unless_it_is_cut(path: Path) -> None:
    """A row with the default's levels keeps both lines; a row cut to fewer levels words both for
    its own levels, since it may read fewer evidence classes than the default row."""
    default = {row["id"]: row for row in load_levels(DEFAULT_LEVELS)["rows"]}
    for row in load_levels(path)["rows"]:
        base = default.get(row["id"])
        if base is not None and row["levels"] == base["levels"]:
            assert [row.get(k) for k in LINE_KEYS] == [base.get(k) for k in LINE_KEYS], row["id"]


def _claimed(text: str) -> set[str]:
    """The evidence classes a line says show something: every class named before "evidence" in a
    clause that is not the counterfactual ("would show")."""
    out: set[str] = set()
    for clause in re.split(r"[.;]", text):
        if re.search(r"\bwould show\b", clause, flags=re.IGNORECASE):
            continue
        for m in re.finditer(r"\b((?:static|runtime|practice)(?:\s+and\s+(?:static|runtime|practice))*)\s+evidence\b",
                             clause, flags=re.IGNORECASE):
            out |= {w.lower() for w in re.split(r"\s+and\s+", m.group(1))}
    return out


def test_claimed_reads_each_class_said_to_show_something_and_skips_the_counterfactual() -> None:
    assert _claimed("Static and practice evidence show a review. Runtime evidence would show more.") == {
        "static", "practice"}
    assert _claimed("The import graph is static evidence; runtime evidence from CI would show it.") == {"static"}
    assert _claimed("No evidence class reads review depth.") == set()


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_a_blind_to_claims_only_the_evidence_classes_its_criteria_read(path: Path) -> None:
    """A row reads the classes of its criteria (``criteria_classes``); a Step, those of each gate's
    row up to the gate's level. A ``blind_to`` that says a class shows something it never read
    misstates its own evidence."""
    model = load_levels(path)
    rows = {row["id"]: row for row in model["rows"]}

    def read(row_id: str, upto: int) -> set[str]:
        return {c for lv in rows[row_id]["levels"] if lv["level"] <= upto for c in criteria_classes(lv["criteria"])}

    wrong = [(f"row {r['id']}", sorted(_claimed(r["blind_to"]) - read(r["id"], len(r["levels"]))))
             for r in model["rows"]]
    for step in model.get("steps", []):
        classes = set().union(*(read(g["row"], g["level"]) for g in step["gates"]))
        wrong.append((f"step {step['step']}", sorted(_claimed(step["blind_to"]) - classes)))
    assert [w for w in wrong if w[1]] == [], path.name


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_a_decides_line_names_only_levels_its_row_has(path: Path) -> None:
    """Every ``level N`` a row's ``decides`` names is a level of that row, so a cut row never
    describes a level it dropped."""
    for row in load_levels(path)["rows"]:
        top = max(level["level"] for level in row["levels"])
        named = [int(n) for n in re.findall(r"\blevel (\d+)\b", row.get("decides", ""), flags=re.IGNORECASE)]
        assert all(n <= top for n in named), (path.name, row["id"], named, top)


def test_step_3_says_a_ci_check_existing_is_not_a_check_that_catches_a_change() -> None:
    """The fleet-review comment on #1344: configuration-only and test-only repositories reach Step 3."""
    step = next(s for s in load_levels(DEFAULT_LEVELS)["steps"] if s["step"] == 3)
    assert "CI runs a test command, not whether" in step["blind_to"]
    assert "configuration-only" in step["blind_to"] and "test-only" in step["blind_to"]
    assert "review evidence" in step["blind_to"]


def test_a_custom_model_without_the_lines_loads_and_scores_as_before() -> None:
    model = parse_levels(CUSTOM)
    assert all(value is None for _, _, value in _lines(model))
    group = {"name": "g", "settings": None, "repos": {"svc": {"owner": {"present": True}}}}
    with_lines = copy.deepcopy(CUSTOM)
    with_lines["rows"][0].update(decides="Who to ask about a change.", blind_to="Whether the owner answers.")
    with_lines["steps"][1].update(decides="An owner is named.", blind_to="Whether the owner reads changes.")
    assert evaluate(model, group) == evaluate(parse_levels(with_lines), group)  # type: ignore[arg-type]


def test_the_lines_load_onto_the_row_and_the_step() -> None:
    data = copy.deepcopy(CUSTOM)
    data["rows"][0].update(decides="Who to ask.", blind_to="Whether they answer.")
    data["steps"][0].update(decides="Nothing is asked.", blind_to="Everything.")
    model = parse_levels(data)
    assert (model["rows"][0]["decides"], model["rows"][0]["blind_to"]) == ("Who to ask.", "Whether they answer.")
    assert (model["steps"][0]["decides"], model["steps"][0]["blind_to"]) == ("Nothing is asked.", "Everything.")
    assert "decides" not in model["steps"][1]


@pytest.mark.parametrize("key", LINE_KEYS)
@pytest.mark.parametrize("value", ["", "   ", 3, ["a line"]])
@pytest.mark.parametrize("where", ["rows", "steps"])
def test_an_empty_or_non_text_line_is_refused(key: str, value: Any, where: str) -> None:
    data = copy.deepcopy(CUSTOM)
    data[where][0][key] = value
    with pytest.raises(LevelsError, match=f"'{key}' must be a non-empty string"):
        parse_levels(data)


@pytest.mark.parametrize("path", SHIPPED, ids=lambda p: p.name)
def test_step_3_says_read_this_step(path: Path) -> None:
    """#1644: Step 3's ``blind_to`` names the Step it sits on as "this Step"."""
    step = next(s for s in load_levels(path).get("steps", []) if s["step"] == 3)
    assert "read this Step as a check on files" in step["blind_to"], path.name
