"""The deterministic report's "Capability by Step and practice" section (#1644, part of #1344).

``capability_section(level, model)`` gives one entry per Step and per practice of ``model``,
each in the same three parts, in this order:

- ``Decides:`` the row's or Step's ``decides`` line (``lib/scoring/decision_lines.py``, #1643);
- ``Evidence (<classes>):`` the evidence classes its conditions read (``evidence_classes`` on
  each condition, ``lib/scoring/evidence_classes.py``, #1642), then what this run found: for a
  Step, how many of its gates hold and why the rest do not, then each gate id with its state; for a practice, its conditions by
  state;
- ``Limits:`` its ``blind_to`` line.

The entry's head names the Step and whether it is held, or the practice and the level it holds
from level 1 up; a practice whose level 1 is not measured or set aside says so, never "level 0".
A line the model does not carry is left out, so a model written before #1643 still renders its
evidence. Steps come in Step order; practices fully in place (the level result's ``in_place``
entries at their top level, ``card_facts.fully_in_place``) come first, then the rest, each in
model order, so strengths stay before gaps under Practices.

**Lead decisions** (#1815). When the model names ``lead_decisions`` (a shipped profile;
``lib/scoring/lead_decisions.py``), those rows and Steps open the section under
``LEAD_HEADING``, in the model's order, and are not repeated under Steps or Practices; a named
row the level lists no condition for is left out, as any such row is. A model without the field
has no such heading. ``lead_entries(level, model)`` is those entries alone, which the written
report must open with (``lib/report/lead_opening.py``, #1825). A row whose conditions the level result does not list
(an org row on a single-repository run) is left out; a row the level lists that the model does
not define (a ``--pack`` row, whose pack the run context names but does not hold) follows the
model's rows under its id, with its evidence and no lines, as "In place" names it. A practice
condition counts as held only when counted and met (``level_tally._holds``): a met condition
that is only listed reads "met but listed, not counted" and never raises the level. A row of
hazards only reads "hazard present" or "hazard absent" (#828), never a level. Step gates read
state, as the Step does. The section reads only the level result and
the model: no score, Step or tally moves.

``model`` is ``capability_model(ctx)``: the model the level was computed with
(``profiles.model_for_level``), else the default model, as the diagrams read it; for a run under a custom ``--levels`` file that is neither, the section says so in
one line (``CUSTOM_LINE``) rather than show another model's lines. ``""`` when the run context
has no level block. ``assess_report.py`` renders it as the ``capability`` section of its menu
(``lib/lenses.SECTION_IDS``), after "In place".
Tests: ``tests/test_capability_section.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lib.card_facts import fully_in_place, holds
from lib.model_change import custom_run
from lib.profiles import model_for_level
from lib.scoring.evidence_classes import EVIDENCE_CLASSES
from lib.scoring.lead_decisions import lead_decisions
from lib.scoring.level_tally import default_model
from lib.scoring.levels import MaturityModel, Row, StepDef

HEADING = "## Capability by Step and practice"
_SHAPE = ("Each Step and practice opens with the decision it supports, then the evidence class and what this run "
          "read, then what that evidence cannot show.")
INTRO = f"{_SHAPE} Practices in place come first."
# with lead decisions a named gap can read before a practice in place, so the order claim is scoped
LED_INTRO = f"{_SHAPE} Under Practices, those in place come first."
LEAD_HEADING = "### Decisions that lead"
LEAD_INTRO = ("The maturity model names these decisions for its reader. They read first, in its order, "
              "and are not repeated below.")
CUSTOM_LINE = ("Not shown: the run used a custom maturity model (--levels), whose decision lines the report "
               "cannot read.")

# The words for a condition's state in a practice's evidence line, in the order they are listed.
_STATE_WORDS = (("held", "held"), ("listed", "met but listed, not counted"), ("not_held", "not held"),
                ("not_measured", "not measured"), ("set_aside", "set aside"))
# A hazard row's words: a harm present or absent, never a level reached.
_HAZARD_WORDS = (("present", "present"), ("absent", "absent"), ("not_measured", "not measured"),
                 ("set_aside", "set aside"))


def _conditions(level: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    found = level.get("conditions")
    return [c for c in found if isinstance(c, Mapping)] if isinstance(found, list) else []


def _state(condition: Mapping[str, Any]) -> str:
    if condition.get("disposition") == "excluded_by_owner" or condition.get("state") in ("declined", "not_applicable"):
        return "set_aside"
    if holds(condition):
        return "held"
    return "not_measured" if condition.get("state") == "not_measured" else "not_held"


def _practice_state(condition: Mapping[str, Any]) -> str:
    """A practice condition's state as the tally reads it (``level_tally._holds``): held only when
    counted and met; met but uncounted (config-only, declared, demoted) is ``listed``."""
    state = _state(condition)
    if state == "held" and condition.get("counted") is False:
        return "listed"
    return state


def _hazard_state(condition: Mapping[str, Any]) -> str:
    state = _state(condition)
    if state in ("not_measured", "set_aside"):
        return state
    return "present" if condition.get("state") == "met" else "absent"


def _counts(states: Sequence[str], words: Sequence[tuple[str, str]]) -> str:
    return ", ".join(f"{w} {states.count(s)}" for s, w in words if s in states)


def _classes(conditions: Sequence[Mapping[str, Any]]) -> str:
    found = {e for c in conditions for e in c.get("evidence_classes") or [] if isinstance(e, str)}
    named = ", ".join(e for e in EVIDENCE_CLASSES if e in found)
    return f" ({named})" if named else ""


def _entry(head: str, lines: Mapping[str, Any], evidence: str) -> list[str]:
    out = [head, ""]
    if isinstance(decides := lines.get("decides"), str):
        out.append(f"- Decides: {decides}")
    out.append(f"- Evidence{evidence}")
    if isinstance(blind := lines.get("blind_to"), str):
        out.append(f"- Limits: {blind}")
    return [*out, ""]


def _gate_conditions(step: StepDef, by_id: Mapping[str, Mapping[str, Any]]) -> list[list[Mapping[str, Any]]]:
    """Each gate's conditions, once per gate id: its row's levels 1 to the gate's level."""
    gates = {g["id"]: g for g in step.get("gates", [])}
    return [[c for n in range(1, g["level"] + 1) if (c := by_id.get(f"{g['row']}.{n}")) is not None]
            for g in gates.values()]


def _gate_state(conds: Sequence[Mapping[str, Any]], gate_id: str, hazards: Sequence[Mapping[str, Any]]) -> str:
    """A gate holds when every condition holds and no met hazard blocks it (``level_tally._gate_blocker``)."""
    for cond in conds:
        if not holds(cond):
            return _state(cond)
    if not conds or any(h.get("blocks") == gate_id for h in hazards):
        return "not_held"
    return "held"


def _step_entry(step: StepDef, level: Mapping[str, Any], by_id: Mapping[str, Mapping[str, Any]]) -> list[str]:
    reached = level.get("step")
    nxt = level.get("next_step")
    if isinstance(reached, int) and step["step"] <= reached:
        where = "held"
    elif isinstance(nxt, Mapping) and nxt.get("step") == step["step"]:
        where = "the next Step"
    else:
        where = "not held"
    head = f"**Step {step['step']} · {step['name']}**: {where}."
    gates = _gate_conditions(step, by_id)
    if not gates:
        return _entry(head, step, ": no gates.")
    hazards = [c for c in by_id.values() if c.get("polarity") == "hazard" and c.get("state") == "met"]
    ids = list(dict.fromkeys(g["id"] for g in step.get("gates", [])))
    states = [_gate_state(conds, gid, hazards) for gid, conds in zip(ids, gates)]
    rest = [f"{states.count(s)} {words}" for s, words in _STATE_WORDS[1:] if s in states]
    tail = f"; {', '.join(rest)}" if rest else ""
    classes = _classes([c for conds in gates for c in conds])
    named = "; ".join(f"`{gid}` {dict(_STATE_WORDS)[st]}" for gid, st in zip(ids, states))
    noun = "gate" if len(ids) == 1 else "gates"
    return _entry(head, step, f"{classes}: {states.count('held')} of {len(ids)} {noun} held{tail}. Gates: {named}.")


def _practice_entry(title: str, lines: Mapping[str, Any], conds: Sequence[Mapping[str, Any]]) -> list[str]:
    noun = "condition" if len(conds) == 1 else "conditions"
    if conds and all(c.get("polarity") == "hazard" for c in conds):  # a harm, never a level reached (#828)
        states = [_hazard_state(c) for c in conds]
        where = "present" if "present" in states else "not measured" if "not_measured" in states else "absent"
        return _entry(f"**{title}**: hazard {where}.", lines,
                      f"{_classes(conds)}: {len(conds)} {noun}, {_counts(states, _HAZARD_WORDS)}.")
    by_level = {c.get("level"): c for c in conds}
    reached = 0
    while (c := by_level.get(reached + 1)) is not None and _practice_state(c) == "held":
        reached += 1
    first = _practice_state(by_level[1]) if 1 in by_level else "not_measured"
    top = max((int(c.get("level") or 0) for c in conds), default=0)
    if reached or first in ("not_held", "listed"):  # an unknown first level is never read as level 0
        head = f"**{title}**: level {reached} of {top}."
    else:
        head = f"**{title}**: level 1 {dict(_STATE_WORDS)[first]}, of {top}."
    states = [_practice_state(c) for c in conds]
    return _entry(head, lines, f"{_classes(conds)}: {len(conds)} {noun}, {_counts(states, _STATE_WORDS)}.")


def capability_model(ctx: Mapping[str, Any]) -> MaturityModel | None:
    """The model the run's level was computed with (the default or a shipped profile), the
    default model when the level names neither and the run was not custom, else None."""
    model = model_for_level(ctx.get("level"))
    if model is None and custom_run(ctx):
        return None
    return model or default_model()


def _rows(conditions: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    by_row: dict[str, list[Mapping[str, Any]]] = {}
    for cond in conditions:
        by_row.setdefault(str(cond.get("row")), []).append(cond)
    return by_row


def _named(by_row: Mapping[str, Any], model: MaturityModel) -> list[tuple[str, str]]:
    """The model's lead decisions as ``(kind, id)``, less a named row the level lists nothing for."""
    return [(d["kind"], d["id"]) for d in lead_decisions(model)
            if d["named"] and (d["kind"] == "step" or d["id"] in by_row)]


def _steps(model: MaturityModel) -> dict[str, StepDef]:
    return {str(s["step"]): s for s in sorted(model.get("steps", []), key=lambda s: s["step"])}


def _render(kind: str, key: str, level: Mapping[str, Any], model: MaturityModel) -> list[str]:
    """One Step's or practice's entry."""
    conditions = _conditions(level)
    if kind == "step":
        return _step_entry(_steps(model)[key], level, {str(c.get("id")): c for c in conditions})
    row: Row | None = next((r for r in model["rows"] if r["id"] == key), None)
    return _practice_entry(row["title"] if row else key, row or {}, _rows(conditions)[key])


def lead_entries(level: Any, model: MaturityModel | None) -> str:
    """The entries the section opens with under ``LEAD_HEADING``, without its heading or intro;
    ``""`` when the model names none, or there is no model or level to read."""
    if model is None or not isinstance(level, Mapping) or not _conditions(level):
        return ""
    named = _named(_rows(_conditions(level)), model)
    return "\n".join(line for kind, key in named for line in _render(kind, key, level, model)).rstrip()


def capability_section(level: Any, model: MaturityModel | None) -> str:
    """The section for ``level`` under ``model``; ``CUSTOM_LINE`` when ``model`` is None; ``""`` with no level."""
    if not isinstance(level, Mapping) or not _conditions(level):
        return ""
    if model is None:
        return f"{HEADING}\n\n{CUSTOM_LINE}\n\n"
    by_row = _rows(_conditions(level))
    named = _named(by_row, model)
    lines = [HEADING, "", LED_INTRO if named else INTRO, ""]
    if named:
        lines += [LEAD_HEADING, "", LEAD_INTRO, "", lead_entries(level, model), ""]
    steps = _steps(model)
    rest = [key for key in steps if ("step", key) not in named]
    if rest:
        lines += ["### Steps", ""]
        for key in rest:
            lines += _render("step", key, level, model)
    # the model's rows in its order, then rows only the level lists (a --pack row), by id
    top = {e["row"] for e in fully_in_place(level)}
    known = {r["id"] for r in model["rows"]}
    ids = [r["id"] for r in model["rows"] if r["id"] in by_row] + [i for i in by_row if i not in known]
    ids = [i for i in ids if ("row", i) not in named]
    ordered = [i for i in ids if i in top] + [i for i in ids if i not in top]
    if ordered:
        lines += ["### Practices", ""]
        for rid in ordered:
            lines += _render("row", rid, level, model)
    return "\n".join(lines).rstrip() + "\n\n"
