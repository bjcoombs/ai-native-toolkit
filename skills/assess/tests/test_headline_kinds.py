"""The headline kind of the top card and its code-constant disclosures (lib/headline_kinds.py, #1697).

Each of the four kinds (``step``, ``readiness``, ``rollup``, ``level``) is pinned here: the
headline the card leads with, the disclosures it ends with in order, and the finalize step
stopping a run whose report changes one disclosure by a single character. An unknown kind is
an error, never a default; the default run stays kind ``step`` with no disclosure, so its card
is unchanged (the goldens in ``tests/test_card_construction.py`` pin it).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from assess_finalize import FinalizeValidationError, finalize_run
from lib.exec_summary import summarised
from lib.headline_kinds import (DISCLOSURES, HEADLINE_KINDS, KIND_DISCLOSURES, HeadlineKindError, disclosure_errors,
                                kind_for, require_kind)
from lib.profiles import ModelChoice, resolve
from lib.run import core_scans
from lib.scoring.headline import headline
from lib.scoring.level_tally import LEVEL_READS, default_model
from lib.scoring.levels import MaturityModel
from lib.top_card import PROFILES_URL, card_facts, card_lines
from test_assess_finalize import _seed_log_md, _seed_run_context
from test_profiles import HANDOVER_MET
from test_top_card import KNOWN, _below, _cond, _level, _top

MODEL = default_model()
# A custom model with no Steps: two practices, the first with two levels.
FLAT: MaturityModel = {"version": "flat-1", "rows": [
    {"id": "docs", "title": "Docs", "scope": "team", "aggregation": "min",
     "levels": [{"level": 1, "truth": ["docs"], "criteria": []}, {"level": 2, "truth": ["docs"], "criteria": []}]},
    {"id": "tests", "title": "Tests", "scope": "team", "aggregation": "min",
     "levels": [{"level": 1, "truth": ["tests"], "criteria": []}]},
]}  # type: ignore[typeddict-item]


def _flat(docs2: str = "met", tests1: str = "met") -> dict[str, Any]:
    return _level(None, None, [_cond("docs.1"), _cond("docs.2", docs2), _cond("tests.1", tests1)])


def test_the_kinds_are_a_closed_set_in_code() -> None:
    assert HEADLINE_KINDS == ("step", "readiness", "rollup", "level")
    assert [require_kind(k) for k in HEADLINE_KINDS] == list(HEADLINE_KINDS)


@pytest.mark.parametrize("value", ["lens", "Step", "", None, 3])
def test_an_unknown_kind_is_an_error_not_a_default(value: Any) -> None:
    with pytest.raises(HeadlineKindError, match="step, readiness, rollup, level"):
        require_kind(value)
    with pytest.raises(HeadlineKindError):
        card_facts(_below(), MODEL, KNOWN, kind=value)  # type: ignore[arg-type]


def test_each_kind_names_its_disclosures_in_order_and_each_text_lives_once() -> None:
    assert KIND_DISCLOSURES == {
        "step": (),
        "readiness": ("unmeasured_not_met", "model_scope"),
        "rollup": ("not_attestation", "unmeasured_not_met", "token_scope", "plan_gates"),
        "level": ("not_attestation", "unmeasured_not_met", "model_scope"),
    }
    used = {d for ids in KIND_DISCLOSURES.values() for d in ids}
    assert used == set(DISCLOSURES)
    assert DISCLOSURES["not_attestation"].startswith("Not an attestation: ")
    assert DISCLOSURES["unmeasured_not_met"].startswith("Not measured is not met: ")


def test_the_run_kind_follows_the_model() -> None:
    assert kind_for("default", MODEL) == "step"
    assert kind_for("file", MODEL) == "step"
    assert kind_for("profile", MODEL) == "readiness"
    # a model without Steps never opens on a Step it does not have
    assert kind_for("file", FLAT) == "readiness"


def test_step_headline_is_the_card_as_it_was() -> None:
    lines = card_lines(_below(), MODEL, KNOWN)  # type: ignore[arg-type]
    assert card_lines(_below(), MODEL, KNOWN, kind="step") == lines  # type: ignore[arg-type]
    assert lines[0] == "Step 3 of 4: unattended agent changes."
    block = summarised(headline(_top(), MODEL), _top(), KNOWN, MODEL)
    assert block["kind"] == "step"
    assert not any(text in block["summary_markdown"] for text in DISCLOSURES.values())


def test_a_step_headline_needs_a_model_with_steps() -> None:
    with pytest.raises(HeadlineKindError, match="Steps"):
        card_facts(_flat(), FLAT, KNOWN, kind="step")


def test_readiness_headline_is_the_verdict_in_bold() -> None:
    choice = resolve("handover", None)
    level = core_scans.level(*(HANDOVER_MET.get(k) for k in LEVEL_READS), choice)
    block = core_scans.headline(level, None, choice)
    assert block["kind"] == "readiness"
    paragraphs = block["summary_markdown"].split("\n\n")
    assert paragraphs[1] == f"**Ready for handover ([profile: handover]({PROFILES_URL}/handover.toml)).**"
    assert paragraphs[2].startswith("Holding [Step](")  # the Step stays, no longer the headline
    assert paragraphs[-2:] == [DISCLOSURES[d] for d in KIND_DISCLOSURES["readiness"]]
    assert block["summary_lines"][-2:] == paragraphs[-2:]


def test_a_model_without_steps_leads_with_its_verdict() -> None:
    choice = ModelChoice(FLAT, "file", "flat.toml")
    block = summarised(headline(_flat(docs2="unmet"), FLAT), _flat(docs2="unmet"), KNOWN, FLAT, choice)
    assert block["kind"] == "readiness"
    paragraphs = block["summary_markdown"].split("\n\n")
    assert paragraphs[1] == ("**Not every practice met (model: `flat.toml`). "
                             "Missing: Docs, level 2 (not met) [not in the default model].**")
    assert "defines no Steps" not in block["summary_markdown"]


def test_readiness_over_the_default_model_states_the_generic_verdict() -> None:
    block = summarised(headline(_top(), MODEL), _top(), KNOWN, MODEL, kind="readiness")
    lead = block["summary_markdown"].split("\n\n")[0]
    assert lead.startswith("**Not every practice met (model: `default`). Missing: ")


def test_rollup_headline_counts_the_four_states() -> None:
    conds = [_cond("a.1"), _cond("b.1", "unmet"), _cond("c.1", "not_measured"),
             {**_cond("d.1", "not_measured"), "disposition": "excluded_by_owner"}, _cond("e.1")]
    lines = card_lines(_level(3, None, conds), MODEL, KNOWN, kind="rollup")  # type: ignore[arg-type]
    assert lines[0] == ("Roll-up of 5 conditions: held 2, not held 1, not measured 1, "
                        "excluded by the owner 1.")
    assert not any(line.startswith(("Holding", "Blocks", "Step ")) for line in lines)
    assert lines[-4:] == [DISCLOSURES[d] for d in KIND_DISCLOSURES["rollup"]]


def test_rollup_reads_a_hazard_present_as_not_held() -> None:
    conds = [{**_cond("h.1"), "polarity": "hazard"}, {**_cond("i.1", "unmet"), "polarity": "hazard"}]
    lead = card_lines(_level(1, None, conds), MODEL, KNOWN, kind="rollup")[0]  # type: ignore[arg-type]
    assert lead.startswith("Roll-up of 2 conditions: held 1, not held 1, ")


def test_level_headline_names_the_level_every_practice_holds() -> None:
    # out of the fewest levels a practice defines (Tests has one), so the level named exists in each
    assert card_lines(_flat(), FLAT, KNOWN, kind="level")[0] == "Level 1 of 1: every practice holds level 1."  # type: ignore[arg-type]
    below = card_lines(_flat(tests1="not_measured"), FLAT, KNOWN, kind="level")  # type: ignore[arg-type]
    # an unread practice is not measured, never a gap (#1640)
    assert below[0] == "Below level 1 of 1 across 2 practices: level 1 not measured for 1."
    unmet = card_lines(_flat(tests1="unmet"), FLAT, KNOWN, kind="level")[0]  # type: ignore[arg-type]
    assert unmet == "Below level 1 of 1 across 2 practices: level 1 not held for 1."
    level = _level(None, None, [_cond("docs.1"), _cond("docs.2"),
                                {**_cond("tests.1", "not_measured"), "disposition": "excluded_by_owner"}])
    excluded = card_lines(level, FLAT, KNOWN, kind="level")[0]  # type: ignore[arg-type]
    assert excluded == "Below level 1 of 1 across 2 practices: level 1 excluded by the owner for 1."
    assert below[-3:] == [DISCLOSURES[d] for d in KIND_DISCLOSURES["level"]]


def _report(kind: str) -> str:
    texts = "\n\n".join(DISCLOSURES[d] for d in KIND_DISCLOSURES[kind])  # type: ignore[index]
    return f"# Codebase Assessment: demo\n\n**Card.**\n\n{texts}\n\n## Top 3 Actions\n"


def _block(kind: Any) -> dict[str, Any]:
    return {"available": True, "kind": kind, "summary_markdown": "**Card.**"}


@pytest.mark.parametrize("kind", [k for k in HEADLINE_KINDS if KIND_DISCLOSURES[k]])
def test_finalize_names_a_disclosure_changed_by_one_character(kind: str, tmp_path: Path) -> None:
    report = tmp_path / "assess-report.md"
    report.write_text(_report(kind), encoding="utf-8")
    assert disclosure_errors(_block(kind), report) == []
    for d in KIND_DISCLOSURES[kind]:  # type: ignore[index]
        text = DISCLOSURES[d]
        report.write_text(_report(kind).replace(text, text[:-1] + "!", 1), encoding="utf-8")
        errors = disclosure_errors(_block(kind), report)
        assert len(errors) == 1 and f"the {d} disclosure" in errors[0]


def test_a_step_run_and_a_context_before_kinds_need_no_disclosure(tmp_path: Path) -> None:
    report = tmp_path / "assess-report.md"
    report.write_text("# Codebase Assessment: demo\n", encoding="utf-8")
    assert disclosure_errors(_block("step"), report) == []
    assert disclosure_errors({"available": True, "summary_markdown": "**Card.**"}, report) == []
    assert disclosure_errors(None, report) == []
    # no card rendered (counts-only, or an unavailable headline): nothing to disclose beside it
    assert disclosure_errors({**_block("rollup"), "summary_markdown": ""}, report) == []


def test_an_unknown_kind_or_an_absent_report_is_named(tmp_path: Path) -> None:
    assert "'lens'" in disclosure_errors(_block("lens"), tmp_path / "assess-report.md")[0]
    assert "'lens'" in disclosure_errors({**_block("lens"), "summary_markdown": ""}, tmp_path / "x.md")[0]
    absent = disclosure_errors(_block("level"), tmp_path / "assess-report.md")
    assert len(absent) == 1 and "not_attestation, unmeasured_not_met, model_scope" in absent[0]


def _seed(assess_dir: Path, kind: str, report: str) -> None:
    _seed_log_md(assess_dir)
    _seed_run_context(assess_dir)
    ctx = json.loads((assess_dir / "run-context.json").read_text(encoding="utf-8"))
    ctx["headline"] = _block(kind)
    (assess_dir / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    (assess_dir / "assess-report.md").write_text(report, encoding="utf-8")
    (assess_dir / "finalize-input.json").write_text(json.dumps({"top_action": "x", "hotspot_actions": {}}),
                                                    encoding="utf-8")


def test_finalize_stops_the_run_before_writing(tmp_assess_dir: Path) -> None:
    text = DISCLOSURES["token_scope"]
    _seed(tmp_assess_dir, "rollup", _report("rollup").replace(text, text.replace(" ", "  ", 1), 1))
    with pytest.raises(FinalizeValidationError, match="token_scope"):
        finalize_run(assess_dir=tmp_assess_dir)
    assert "(LLM fills in)" in (tmp_assess_dir / "log.md").read_text(encoding="utf-8")


def test_finalize_passes_a_report_holding_every_disclosure(tmp_assess_dir: Path) -> None:
    _seed(tmp_assess_dir, "rollup", _report("rollup"))
    finalize_run(assess_dir=tmp_assess_dir)
    assert "(LLM fills in)" not in (tmp_assess_dir / "log.md").read_text(encoding="utf-8")


def test_rollup_names_not_applicable_declined_and_waiting_apart_from_not_held() -> None:
    # #1698: "not held" counts only measured conditions that do not hold; the rest are named
    conds = [_cond("a.1"), _cond("b.1", "unmet"), _cond("c.1", "not_applicable"), _cond("d.1", "declined"),
             {**_cond("e.1", "not_applicable"), "reason": "requires:a.1"},
             {**_cond("f.1", "not_measured"), "reason": "requires:c.1"}, _cond("g.1", "not_measured")]
    lead = card_lines(_level(1, None, conds), MODEL, KNOWN, kind="rollup")[0]  # type: ignore[arg-type]
    assert lead == ("Roll-up of 7 conditions: held 1, not held 1, not measured 1, excluded by the owner 0, "
                    "not applicable 1, declined 1, waiting on another condition 2.")


def test_a_lens_disclosure_list_replaces_the_kinds_in_its_order() -> None:
    conds = [_cond("a.1")]
    ids = ("not_attestation", "unmeasured_not_met", "token_scope", "plan_gates", "model_scope")
    lines = card_lines(_level(1, None, conds), MODEL, KNOWN, kind="rollup", disclosures=ids)  # type: ignore[arg-type]
    assert lines[-5:] == [DISCLOSURES[d] for d in ids]
