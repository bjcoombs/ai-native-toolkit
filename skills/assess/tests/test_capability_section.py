"""lib/report/capability_section.py: each Step and practice leads with its decision, then evidence, then limits (#1644)."""
from __future__ import annotations

import re
from typing import Any

from assess_report import render_report
from lib.report.capability_section import CUSTOM_LINE, HEADING, capability_section
from lib.scoring.level_tally import default_model, level_result
from lib.scoring.levels import MaturityModel, parse_levels
from test_assess_report import _full_ctx

INVENTED: dict[str, Any] = {
    "version": "invented-1",
    "rows": [
        {"id": "owner-file", "title": "Owner file", "scope": "team", "aggregation": "min",
         "decides": "Whether a person owns each change.", "blind_to": "Static evidence only; practice would show it.",
         "levels": [{"level": 1, "truth": ["docs"], "criteria": [{"signal": "owner.present", "op": "eq", "value": True}]},
                    {"level": 2, "truth": ["docs"], "criteria": [{"signal": "owner.fresh", "op": "eq", "value": True}]}]},
        {"id": "guide", "title": "Guide file", "scope": "team", "aggregation": "min",
         "decides": "Whether a guide names the check.", "blind_to": "The scan reads the file; runtime would show use.",
         "levels": [{"level": 1, "truth": ["docs"], "criteria": [{"signal": "guide.present", "op": "eq", "value": True}]}]},
    ],
    "steps": [{"step": 1, "name": "Start", "decides": "A person writes each change.", "blind_to": "No gates."},
              {"step": 2, "name": "Owned", "decides": "An agent may propose changes.", "blind_to": "Files only.",
               "gates": [{"id": "owner", "row": "owner-file", "level": 2}]}],
}


def _model() -> MaturityModel:
    return parse_levels(INVENTED)


def _level(**states: str) -> dict[str, Any]:
    conds = [{"id": cid, "row": cid.rpartition(".")[0], "level": int(cid.rpartition(".")[2]), "state": st,
              "evidence_classes": ["static"]} for cid, st in states.items()]
    return {"conditions": conds, "step": 1, "next_step": {"step": 2, "blockers": []},
            "in_place": [{"row": "guide", "level": 1, "top": True, "gates": []}]}


def _entries(section: str) -> list[list[str]]:
    """Each entry's bullet labels, in order, keyed by its bold head line."""
    out: list[list[str]] = []
    for line in section.splitlines():
        if line.startswith("**"):
            out.append([])
        elif line.startswith("- ") and out:
            out[-1].append(re.match(r"- (\w+)", line).group(1))  # type: ignore[union-attr]
    return out


def test_every_step_and_practice_reads_decides_then_evidence_then_limits() -> None:
    section = capability_section(_level(**{"owner-file.1": "met", "owner-file.2": "not_measured", "guide.1": "met"}),
                                 _model())
    assert section.startswith(f"{HEADING}\n\n")
    assert _entries(section) == [["Decides", "Evidence", "Limits"]] * 4
    assert "**Step 2 · Owned**: the next Step." in section
    assert "- Evidence (static): 0 of 1 gate held; 1 not measured. Gates: `owner` not measured." in section
    assert "**Owner file**: level 1 of 2." in section
    assert "- Evidence (static): 2 conditions, held 1, not measured 1." in section


def test_practices_in_place_come_first() -> None:
    section = capability_section(_level(**{"owner-file.1": "unmet", "owner-file.2": "unmet", "guide.1": "met"}),
                                 _model())
    assert section.index("**Guide file**") < section.index("**Owner file**")
    assert section.index("### Steps") < section.index("### Practices")


def test_a_practice_not_measured_never_reads_level_0() -> None:
    section = capability_section(_level(**{"owner-file.1": "not_measured", "owner-file.2": "not_measured",
                                           "guide.1": "unmet"}), _model())
    assert "**Owner file**: level 1 not measured, of 2." in section
    assert "**Guide file**: level 0 of 1." in section
    assert "level 0 of 2" not in section


def test_a_met_condition_only_listed_never_raises_the_level() -> None:
    level = _level(**{"owner-file.1": "met", "owner-file.2": "met", "guide.1": "met"})
    level["conditions"][1]["counted"] = False
    section = capability_section(level, _model())
    assert "**Owner file**: level 1 of 2." in section
    assert "- Evidence (static): 2 conditions, held 1, met but listed, not counted 1." in section


def test_a_hazard_row_reads_present_or_absent_never_a_level() -> None:
    model = parse_levels({**INVENTED, "rows": [*INVENTED["rows"], {
        "id": "skip-label", "title": "CI skip label", "scope": "team", "aggregation": "min",
        "levels": [{"level": 1, "truth": ["behaviour"], "polarity": "hazard",
                    "criteria": [{"signal": "ci.skip", "op": "eq", "value": True}]}]}]})
    for state, words in (("met", "hazard present"), ("unmet", "hazard absent"), ("not_measured", "hazard not measured")):
        level = _level(**{"guide.1": "met", "skip-label.1": state})
        level["conditions"][1]["polarity"] = "hazard"
        section = capability_section(level, model)
        assert f"**CI skip label**: {words}." in section, state
        assert "**CI skip label**: level" not in section


def test_a_pack_row_follows_the_model_rows_under_its_id() -> None:
    level = _level(**{"guide.1": "unmet", "owner-file.1": "unmet", "pack-row.1": "met"})
    section = capability_section(level, _model())
    assert section.index("**Owner file**") < section.index("**pack-row**: level 1 of 1.")
    assert "**pack-row**: level 1 of 1.\n\n- Evidence (static): 1 condition, held 1.\n" in section


def test_a_custom_model_says_so_and_no_level_renders_nothing() -> None:
    level = _level(**{"guide.1": "met"})
    assert capability_section(level, None) == f"{HEADING}\n\n{CUSTOM_LINE}\n\n"
    assert capability_section(None, _model()) == ""
    assert capability_section({"conditions": []}, _model()) == ""


def test_a_model_without_lines_keeps_its_evidence() -> None:
    bare = {**INVENTED, "rows": [{k: v for k, v in r.items() if k not in ("decides", "blind_to")}
                                 for r in INVENTED["rows"]]}
    section = capability_section(_level(**{"guide.1": "met"}), parse_levels(bare))
    assert "**Guide file**: level 1 of 1.\n\n- Evidence (static): 1 condition, held 1.\n" in section


def test_every_shipped_step_and_practice_appears_once_in_order() -> None:
    model = default_model()
    level = level_result(model, {})
    section = capability_section(level, model)
    assert _entries(section) == [["Decides", "Evidence", "Limits"]] * (len(model["steps"]) + len(
        {c["row"] for c in level["conditions"]}))
    rows = {c["row"] for c in level["conditions"]}
    heads = [line.split("**")[1] for line in section.splitlines() if line.startswith("**")]
    assert heads == ([f"Step {s['step']} · {s['name']}" for s in model["steps"]]
                     + [r["title"] for r in model["rows"] if r["id"] in rows])
    for step in model["steps"]:
        assert section.count(f"**Step {step['step']} · {step['name']}**") == 1
        assert f"- Decides: {step['decides']}" in section


def test_the_report_renders_it_after_in_place_and_before_catalogue_coverage() -> None:
    ctx = {**_full_ctx(), "level": level_result(default_model(), {})}
    report = render_report(ctx, "repo")
    headings = [line for line in report.splitlines() if line.startswith("## ")]
    assert headings[headings.index(HEADING) + 1] == "## Catalogue Coverage"
    assert HEADING not in render_report(_full_ctx(), "repo")
