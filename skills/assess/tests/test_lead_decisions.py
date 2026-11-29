"""lib/scoring/lead_decisions.py: a model's ``lead_decisions`` field and the lead order (#1645).

A profile names the rows and Steps whose ``decides`` lines lead the report, in order; the
rest follow in model order. A model without the field, the default among them, leads in
model order. The field never moves a level, a condition, the tally, a Step or the rules hash.
"""
from __future__ import annotations

import copy
from typing import Any

import pytest

from lib.fleet.fleet_method import rules_sha256
from lib.profiles import ModelChoice, profile_path, resolve, run_level
from lib.scoring.lead_decisions import LEAD_KEY, lead_decisions, lead_order
from lib.scoring.level_tally import default_model
from lib.scoring.levels import LevelsError, load_levels, parse_levels
from test_profiles import HANDOVER_MET

CUSTOM: dict[str, Any] = {
    "version": "invented-1",
    "rows": [
        {"id": "owner-file", "title": "Owner file", "scope": "team", "aggregation": "min",
         "decides": "Who to ask about a change.", "blind_to": "Whether the owner answers, practice evidence.",
         "levels": [{"level": 1, "truth": ["docs"],
                     "criteria": [{"signal": "owner.present", "op": "eq", "value": True}]}]},
        {"id": "runbook", "title": "Runbook", "scope": "team", "aggregation": "min",
         "decides": "Whether an on-call person can act alone.", "blind_to": "Whether it works, runtime evidence.",
         "levels": [{"level": 1, "truth": ["docs"],
                     "criteria": [{"signal": "runbook.present", "op": "eq", "value": True}]}]},
    ],
    "steps": [{"step": 1, "name": "Start", "decides": "Nothing is asked.", "blind_to": "Everything."},
              {"step": 2, "name": "Owned", "decides": "An owner is named.", "blind_to": "Whether they read.",
               "gates": [{"id": "owner", "row": "owner-file", "level": 1}]}],
}


def _with_lead(lead: Any) -> dict[str, Any]:
    data = copy.deepcopy(CUSTOM)
    data[LEAD_KEY] = lead
    return data


def test_the_key_is_lead_decisions() -> None:
    assert LEAD_KEY == "lead_decisions"


def test_a_model_without_the_field_leads_in_model_order() -> None:
    model = parse_levels(CUSTOM)
    assert LEAD_KEY not in model
    assert lead_order(model) == [{"row": "owner-file"}, {"row": "runbook"}, {"step": 1}, {"step": 2}]


def test_the_default_model_leads_in_model_order() -> None:
    model = default_model()
    assert LEAD_KEY not in model
    expected = [{"row": r["id"]} for r in model["rows"]] + [{"step": s["step"]} for s in model["steps"]]
    assert lead_order(model) == expected


def test_the_named_entries_lead_in_their_order_and_the_rest_follow_in_model_order() -> None:
    model = parse_levels(_with_lead([{"step": 2}, {"row": "runbook"}]))
    assert model[LEAD_KEY] == [{"step": 2}, {"row": "runbook"}]
    assert lead_order(model) == [{"step": 2}, {"row": "runbook"}, {"row": "owner-file"}, {"step": 1}]


def test_lead_decisions_carries_each_name_and_decides_line_in_lead_order() -> None:
    model = parse_levels(_with_lead([{"step": 2}, {"row": "runbook"}]))
    assert lead_decisions(model)[:2] == [
        {"kind": "step", "id": "2", "name": "Owned", "decides": "An owner is named.", "named": True},
        {"kind": "row", "id": "runbook", "name": "Runbook", "decides": "Whether an on-call person can act alone.",
         "named": True},
    ]
    assert [d["named"] for d in lead_decisions(model)] == [True, True, False, False]


def test_a_row_or_step_without_a_decides_line_is_left_out_of_the_model_order() -> None:
    data = copy.deepcopy(CUSTOM)
    del data["rows"][1]["decides"]
    del data["steps"][0]["decides"]
    assert lead_order(parse_levels(data)) == [{"row": "owner-file"}, {"step": 2}]


@pytest.mark.parametrize(("entry", "name"), [({"row": "no-such-row"}, "no-such-row"), ({"step": 9}, "Step 9")])
def test_an_unknown_row_or_step_fails_to_load_naming_it(entry: dict[str, Any], name: str) -> None:
    with pytest.raises(LevelsError, match=f"lead_decisions: .*{name}"):
        parse_levels(_with_lead([entry]))


def test_a_named_entry_without_a_decides_line_fails_to_load() -> None:
    data = _with_lead([{"row": "runbook"}])
    del data["rows"][1]["decides"]
    with pytest.raises(LevelsError, match="lead_decisions: row 'runbook' has no 'decides' line"):
        parse_levels(data)


@pytest.mark.parametrize("lead", [
    [], "owner-file", [{"row": "owner-file"}, {"row": "owner-file"}], [{"row": "owner-file", "step": 1}],
    [{"title": "Owner file"}], [{"row": 3}], [{"step": "2"}], [{"step": True}], ["owner-file"],
])
def test_a_malformed_field_fails_to_load(lead: Any) -> None:
    with pytest.raises(LevelsError, match="lead_decisions"):
        parse_levels(_with_lead(lead))


def test_the_field_moves_no_score_and_no_rules_hash() -> None:
    plain = parse_levels(CUSTOM)
    led = parse_levels(_with_lead([{"row": "runbook"}]))
    ctx = {"owner": {"present": True}, "runbook": {"present": False}}
    assert run_level(ctx, ModelChoice(plain, "file", "x.toml")) == run_level(ctx, ModelChoice(led, "file", "x.toml"))
    assert rules_sha256(plain) == rules_sha256(led)


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_each_shipped_profile_names_its_lead_decisions(name: str) -> None:
    model = load_levels(profile_path(name))
    lead = model.get(LEAD_KEY)
    assert lead, name
    assert lead_order(model)[:len(lead)] == lead


def test_a_handover_run_leads_with_its_named_decisions_and_scores_as_without_them() -> None:
    choice = resolve("handover", None)
    named = choice.model[LEAD_KEY]
    assert [{"row": d["id"]} if d["kind"] == "row" else {"step": int(d["id"])}
            for d in lead_decisions(choice.model)][:len(named)] == named
    stripped = {k: v for k, v in choice.model.items() if k != LEAD_KEY}
    bare = ModelChoice(stripped, choice.kind, choice.name)  # type: ignore[arg-type]
    assert run_level(HANDOVER_MET, choice) == run_level(HANDOVER_MET, bare)
    assert rules_sha256(choice.model) == rules_sha256(bare.model)


def test_a_layered_pack_row_follows_the_named_entries_in_the_run_model() -> None:
    from lib.pack_layering import layer_packs
    from lib.packs import Pack

    base = parse_levels(_with_lead([{"row": "runbook"}]))
    pack_row = {**copy.deepcopy(base["rows"][0]), "id": "pager", "title": "Pager", "decides": "Who is woken at night."}
    pack: Pack = {"name": "team", "version": "1", "kind": "practice", "checks": [], "rows": [pack_row], "sha256": "0"}
    model = layer_packs(base, "x.toml", [pack])
    assert lead_order(model) == [{"row": "runbook"}, {"row": "owner-file"}, {"row": "pager"}, {"step": 1}, {"step": 2}]
