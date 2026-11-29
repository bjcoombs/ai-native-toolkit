"""Blocker actions: the next Step's unmet gates as ready Top 3 actions, the first holding slot 1 (#1646).

The top card's Blocks line names the gate that holds the next Step back, but the Top 3 used to
reach that gate only by coincidence: ``prescribed_actions`` comes from the attention ranking and
``gap_actions`` (``lib/report/gap_actions.py``) reads four other signals. ``build_blocker_actions(level)``
turns each gate blocker of ``level.next_step.blockers`` whose condition is **unmet** into a
``BlockerAction`` (``lib/run_context_types_blocker.py``), in Step order:

- ``condition``: the gate's first unmet condition (``<row>.<level>``), the id finalize checks;
- ``gate`` and ``step``: the gate id and the Step it holds back;
- ``action``: the check manifest's ``fix`` of each criterion of that condition (manifest keys
  ``<condition>:<signal>``, ``lib.manifest.manifest_whys.condition_fixes``), each once, joined by
  one space, as ``level_tally`` joins a hazard's fix. A condition the manifest does not list (a
  caller's own model) reads the gate's fixed task (``gate_words.GATE_TASK``) as a sentence. The
  report writer never words it;
- ``done_when``: ``the next `/assess` run reads `<condition>` met, so the <noun> gate holds``,
  naming the gate (``GATE_NOUN``) so the card's Done when line names the gate Blocks names;
- ``why``: the condition's ``why`` in the level result, ``""`` when it has none.

Not measured is not failed: a gate whose condition reads ``not_measured`` gives no action, nor
does one held by a met hazard, a declined condition or a condition the owner excluded (a
blocker carrying ``disposition``). At the top Step, or without a level result, the list is ``[]``.

``slot_one_errors(actions, ctx)`` is the rule ``assess_finalize.py`` enforces before it writes:
when ``ctx["blocker_actions"]`` is a non-empty list, the rank-1 entry of the finalize-input
``actions`` carries the first blocker action's ``condition``, unless an action that names a
``prescribed_actions`` path already carries it (a prescribed action that moves the condition).
It returns one message on a breach, ``[]`` otherwise, including for no actions and a degraded
block. With rank 1 on the blocker, ``lib/card_refresh.py`` rewrites Start here and Done when from
that action, so the card's Blocks, Start here and Done when lines name one gate after finalize.
The run context's ``blocker_actions`` comes from ``lib.run.core_scans.blocker_actions``, after
``level``; ``assess_core --opt-in-mutation`` rebuilds it with the recounted level.
Tests: ``tests/test_blocker_actions.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from lib.run_context_types_blocker import BlockerAction
from lib.scoring.gate_words import GATE_NOUN, GATE_TASK

__all__ = ["BLOCKER_KEY", "build_blocker_actions", "slot_one_errors"]

BLOCKER_KEY = "blocker_actions"


def _fix(cid: str, gate: str) -> str:
    from lib.manifest.check_manifest import core_manifest  # lazy: the manifest loads once
    from lib.manifest.manifest_whys import condition_fixes
    fixes = [f for key, f in condition_fixes(core_manifest()).items() if key.startswith(f"{cid}:") and f]
    if fixes:
        return " ".join(dict.fromkeys(fixes))
    task = GATE_TASK.get(gate, f"make the {gate} gate hold")
    return f"{task[:1].upper()}{task[1:]}."


def _gate_name(gate: str) -> str:
    noun = GATE_NOUN.get(gate, gate)
    return noun if noun.endswith("gate") else f"{noun} gate"


def build_blocker_actions(level: Any) -> list[BlockerAction]:
    """One action per unmet gate blocker of ``level``'s next Step, in Step order; ``[]`` when none."""
    if not isinstance(level, Mapping) or not isinstance(nxt := level.get("next_step"), Mapping):
        return []
    blockers, step, conditions = nxt.get("blockers"), nxt.get("step"), level.get("conditions")
    if not isinstance(blockers, list) or not isinstance(step, int):
        return []
    whys = {c.get("id"): c.get("why") for c in conditions if isinstance(c, Mapping)} \
        if isinstance(conditions, list) else {}
    out: list[BlockerAction] = []
    for b in blockers:
        if not isinstance(b, Mapping) or b.get("kind") != "gate" or b.get("state") != "unmet" \
                or b.get("polarity") == "hazard" or "disposition" in b:
            continue
        cid, gate = str(b.get("condition", "")), str(b.get("gate", ""))
        if not cid or not gate:
            continue
        why = whys.get(cid)
        out.append({"condition": cid, "gate": gate, "step": step,
                    "action": _fix(cid, gate),
                    "done_when": f"the next `/assess` run reads `{cid}` met, so the {_gate_name(gate)} holds",
                    "why": why if isinstance(why, str) else ""})
    return out


def _paths(entry: Mapping[str, Any]) -> set[str]:
    files = entry.get("files")
    paths = {f for f in files if isinstance(f, str)} if isinstance(files, list) else set()
    return paths | ({entry["path"]} if isinstance(entry.get("path"), str) else set())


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
        return []
    prescribed = ctx.get("prescribed_actions")
    held = {p["path"] for p in prescribed if isinstance(p, Mapping) and isinstance(p.get("path"), str)} \
        if isinstance(prescribed, list) else set()
    if any(a.get("condition") == cid and _paths(a) & held for a in entries):
        return []
    return [f"action rank 1 must be the blocker action for condition {cid!r} (blocker_actions[0], the "
            f"gate that holds Step {blockers[0].get('step')} back): copy its action and condition into "
            f"rank 1, or name {cid!r} on the prescribed action that moves it; rank 1 names condition "
            f"{ranked[0].get('condition')!r}"]
