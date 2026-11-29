"""Blocker actions: the next Step's unmet gates as ready Top 3 actions, the first holding slot 1 (#1646).

The top card's Blocks line names the gate that holds the next Step back, but the Top 3 used to
reach that gate only by coincidence: ``prescribed_actions`` comes from the attention ranking and
``gap_actions`` (``lib/report/gap_actions.py``) reads four other signals. ``build_blocker_actions(level)``
turns each gate blocker of ``level.next_step.blockers`` whose condition is **unmet** into a
``BlockerAction`` (``lib/run_context_types_blocker.py``), in Step order:

- ``condition``: the gate's first unmet condition (``<row>.<level>``), the id finalize checks;
- ``gate`` and ``step``: the gate id and the Step it holds back;
- ``action``: the check manifest's ``fix`` of each criterion the run's model lists for that
  condition (manifest keys ``<row>.<level>:<signal>``, ``lib.manifest.manifest_whys.condition_fixes``),
  each once, joined by one space, as ``level_tally`` joins a hazard's fix. A condition whose
  criteria the manifest does not list (a caller's own model) reads the gate's fixed task
  (``gate_words.GATE_TASK``) as a sentence instead. The report writer never words it;
- ``done_when``: ``<state>; the next `/assess` run reads `<condition>` met, so the <noun> gate
  holds``. ``<state>`` is the gate's end state in the repository's own terms
  (``gate_words.GATE_CHANGE``), so a maintainer without the plugin can check it and the re-run is
  never the only criterion; a caller's own gate has none. The gate is named (``GATE_NOUN``) so
  the card's Done when line names the gate Blocks names;
- ``why``: the condition's ``why`` in the level result, ``""`` when it has none.

Not measured is not failed: a gate whose condition reads ``not_measured`` gives no action, nor
does one held by a met hazard, a declined condition or a condition the owner excluded (a
blocker carrying ``disposition``). At the top Step, or without a level result, the list is ``[]``.

Slot 1 follows the gate the card leads with: when the first measured gate blocker
(``step_reading.first_measured``, the gate the badge's ``next:`` names) is held by a hazard or a
decline, the list is ``[]``. That gate has its own Start here, which ``lib/top_card.py`` words
(clear the hazard, or lift the decline), so no later gate takes slot 1 ahead of it.

``slot_one_errors(actions, ctx)`` is the rule ``assess_finalize.py`` enforces before it writes:
when ``ctx["blocker_actions"]`` is a non-empty list, the rank-1 entry of the finalize-input
``actions`` carries the first blocker action's ``condition``. That entry is the blocker action,
or a prescribed action that already moves the condition and so takes rank 1 in its place; either
way the card's Start here, rewritten from rank 1, names the gate. That entry must also hold
every key finalize keeps an action by (``ACTION_KEYS``), or finalize would drop it and the card
would read rank 2. It returns one message on a breach, ``[]`` otherwise, including for no
actions and a degraded block. With rank 1 on the blocker, ``lib/card_refresh.py`` rewrites Start here and Done when from
that action, so the card's Blocks, Start here and Done when lines name one gate after finalize.
The run context's ``blocker_actions`` comes from ``lib.run.core_scans.blocker_actions``, after
``level`` and under the run's model (a narrowed ``--profile`` or ``--levels`` plan keeps it,
``scan_plan.FRAME_SCANS``); ``assess_core --opt-in-mutation`` rebuilds it with the recounted level.
Tests: ``tests/test_blocker_actions.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lib.run_context_types_blocker import BlockerAction
from lib.scoring.gate_words import GATE_CHANGE, GATE_NOUN, GATE_TASK
from lib.scoring.levels import MaturityModel
from lib.scoring.step_reading import first_measured

__all__ = ["ACTION_KEYS", "BLOCKER_KEY", "build_blocker_actions", "slot_one_errors"]

BLOCKER_KEY = "blocker_actions"
# The keys finalize needs to keep an action (``assess_finalize.ACTION_REQUIRED_KEYS``; a test pins the copy).
ACTION_KEYS = frozenset({"rank", "action", "done_when", "scope_fence"})


def _fix(cid: str, gate: str, model: MaturityModel) -> str:
    from lib.manifest.check_manifest import condition_key, core_manifest  # lazy: the manifest loads once
    from lib.manifest.manifest_whys import condition_fixes
    known = condition_fixes(core_manifest())
    row_id, _, n = cid.rpartition(".")
    levels = [lv for r in model["rows"] if r["id"] == row_id for lv in r["levels"] if str(lv["level"]) == n]
    fixes = [f for lv in levels for c in lv["criteria"]
             if (f := known.get(condition_key(row_id, lv["level"], c["signal"]), ""))]
    if fixes:
        return " ".join(dict.fromkeys(fixes))
    task = GATE_TASK.get(gate, f"make the {gate} gate hold")
    return f"{task[:1].upper()}{task[1:]}."


def _gate_name(gate: str) -> str:
    noun = GATE_NOUN.get(gate, gate)
    return noun if noun.endswith("gate") else f"{noun} gate"


def _unmet(b: Any) -> bool:
    return isinstance(b, Mapping) and b.get("kind") == "gate" and b.get("state") == "unmet" \
        and b.get("polarity") != "hazard" and "disposition" not in b \
        and bool(b.get("condition")) and bool(b.get("gate"))


def _done_when(cid: str, gate: str) -> str:
    state = f"{GATE_CHANGE[gate]}; " if gate in GATE_CHANGE else ""
    return f"{state}the next `/assess` run reads `{cid}` met, so the {_gate_name(gate)} holds"


def build_blocker_actions(level: Any, model: MaturityModel | None = None) -> list[BlockerAction]:
    """One action per unmet gate blocker of ``level``'s next Step under ``model`` (the default
    when None), in Step order; ``[]`` when none, or when the first measured gate is not unmet."""
    from lib.scoring.level_tally import default_model  # lazy: level_tally loads the manifest
    if not isinstance(level, Mapping) or not isinstance(nxt := level.get("next_step"), Mapping):
        return []
    blockers, step, conditions = nxt.get("blockers"), nxt.get("step"), level.get("conditions")
    if not isinstance(blockers, list) or not isinstance(step, int):
        return []
    gates = [b for b in blockers if isinstance(b, Mapping) and b.get("kind") == "gate"]
    if not _unmet(first_measured(gates)):  # a hazard or decline the card leads with keeps slot 1 free
        return []
    model = model or default_model()
    whys = {c.get("id"): c.get("why") for c in conditions if isinstance(c, Mapping)} \
        if isinstance(conditions, list) else {}
    out: list[BlockerAction] = []
    for b in filter(_unmet, gates):
        cid, gate = str(b["condition"]), str(b["gate"])
        why = whys.get(cid)
        out.append({"condition": cid, "gate": gate, "step": step,
                    "action": _fix(cid, gate, model),
                    "done_when": _done_when(cid, gate),
                    "why": why if isinstance(why, str) else ""})
    return out


def slot_one_errors(actions: Any, ctx: Mapping[str, Any]) -> list[str]:
    """One message when rank 1 of ``actions`` skips the first blocker action; ``[]`` otherwise."""
    blockers = ctx.get(BLOCKER_KEY)
    if not isinstance(blockers, list) or not blockers or not isinstance(blockers[0], Mapping):
        return []
    entries = [a for a in actions if isinstance(a, Mapping)] \
        if isinstance(actions, Sequence) and not isinstance(actions, str) else []
    ranked = sorted((a for a in entries if isinstance(a.get("rank"), int)), key=lambda a: a["rank"])
    if not ranked:
        return []
    cid = blockers[0].get("condition")
    if ranked[0].get("condition") == cid:
        missing = sorted(ACTION_KEYS - set(ranked[0]))
        # finalize drops an entry without these, and the card would then read rank 2
        return [f"action rank 1 holds the blocker condition {cid!r} but lacks {', '.join(missing)}"] \
            if missing else []
    return [f"action rank 1 must be the blocker action for condition {cid!r} (blocker_actions[0], the "
            f"gate that holds Step {blockers[0].get('step')} back): copy its action and condition into "
            f"rank 1, or put the prescribed action that moves {cid!r} at rank 1 with that condition; "
            f"rank 1 names condition {ranked[0].get('condition')!r}"]
