"""The Step ladder (``step-ladder.svg``, issue #1102): where the run stands on the autonomy Steps.

``render_ladder(level, steps)`` draws one rung per Step of the maturity model
(``levels/default.toml`` ``[[steps]]``), bottom to top, each with its number, its model
name and one plain sentence of what an agent can do there: the first sentence of the Step's
``decides`` line in the model (``meaning``, #1779), the same words the report's Step table
reads, so the two cannot drift; a Step without ``decides`` reads its model name only. Between
two rungs sits the gate that lifts you to the upper one: the gates the upper Step adds
over the one below, worded by ``headline.GATE_CHANGE`` ("CI turns red on a broken check"), each marked
"in place", "not yet", "not measured", "not applicable" or "excluded by owner" from the level result's
conditions (``gate_state``; a gate holds when its row's conditions 1..level are met, and
missing evidence never reads "not yet"). The run's Step (``level["step"]``) carries the "You are
here" marker; the gate below ``level["next_step"]`` is drawn in the warn colour as the
next one. When one change would take the run past its next Step (``headline.one_change_ceiling``
over the level result's ``ceiling_step``, #1333), the Step it reaches carries the "One change
away" marker and ``data-one-change``, and each gate the result lists in ``held_above`` reads
"already in place" rather than "in place". Each gate a band names takes its own line
(``band_height``), so a Step that adds several gates (the cumulative Steps, #1641) stays inside
the drawing. A Step's gates include the gates of the Steps below it, so under the new gates the
band says how many it carries and from which Steps (``carried_line``: "plus 1 gate carried from
Step 2, 1 in place"), and the band's ``data-carried`` holds that count: drawn plus carried is
the top card's "of N Step 3 gates" count (#1779). Nothing is hard-coded about the number of
Steps or their gates.

``ladder_in_place`` and ``ladder_caption`` are the report section's opening line and
caption; the caption reads ``next_step.blockers`` the way the headline's Next line does, so
the two name the same unlock. ``lib/assess_diagrams.py`` builds the diagram entry and puts it first in the
report. Rungs carry ``data-step`` and ``data-state`` (``reached``, ``here``, ``ahead``),
gate bands ``data-gate-to`` and, on the next one, ``data-next``, so tests read the
picture back. ``gate_conditions`` and ``blocking_gate_conditions`` give the evidence waffle the
gate squares to border and those of them that still block the next Step (#1766).
Deterministic: model order, no date, no set iteration.
Tests: ``tests/test_assess_diagrams_ladder.py``.
"""
from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import lib.fleet.fleet_svg as svg
from lib.svg_scope import SCOPES
from lib.scoring.headline import GATE_CHANGE, gate_change, one_change_ceiling
from lib.scoring.level_result_types import Blocker, LevelResult
from lib.scoring.level_tally import scan_not_applicable
from lib.scoring.levels import StepDef, StepGate
from lib.vocabulary import IN_PLACE

LADDER_FILE = "step-ladder.svg"
LADDER_TITLE = "Where you are on the Steps"
# The mark on a gate held above the run's Step, and the label on the Step one change reaches (#1333).
ALREADY = "already in place"
ONE_CHANGE = "One change away"


PAD = 16.0
WIDTH = 680.0
RUNG_H = 52.0
GATE_H = 40.0
RUNG_X = PAD + 24.0
RUNG_W = 500.0


def meaning(step: StepDef) -> str:
    """What an agent can do at a Step: the first sentence of its ``decides`` line, or ``""``
    for a Step without one (#1779)."""
    decides = step.get("decides", "").strip()
    return re.split(r"(?<=[.!?])\s+", decides, maxsplit=1)[0] if decides else ""


def carried_gates(steps: Sequence[StepDef], step: int) -> list[StepGate]:
    """The gates Step ``step`` carries from the Steps below it: its gates ``new_gates`` leaves out."""
    new = {g["id"] for g in new_gates(steps, step)}
    by_step = {s["step"]: s for s in steps}
    return [g for g in by_step[step].get("gates", []) if g["id"] not in new]


def _origin(steps: Sequence[StepDef], gate: StepGate) -> int:
    """The lowest Step whose gates name ``gate``."""
    return min(s["step"] for s in steps if any(g["id"] == gate["id"] for g in s.get("gates", [])))


def carried_line(steps: Sequence[StepDef], step: int, level: LevelResult) -> str:
    """The band line under the new gates (#1779): how many gates Step ``step`` carries, from
    which Steps and how many of them are in place; ``""`` when it carries none."""
    carried = carried_gates(steps, step)
    if not carried:
        return ""
    origins = sorted({_origin(steps, g) for g in carried})
    where = (f"Step {origins[0]}" if len(origins) == 1
             else f"Steps {', '.join(str(n) for n in origins[:-1])} and {origins[-1]}")
    held = sum(1 for g in carried if gate_state(level, g) == "in place")
    noun = "gate" if len(carried) == 1 else "gates"
    return f"plus {len(carried)} {noun} carried from {where}, {held} in place"


def new_gates(steps: Sequence[StepDef], step: int) -> list[StepGate]:
    """The gates Step ``step`` adds over the Step below it, in model order."""
    by_step = {s["step"]: s for s in steps}
    below = {g["id"] for g in by_step[step - 1].get("gates", [])} if step - 1 in by_step else set()
    return [g for g in by_step[step].get("gates", []) if g["id"] not in below]


def gate_state(level: LevelResult, gate: StepGate) -> str:
    """What the run read for a gate: ``in place`` when its row's conditions 1..level are all
    met, else read from the first one not met, as the level engine picks the gate's blocker
    (``level_tally._gate_blocker``): ``not measured``, ``excluded by owner`` (not
    applicable), ``not applicable`` (a scan's ``NOT_APPLICABLE_REASONS`` code, #1407), or
    ``not yet`` (unmet, declined, or absent from the result). Missing
    evidence never reads as "not yet". A gate whose conditions are all met still reads ``not yet``
    when a met hazard names it in ``blocks``, as the engine blocks it (#828, #1779), so the
    ladder's in-place counts equal the top card's Holding count."""
    by_id: dict[str, Mapping[str, Any]] = {c["id"]: c for c in level["conditions"]}
    reads = [by_id.get(f"{gate['row']}.{n}", {"state": "unmet"}) for n in range(1, gate["level"] + 1)]
    first = next((read for read in reads if read["state"] != "met"), None)
    if first is None:
        undermined = any(c.get("blocks") == gate["id"] and c["state"] == "met" and c.get("polarity") == "hazard"
                         for c in by_id.values())
        return "not yet" if undermined else "in place"
    if scan_not_applicable(first, by_id) is not None:
        return "not applicable"  # a scan's reason, not the owner's (#1407)
    return {"not_measured": "not measured", "not_applicable": "excluded by owner"}.get(first["state"], "not yet")


def _held_state(level: LevelResult, gate: StepGate) -> str:
    """``gate_state``, but ``already in place`` for a gate the level result lists in
    ``held_above`` (#1333): held above the run's Step before the Step below it is reached."""
    state = gate_state(level, gate)
    return ALREADY if state == "in place" and gate["id"] in level.get("held_above", []) else state


def _gate_words(gate: StepGate) -> str:
    return GATE_CHANGE.get(gate["id"], f"the {gate['id']} gate holds")


def _rung(x: float, y: float, step: StepDef, state: str, one_change: bool = False) -> list[str]:
    paint = {"here": 'class="f-accent s-accent"', "reached": 'class="f-bg s-accent"',
             "ahead": 'class="f-bg s-warn"' if one_change else 'class="f-bg s-rule"'}[state]
    head_cls, body_cls = {"here": ("bg", "bg"), "reached": ("fg", "fg"), "ahead": ("muted", "muted")}[state]
    mark = ' data-one-change="true"' if one_change else ""
    parts = [f'<rect x="{x:.1f}" y="{y:.1f}" width="{RUNG_W:.1f}" height="{RUNG_H:.1f}" rx="6" '
             f'{paint} stroke-width="2" data-step="{step["step"]}" data-state="{state}"{mark}/>',
             svg.text(x + 14, y + 21, f"Step {step['step']} · {step['name']}", size=14,
                      weight="600", cls=head_cls)]
    sentence = meaning(step)
    if sentence:
        parts.append(svg.text(x + 14, y + 40, sentence, size=12, cls=body_cls))
    return parts


LINE_H = 16.0


def band_height(gates: Sequence[StepGate], carried: str = "") -> float:
    """A gate band's height: ``GATE_H`` for one gate, one more line for each further gate (#1641)
    and one for the ``carried`` line (#1779)."""
    return GATE_H + LINE_H * (max(len(gates) - 1, 0) + (1 if carried else 0))


def _gate_band(x: float, y: float, gates: Sequence[StepGate], to: int, level: LevelResult,
               is_next: bool, carried: str = "", n_carried: int = 0) -> list[str]:
    """The arrow between two rungs and the gates it needs, one line per gate, so a Step that
    adds several gates (the cumulative Steps, #1641) never runs past the drawing's width."""
    cls = "warn" if is_next else "muted"
    mid = x + 30
    height = band_height(gates, carried)
    extra = (' data-next="true"' if is_next else "") + (f' data-carried="{n_carried}"' if n_carried else "")
    parts = [f'<path d="M{mid:.1f} {y + height - 4:.1f} L{mid:.1f} {y + 8:.1f} M{mid - 6:.1f} {y + 14:.1f} '
             f'L{mid:.1f} {y + 8:.1f} L{mid + 6:.1f} {y + 14:.1f}" fill="none" class="s-{cls}" '
             f'stroke-width="{2.5 if is_next else 1.5}" data-gate-to="{to}"{extra}/>']
    words = [f"{_gate_words(g)} ({_held_state(level, g)})" for g in gates] or ["no new gate"]
    lead = f"{'Next gate' if is_next else 'Gate'}{'s' if len(words) > 1 else ''}: "
    words += [carried] if carried else []
    top = y + GATE_H / 2 + 4
    for i, line in enumerate(words):
        parts.append(svg.text(mid + 18, top + LINE_H * i, (lead if i == 0 else "") + line + (";" if i < len(words) - 1 else ""),
                              size=12, weight="600" if is_next else None, cls="warn" if is_next else "muted"))
    return parts


def render_ladder(level: LevelResult, steps: Sequence[StepDef]) -> str:
    """The Step ladder SVG for one level result under the model's ``steps``."""
    ordered = sorted(steps, key=lambda s: s["step"])
    here = level["step"]
    nxt = level["next_step"]["step"] if level["next_step"] is not None else None
    ceiling = one_change_ceiling(level, ordered)
    body = [svg.text(PAD, 28, LADDER_TITLE, size=15, weight="600", cls="fg"),
            svg.text(PAD, 48, "Each rung is a Step of agent autonomy; the gate between two rungs "
                     "lifts you to the next", size=12, cls="muted")]
    y = 68.0
    for index, step in enumerate(reversed(ordered)):
        n = step["step"]
        state = "here" if n == here else ("reached" if here is not None and n < here else "ahead")
        body += _rung(RUNG_X, y, step, state, n == ceiling)
        if n == ceiling:
            body.append(svg.text(RUNG_X + RUNG_W + 10, y + RUNG_H / 2 + 5, ONE_CHANGE, size=13,
                                 weight="600", cls="warn"))
        if state == "here":
            arrow_x = RUNG_X + RUNG_W + 10
            body.append(f'<path d="M{arrow_x:.1f} {y + RUNG_H / 2:.1f} l10 -7 l0 14 z" class="f-accent"/>')
            body.append(svg.text(arrow_x + 16, y + RUNG_H / 2 + 5, "You are here", size=13,
                                 weight="600", cls="accent"))
        y += RUNG_H
        if index < len(ordered) - 1:
            gates = new_gates(ordered, n)
            carried = carried_line(ordered, n, level)
            body += _gate_band(RUNG_X, y, gates, n, level, n == nxt, carried, len(carried_gates(ordered, n)))
            y += band_height(gates, carried)
    desc = f"{ladder_in_place(level, ordered)} {ladder_caption(level, ordered)}"
    return svg.document(WIDTH, y + PAD, LADDER_TITLE, desc, body, scope=SCOPES["step-ladder"])


def _name(steps: Sequence[StepDef], step: int) -> str:
    return next((s["name"] for s in steps if s["step"] == step), "")


def ladder_in_place(level: LevelResult, steps: Sequence[StepDef]) -> str:
    """The section's opening line: the Step reached, its name and what an agent can do there
    (``meaning``), or the name alone for a Step without ``decides``."""
    here = level["step"]
    top = max((s["step"] for s in steps), default=0)
    step = next((s for s in steps if s["step"] == here), None)
    sentence = meaning(step) if step is not None else ""
    return f"{IN_PLACE} Step {here} of {top}, {_name(steps, here or 0)}." + (f" {sentence}" if sentence else "")


def ladder_caption(level: LevelResult, steps: Sequence[StepDef]) -> str:
    """The caption: what opens the next Step, read from ``next_step.blockers`` as the
    headline's Next line reads them, or that the top Step is held.

    Each blocking gate is worded by ``headline.gate_change`` (``GATE_CHANGE``, plus why a
    not-measured or owner-excluded gate is open). A Step reads its gates only (#1083), so
    the caption names gates and never a count, and it names the same unlock as the
    headline."""
    nxt = level["next_step"]
    if nxt is None:
        return "This is the top Step; it holds while its gates hold."
    gates = [b for b in nxt["blockers"] if b["kind"] == "gate"]
    changes = [gate_change(b) for b in gates]
    unlock = " and ".join(changes) if changes else "its gates hold"
    return f"Step {nxt['step']}, {_name(steps, nxt['step'])}, opens when {unlock}."


def gate_conditions(steps: Sequence[StepDef]) -> list[str]:
    """The condition id at each Step gate's level, once each, in model order (the waffle outlines them)."""
    ids = [f"{g['row']}.{g['level']}" for s in sorted(steps, key=lambda s: s["step"])
           for g in s.get("gates", [])]
    return list(dict.fromkeys(ids))


def blocking_gate_conditions(level: LevelResult, steps: Sequence[StepDef]) -> dict[str, Blocker]:
    """The square of each gate that still blocks the level result's next Step, mapped to the
    engine's blocker for it, once each, in blocker order (#1766): the gates
    ``next_step.blockers`` names, so a gate a met hazard holds is listed though its squares are
    met, and the blocker's ``condition`` names the cause. ``{}`` with no next Step."""
    upcoming = level.get("next_step")
    if not upcoming:
        return {}
    squares = {g["id"]: f"{g['row']}.{g['level']}" for s in steps for g in s.get("gates", [])}
    out: dict[str, Blocker] = {}
    for blocker in upcoming["blockers"]:
        square = squares.get(blocker.get("gate", ""))
        if square is not None and square not in out:
            out[square] = blocker
    return out


__all__ = ["ALREADY", "LADDER_FILE", "ONE_CHANGE", "LADDER_TITLE", "band_height", "blocking_gate_conditions",
           "carried_gates", "carried_line", "gate_conditions", "gate_state",
           "ladder_caption", "ladder_in_place", "meaning", "new_gates", "render_ladder"]

