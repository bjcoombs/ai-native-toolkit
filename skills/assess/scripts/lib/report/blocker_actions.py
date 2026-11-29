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
  criteria the manifest does not list (a caller's own model) reads ``Make the <gate> gate hold.``
  instead. While the level result lists ``instruction_gaps``, the instructions gate's action is
  one sentence per failing criterion with its measured value, and no other
  (``lib/scoring/instruction_gaps.py``, #1746). The report writer never words it;
- ``done_when``: ``<state>; the next `/assess` run reads `<condition>` met, so the <noun> gate
  holds``. ``<state>`` is the gate's end state in the repository's own terms
  (``gate_words.GATE_CHANGE``), so a maintainer without the plugin can check it and the re-run is
  never the only criterion; a caller's own gate, or a shipped gate id whose row, level or criteria
  the run's model changes, has none. The gate is named (``GATE_NOUN``) so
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
``actions`` carries the first blocker action's ``condition`` and is either the blocker action (its
``action`` text, spacing aside) or a prescribed action (a file it names is a
``prescribed_actions`` path) that already moves the condition and so takes rank 1 in its place.
The condition on any other action does not hold the slot: the card's Start here, rewritten from
rank 1, would name other work than the gate Blocks names. The prescribed exception rests on the
writer's judgement: finalize checks that the path is prescribed, not that work on it moves the
condition. That entry must also hold
every key finalize keeps an action by (``ACTION_KEYS``), or finalize would drop it and the card
would read rank 2. It returns one message on a breach, ``[]`` otherwise, including for no
actions and a degraded block. ``blocker_status`` reopens a blocker action, at any rank, and the rank-1 action holding the first
blocker condition, that ``assess_finalize`` would carry forward as ``done`` from the previous
``actions.json``: the gate still reads unmet, and a done rank 1 would leave the card reading rank 2. ``stamp_blockers`` marks each blocker action with its gate
(``blocker_gate``), the identity ``lib/report/action_identity.py`` carries its lifecycle by.

With rank 1 on the blocker action, ``lib/card_refresh.py`` rewrites Start here and Done when from
it, so the card's Blocks and Start here lines name one gate after finalize. Finalize pins the
``action`` and not the ``done_when``: Done when names the gate only when the writer copies it too.
The run context's ``blocker_actions`` comes from ``lib.run.core_scans.blocker_actions``, after
``level`` and under the run's model (a narrowed ``--profile`` or ``--levels`` plan keeps it,
``scan_plan.FRAME_SCANS``); ``assess_core --opt-in-mutation`` rebuilds it with the recounted level.
Tests: ``tests/test_blocker_actions.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lib.run_context_types_blocker import BlockerAction
from lib.scoring.gate_words import GATE_CHANGE, GATE_NOUN
from lib.scoring.instruction_gaps import task_words
from lib.scoring.levels import MaturityModel
from lib.scoring.step_reading import first_measured

__all__ = ["ACTION_KEYS", "BLOCKER_KEY", "blocker_status", "build_blocker_actions", "slot_one_condition",
           "slot_one_errors", "stamp_blockers"]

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
    return f"Make the {gate} gate hold."


def _gate_name(gate: str) -> str:
    noun = GATE_NOUN.get(gate, gate)
    return noun if noun.endswith("gate") else f"{noun} gate"


def _unmet(b: Any) -> bool:
    return isinstance(b, Mapping) and b.get("kind") == "gate" and b.get("state") == "unmet" \
        and b.get("polarity") != "hazard" and "disposition" not in b \
        and bool(b.get("condition")) and bool(b.get("gate"))


def _gate_criteria(model: MaturityModel, gate: str) -> object:
    """What ``gate`` reads under ``model``: its row, level and the criteria up to that level."""
    found = next((g for s in model.get("steps", []) for g in s["gates"] if g["id"] == gate), None)
    if found is None:
        return None
    return (found["row"], found["level"], [lv["criteria"] for r in model["rows"] if r["id"] == found["row"]
                                           for lv in r["levels"] if lv["level"] <= found["level"]])


def _done_when(cid: str, gate: str, model: MaturityModel) -> str:
    from lib.scoring.level_tally import default_model
    # the shipped words describe the shipped criteria: a model that changes them does not read them
    shipped = gate in GATE_CHANGE and _gate_criteria(model, gate) == _gate_criteria(default_model(), gate)
    state = f"{GATE_CHANGE[gate]}; " if shipped else ""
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
        tasks = " ".join(f"{t}." for t in task_words(level, gate))  # only the failing criteria (#1746)
        out.append({"condition": cid, "gate": gate, "step": step,
                    "action": tasks or _fix(cid, gate, model),
                    "done_when": _done_when(cid, gate, model),
                    "why": why if isinstance(why, str) else ""})
    return out


def slot_one_condition(ctx: Mapping[str, Any]) -> str | None:
    """The condition rank 1 must carry: the first blocker action's; None with none or a degraded block."""
    blockers = ctx.get(BLOCKER_KEY)
    if not isinstance(blockers, list) or not blockers or not isinstance(blockers[0], Mapping):
        return None
    cid = blockers[0].get("condition")
    return cid if isinstance(cid, str) else None


def blocker_status(entry: Mapping[str, Any], status: str, held: str | None) -> str:
    """``reopened`` for an action carried ``done`` while this run still reads its gate unmet: a
    blocker action at any rank (``blocker_gate``, stamped only from this run's unmet gates), or the
    rank-1 action holding ``held``, the first blocker condition; else ``status``."""
    still_open = "blocker_gate" in entry or (
        held is not None and entry.get("rank") == 1 and entry.get("condition") == held)
    return "reopened" if still_open and status == "done" else status


def _words(text: Any) -> str:
    return " ".join(text.split()) if isinstance(text, str) else ""


def stamp_blockers(actions: Sequence[Any], ctx: Mapping[str, Any]) -> list[Any]:
    """``actions`` with ``blocker_gate`` on each entry that is a blocker action (its condition and
    its ``action`` text, spacing aside), and on no other: carry-forward then reads it by gate and
    condition, not by text that holds measured values (#1746). Two gates can block on one condition
    with one text, so each gate is given once: first to the entry holding its ``done_when``, then
    to the rest in rank order."""
    block = ctx.get(BLOCKER_KEY)
    blockers = [b for b in block if isinstance(b, Mapping)] if isinstance(block, list) else []
    out: list[Any] = [{k: v for k, v in a.items() if k != "blocker_gate"} if isinstance(a, Mapping) else a
                      for a in actions]
    entries = sorted((a for a in out if isinstance(a, dict)), key=lambda a: str(a.get("rank")))
    for exact in (True, False):
        for a in entries:
            if "blocker_gate" in a:
                continue
            found = next((b for b in blockers if b.get("condition") == a.get("condition")
                          and _words(b.get("action")) == _words(a.get("action"))
                          and (not exact or _words(b.get("done_when")) == _words(a.get("done_when")))), None)
            if found is not None:
                a["blocker_gate"] = found.get("gate")
                blockers.remove(found)
    return out


def _stands_in(entry: Mapping[str, Any], ctx: Mapping[str, Any]) -> bool:
    """``entry`` is the first blocker action (its ``action`` text, spacing aside) or a prescribed
    action: one of its files is a ``prescribed_actions`` path."""
    if _words(entry.get("action")) == _words(ctx[BLOCKER_KEY][0].get("action")):
        return True
    prescribed, files = ctx.get("prescribed_actions"), entry.get("files")
    paths = {f for f in files if isinstance(f, str)} if isinstance(files, list) else set()
    paths |= {entry["path"]} if isinstance(entry.get("path"), str) else set()
    return isinstance(prescribed, list) and any(isinstance(p, Mapping) and p.get("path") in paths for p in prescribed)


def slot_one_errors(actions: Any, ctx: Mapping[str, Any]) -> list[str]:
    """One message when rank 1 of ``actions`` skips the first blocker action; ``[]`` otherwise."""
    cid = slot_one_condition(ctx)
    if cid is None:
        return []
    entries = [a for a in actions if isinstance(a, Mapping)] \
        if isinstance(actions, Sequence) and not isinstance(actions, str) else []
    ranked = sorted((a for a in entries if isinstance(a.get("rank"), int)), key=lambda a: a["rank"])
    if not ranked:
        return []
    if ranked[0].get("condition") == cid and _stands_in(ranked[0], ctx):
        missing = sorted(ACTION_KEYS - set(ranked[0]))
        # finalize drops an entry without these, and the card would then read rank 2
        return [f"action rank 1 holds the blocker condition {cid!r} but lacks {', '.join(missing)}"] \
            if missing else []
    return [f"action rank 1 must be the blocker action for condition {cid!r} (blocker_actions[0], the "
            f"gate that holds Step {ctx[BLOCKER_KEY][0].get('step')} back): copy its action verbatim and its "
            f"condition into rank 1, or put the prescribed action that moves {cid!r} at rank 1 with that condition; "
            f"rank 1 names condition {ranked[0].get('condition')!r}"]
