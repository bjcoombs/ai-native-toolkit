"""Which ``decides`` lines lead the capability section: a model's optional ``lead_decisions`` field (#1645, part of #1344).

A maturity model, in practice a shipped profile, may name the rows and Steps whose ``decides``
lines (``lib.scoring.decision_lines``) lead for its reader, in order:

```toml
lead_decisions = [{ row = "layer-5-ci" }, { step = 3 }]
```

``parse_lead`` validates the field when ``lib.scoring.levels`` loads the model and raises
``LevelsError`` naming the fault: an empty or non-array field, an entry that is not one
``row`` (a row id) or ``step`` (a Step number) key, an unknown row or Step (named), a
duplicate, or a named row or Step with no ``decides`` line. ``lead_order(model)`` is the
whole order: the named entries, then every other row and Step that carries a ``decides`` line,
in model order (rows, then Steps). ``lead_decisions(model)`` gives the same order with each
entry's kind, id, name (a row's title or a Step's name), ``decides`` line and whether the model
named it.

Two renderers read the named entries (#1815): the deterministic report's capability section
(``lib/report/capability_section.py``) and the fleet page's (``lib/fleet/fleet_page_data.py``).
Each draws them first, under "Decisions that lead", and keeps its own order for the rest
(Steps, then practices). A model without the field, the default model among them, has no such
heading. A ``--pack`` row is never named, so it reads among the rest.

The written report (``.assess/assess-report.md``) opens with the same entries as the deterministic
one, and finalize refuses one that does not (``lib/report/lead_opening.py``, #1825).

The field selects decisions only. It never changes a level, a condition, the tally or a Step,
and ``lib.fleet.fleet_method`` leaves it out of the rules hash. Where report sections go is
the lens's job (``lenses/``), not the model's.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, Final, Literal, Sequence, TypedDict

from lib.scoring.levels_fields import LevelsError

if TYPE_CHECKING:  # levels imports this module to load the field
    from lib.scoring.levels import MaturityModel, Row, StepDef

LEAD_KEY: Final = "lead_decisions"


class LeadRef(TypedDict, total=False):
    """One entry: exactly one of ``row`` (a row id) or ``step`` (a Step number)."""

    row: str
    step: int


class LeadDecision(TypedDict):
    kind: Literal["row", "step"]
    id: str  # the row id, or the Step number as text
    name: str  # the row's title or the Step's name
    decides: str
    named: bool  # True when the model's lead_decisions names it


def parse_lead(raw: Any, rows: Sequence[Row], steps: Sequence[StepDef]) -> list[LeadRef]:
    """The validated ``lead_decisions`` entries; ``LevelsError`` naming the first fault."""
    if not isinstance(raw, list) or not raw:
        raise LevelsError(f"{LEAD_KEY}: must be a non-empty array of {{ row = ... }} or {{ step = ... }} tables")
    row_by_id = {row["id"]: row for row in rows}
    step_by_number = {step["step"]: step for step in steps}
    out: list[LeadRef] = []
    for entry in raw:
        if not isinstance(entry, dict) or len(entry) != 1 or set(entry) - {"row", "step"}:
            raise LevelsError(f"{LEAD_KEY}: each entry is one table with one key, 'row' or 'step' (got {entry!r})")
        ref: LeadRef
        target: Row | StepDef
        if "row" in entry:
            row_id = entry["row"]
            if not isinstance(row_id, str):
                raise LevelsError(f"{LEAD_KEY}: 'row' must be a row id (got {row_id!r})")
            if row_id not in row_by_id:
                raise LevelsError(f"{LEAD_KEY}: unknown row {row_id!r}")
            target, where, ref = row_by_id[row_id], f"row {row_id!r}", {"row": row_id}
        else:
            number = entry["step"]
            if not isinstance(number, int) or isinstance(number, bool):
                raise LevelsError(f"{LEAD_KEY}: 'step' must be a Step number (got {number!r})")
            if number not in step_by_number:
                raise LevelsError(f"{LEAD_KEY}: unknown Step {number}")
            target, where, ref = step_by_number[number], f"Step {number}", {"step": number}
        if ref in out:
            raise LevelsError(f"{LEAD_KEY}: {where} is named twice")
        if "decides" not in target:
            raise LevelsError(f"{LEAD_KEY}: {where} has no 'decides' line to lead with")
        out.append(ref)
    return out


def _model_order(model: MaturityModel) -> list[LeadRef]:
    refs: list[LeadRef] = [{"row": row["id"]} for row in model["rows"] if "decides" in row]
    return refs + [{"step": step["step"]} for step in model.get("steps", []) if "decides" in step]


def lead_order(model: MaturityModel) -> list[LeadRef]:
    """The named entries in their order, then every other row and Step with a ``decides`` line in model order."""
    named = list(model.get("lead_decisions", []))
    return named + [ref for ref in _model_order(model) if ref not in named]


def lead_decisions(model: MaturityModel) -> list[LeadDecision]:
    """``lead_order`` with each entry's kind, id, name and ``decides`` line."""
    rows = {row["id"]: row for row in model["rows"]}
    steps = {step["step"]: step for step in model.get("steps", [])}
    named = model.get("lead_decisions", [])
    out: list[LeadDecision] = []
    for ref in lead_order(model):
        if "row" in ref:
            row = rows[ref["row"]]
            out.append({"kind": "row", "id": row["id"], "name": row["title"], "decides": row["decides"],
                        "named": ref in named})
        else:
            step = steps[ref["step"]]
            out.append({"kind": "step", "id": str(step["step"]), "name": step["name"], "decides": step["decides"],
                        "named": ref in named})
    return out
