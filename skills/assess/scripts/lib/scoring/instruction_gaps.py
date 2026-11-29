"""The failing criteria of the instructions gate, each with its measured value, and their words (#1746).

The gate reads up to four criteria of one row (``layer-0-instructions`` up to level 2: a committed
instruction file, a named check command, no instruction claim that does not hold, and the launch
budget), and one fixed sentence for all of them told a reader to change what was already right.

``instruction_gaps(model, data, level)`` returns one ``InstructionGap``
(``lib/scoring/level_result_types.py``) per criterion that reads **unmet** or not measured, when the next Step's
``instructions`` gate is unmet (not held by a hazard, a decline or an exclusion):

- ``criterion`` (``file``, ``check``, ``claims`` or ``budget``; a short token, since a signal path
  is longer than counts-only keeps), ``actual`` (the measured value) and ``limit`` (the value that
  holds the criterion);
- a criterion not measured beside an unmet one has no ``actual``: the Blocks line says it was not
  measured, since the gate cannot hold on the next run without it, and no task names it;
- claims that do not hold give one entry per location, with its ``file`` and ``line``, at most
  ``CLAIMS_NAMED`` of them, or one entry with no location when none can be printed; ``actual`` is
  the measured count, so the words count the claims not named;
- the launch budget (``nested_instructions.budget.claude_code.lines``: the root file, its imports
  and the unscoped rules) carries a ``file`` only when it is the one file Claude Code loads.

Levels are read from the first: with level 1 (the committed instruction file) unmet or not
measured, no later level's outcome is used, since its criteria follow from it. Not measured with nothing
unmet beside it gives ``[]``. A criterion these words do not cover, unmet or not measured
(a caller's own model), or no unmet criterion at all, gives ``[]``, and the reader then words the whole gate
(``gate_words``). ``level_tally.level_result`` adds the list as ``instruction_gaps``, so the run
context's ``level`` block and the fleet's level results read alike; a unit's entry does not copy it.

``gap_words(level, gate)`` is the gap the top card's Blocks line names, and ``task_words(level,
gate)`` the tasks its Start here line and the blocker action name; both are ``None``/``[]`` for
another gate or a level result without the list. No criterion that holds is worded. A file path that holds a backtick or a line break is left
out, so it cannot close the code span it is printed in. Tests:
``tests/test_instruction_gaps.py``.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Final, Literal

from lib.scoring.level_result_types import InstructionGap
from lib.scoring.levels import CriterionOutcome, MaturityModel, evaluate_row

__all__ = ["CLAIMS_NAMED", "GATE", "gap_words", "instruction_gaps", "task_words"]

GATE = "instructions"
Criterion = Literal["file", "check", "claims", "budget"]
PRESENT: Final = "file"
CHECK: Final = "check"
CLAIMS: Final = "claims"
BUDGET: Final = "budget"
CRITERIA: Mapping[str, Criterion] = {"layer_grades.instruction_file_present": PRESENT, "agent_environment.check.named_total": CHECK,
            "instruction_claims.failed": CLAIMS, "nested_instructions.budget.claude_code.lines": BUDGET}
CLAIMS_NAMED = 5  # how many claim locations a line names before it counts the rest
UNMEASURED = {PRESENT: "the instruction file was not measured", CHECK: "the named check was not measured",
              CLAIMS: "the instruction claims were not measured", BUDGET: "the launch budget was not measured"}


def _limit(outcome: CriterionOutcome) -> int | bool | None:
    """The value that holds the criterion; None for a criterion the words do not cover."""
    criterion, op, value = CRITERIA.get(outcome["signal"]), outcome["op"], outcome["value"]
    if criterion == PRESENT:
        return True if op == "eq" and value is True else None
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    if criterion == CHECK:
        return {"gt": value + 1, "gte": value}.get(op)
    if criterion == CLAIMS:
        # "N claims do not hold" reads only a ceiling: eq above 0 could fail with fewer
        return {"eq": value if value == 0 else None, "lte": value, "lt": value - 1}.get(op)
    if criterion == BUDGET:
        return {"lte": value, "lt": value - 1}.get(op)
    return None


def _safe(path: object) -> bool:
    """``path`` can stand inside a Markdown code span."""
    return isinstance(path, str) and not any(c in path for c in "`\r\n")


def _entries(outcome: CriterionOutcome, limit: int | bool, data: Mapping[str, Any]) -> list[InstructionGap]:
    criterion = CRITERIA[outcome["signal"]]
    gap: InstructionGap = {"criterion": criterion, "actual": outcome["actual"], "limit": limit}
    if criterion == CLAIMS:
        block = data.get("instruction_claims")
        failures = block.get("failures") if isinstance(block, Mapping) else None
        located: list[InstructionGap] = [
            {**gap, "file": f["file"], "line": f["line"]} for f in failures or []
            if isinstance(f, Mapping) and _safe(f.get("file")) and isinstance(f.get("line"), int)]
        return located[:CLAIMS_NAMED] or [gap]
    if criterion == BUDGET:
        budget = (data.get("nested_instructions") or {}).get("budget") or {}
        files = (budget.get("claude_code") or {}).get("files")
        if isinstance(files, list) and len(files) == 1 and _safe(files[0]):  # one file accounts for the total
            gap["file"] = str(files[0])
    return [gap]


def instruction_gaps(model: MaturityModel, data: Mapping[str, Any], level: Mapping[str, Any]) -> list[InstructionGap]:
    """Each criterion of the next Step's unmet instructions gate that does not hold or was not
    measured (see the module docstring)."""
    nxt = level.get("next_step")
    blocker = next((b for b in nxt.get("blockers", []) if b.get("gate") == GATE), None) \
        if isinstance(nxt, Mapping) else None
    if blocker is None or blocker.get("state") != "unmet" or "polarity" in blocker or "disposition" in blocker:
        return []
    gate = next((g for s in model.get("steps", []) for g in s["gates"] if g["id"] == GATE), None)
    row = next((r for r in model["rows"] if gate is not None and r["id"] == gate["row"]), None)
    if gate is None or row is None:
        return []
    out: list[InstructionGap] = []
    for outcome in evaluate_row(row, dict(data))["levels"][:gate["level"]]:
        for u in outcome["unmet"]:
            limit = _limit(u)
            if limit is None:
                return []
            if u["status"] == "unmet":
                out.extend(_entries(u, limit, data))
            else:
                out.append({"criterion": CRITERIA[u["signal"]], "limit": limit})
        if any(g["criterion"] == PRESENT for g in out):
            break
    return out if any("actual" in g for g in out) else []


def _gaps(level: Any, gate: str) -> dict[str, list[InstructionGap]]:
    """``level``'s gaps by criterion, in the model's order; ``{}`` for another gate."""
    entries = level.get("instruction_gaps") if gate == GATE and isinstance(level, Mapping) else None
    out: dict[str, list[InstructionGap]] = {}
    for gap in entries if isinstance(entries, list) else []:
        out.setdefault(gap["criterion"], []).append(gap)
    return out


def _lines(n: int) -> str:
    return f"{n} line" if n == 1 else f"{n} lines"


def _places(gaps: list[InstructionGap]) -> str:
    """``, at `a:1` and `b:2``` for the claims with a known place, then how many of the measured
    count are not named; ``""`` for no place."""
    places = [f"`{g['file']}:{g['line']}`" for g in gaps if "file" in g and "line" in g][:CLAIMS_NAMED]
    if not places:
        return ""
    rest = int(gaps[0]["actual"]) - len(places)
    if rest > 0:
        return f", at {', '.join(places)} and {rest} more"
    head = ", ".join(places[:-1])
    return f", at {head} and {places[-1]}" if head else f", at {places[-1]}"


def _gap_phrase(criterion: str, gaps: list[InstructionGap]) -> str:
    first = gaps[0]
    if "actual" not in first:
        return UNMEASURED[criterion]
    actual, limit = int(first["actual"]), int(first["limit"])
    if criterion == PRESENT:
        return "no instruction file is committed"
    if criterion == CHECK:
        need = "" if limit == 1 else f" of the {limit} needed"
        return f"the instruction files name {actual} check {'command' if actual == 1 else 'commands'}{need}"
    if criterion == CLAIMS:
        noun = "claim does" if actual == 1 else "claims do"
        return f"{actual} instruction {noun} not hold{_places(gaps)}"
    subject = f"`{first['file']}`, loaded at launch, is" if "file" in first else \
        "the instructions loaded at launch are"
    return f"{subject} {_lines(actual)}, {actual - limit} over the {limit} limit"


def _task_phrase(criterion: str, gaps: list[InstructionGap]) -> str:
    first = gaps[0]
    actual, limit = int(first["actual"]), int(first["limit"])
    if criterion == PRESENT:
        return "commit an instruction file, such as AGENTS.md, that names the agent's check"
    if criterion == CHECK:
        what = "the command that checks a change, such as `make check`," if limit == 1 else \
            f"{limit} commands that check a change"
        return f"name {what} in an instruction file ({actual} named)"
    if criterion == CLAIMS:
        noun = "claim that does" if actual == 1 else "claims that do"
        return f"correct {actual} instruction {noun} not hold{_places(gaps)}"
    subject = f"`{first['file']}`, loaded at launch," if "file" in first else "the instructions loaded at launch"
    return f"shorten {subject} by {_lines(actual - limit)} ({actual} of {limit})"


def gap_words(level: Any, gate: str) -> str | None:
    """Each failing criterion with its measured value, then each not measured, as the Blocks line
    names them."""
    phrases = [_gap_phrase(criterion, gaps) for criterion, gaps in
               sorted(_gaps(level, gate).items(), key=lambda kv: "actual" not in kv[1][0])]
    return "; ".join(phrases) if phrases else None


def task_words(level: Any, gate: str) -> list[str]:
    """One sentence per failing criterion, each a task, in the model's order."""
    tasks = [_task_phrase(criterion, gaps) for criterion, gaps in _gaps(level, gate).items() if "actual" in gaps[0]]
    return [f"{t[:1].upper()}{t[1:]}" for t in tasks]
