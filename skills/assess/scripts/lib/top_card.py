"""The top card that opens the /assess report: where the repository stands and what to do next, each fact once (#1252).

The card replaces the three summaries that used to open the report (the executive summary,
the Since Last Run list and the headline's Step and Next lines). Each fact on it comes from
one fact function in ``lib/card_facts.py``; this module only words them.
``card_facts(level, model, since, rollup=None, head_sha=None, action=None, kind="step", disclosures=None)`` returns the lines
as ``card_facts.CardFact`` entries, each with its ``fact_id`` (``lead``, ``in_place``, ``holding``,
``blocks``, ``since``, ``start_here``, ``done_when``: ``FACT_IDS``), and ``card_lines`` the same
lines as plain text, in order. Strengths come first: the In place block follows the lead and
precedes every gate line.

1. the lead line, bold in the markdown:

   - at the top Step: ``Holding Step 4 of 4 · 2 advisories, none blocks the Step.``, where
     the count is ``card_facts.advisories`` (unmet conditions no Step gate waits on). One
     reads ``1 advisory, and it blocks no Step.``; none reads ``Holding Step 4 of 4.``;
   - below it: ``Step 3 of 4: unattended agent changes.``, the Step's name in the model, its first
     letter lowered unless the name opens with an acronym (``CI-gated merges`` stays);
   - beside the Step on any form that names a held Step, each hazard the owner excluded, since
     an exclusion can release the gate the hazard holds (``headline.excluded_hazards_note``, #1767): ``Step 3 of 4 (hazard
     ci-skip-label.1 excluded by owner: false positive): unattended agent changes.``;
   - below it, when every gate of the next Step that does not hold was not measured
     (``lib/scoring/step_reading.py``, #1640): ``Step 2, Step 3 not measured · Step 2 of 4:
     supervised agent changes.``, never the next Step;
   - below the first Step of a model whose Step 1 has a gate (#889): ``Not yet at Step 1 of 3.``;
   - a model without Steps has no Step line: its kind is ``readiness`` (#1697), so the
     readiness verdict before the card leads;
   - under the ``rollup`` and ``level`` kinds (``lib/headline_kinds.py``, #1697) the lead is
     the kind's headline instead: ``Roll-up of 15 conditions: held 9, not held 3, not measured
     2, excluded by the owner 1.`` (every condition of the level result, each in one state,
     ``card_facts.holds``; "not held" is a measured condition that does not hold, and the line
     adds ``not applicable N``, ``declined N`` and ``waiting on another condition N`` (a
     ``requires:`` not met) only when some condition is in that state, #1698) or ``Level 1 of 2: every practice holds level 1.``
     (the highest level every row holds from level 1 up, out of the fewest levels a row
     defines; ``Below level 1 of 2 across 3 practices: level 1 not held for 1, not measured for
     1.`` when one holds none, each such practice under why: not held, not measured or excluded
     by the owner, never an unknown read as a gap), and the card has no Holding or Blocks
     line, which are Step facts;

1a. the In place line (#1334), when a practice is fully in place: ``In place: 5 practices at their
   top level: Runtime legibility; Code design (module structure); Linters run in CI, suppression
   cap; and 2 more.``, from
   ``card_facts.fully_in_place`` (the level result's ``in_place`` rows at their top level). It names
   the first ``IN_PLACE_NAMES`` and counts the rest, so the card keeps its word budget; the
   deterministic report's In place section (``in_place_section``) lists every one with its why. A
   gate held is the Holding line's fact, so a row in place only for a gate is not named. No
   practice at its top level: no line;
2. ``Holding: 3 of 3 gates held at `600cca4` · 9 of 15 measured catalogue conditions met, 3 verified.``
   At the top Step the gates are the top Step's; below it, the next Step's
   (``2 of 3 Step 4 gates held``). The commit is left out when the run recorded none;
3. below the top Step only, the blocking gates, which lead every gate line:
   ``Blocks Step 4: no coverage gate is enforced.`` (``GATE_GAP``, the instructions gate's failing
   criteria from ``instruction_gaps.gap_words`` in its place (#1746), plus ``headline.gate_note``
   when the gate was not measured or the owner excluded it). A gate held by a met hazard reads
   ``the hazard <id> undermines the <gate> gate``, and one whose condition the repository
   declined reads ``the repository declined <id>, so the <gate> gate cannot hold`` (#828), and
   one not measured reads ``the CI runs tests gate, not measured here (needs a full run)``, never
   as a gate not held (#1640); when every blocking gate reads so, the line opens ``Step 3 not
   measured:`` in place of ``Blocks Step 3:``. The
   Start here line then names the hazard's fix, or says nothing is to do while the decline
   stands and how to lift it (the agent-level marker, or the ``.disabled`` hook files). When that one gate is all that
   stands below a higher Step whose other gates already hold (``headline.one_change_ceiling``,
   #1333), the line adds ``; that one change reaches Step 3.``. When the monorepo unit roll-up
   (``unit_rollup.learn_from``, #1155) names a unit that already holds the first blocking
   gate, the line adds ``` `skills/assess` already does this; copy it.```;
4. what moved since the last run, following the dark-cockpit rule: a run with no committed
   baseline reads ``since_last_run.FIRST_RUN`` ("This run is your baseline; ...") once;
   otherwise one ``Since last run: ...`` line naming only what is non-zero or changed (both
   Steps when they differ, ``since_last_run.step_words``, #1773; actions
   closed with their commits, earlier actions still marked open and how many of them this run no
   longer flags (#1793), gates now in place or no longer in place, each removal the
   pruning ledger credits, a model or model-version change),
   and what could not be read, with its reason. Nothing moved: no line. A missing or
   degraded block reads ``Since last run: not known.``;
5. ``Start here: ...`` and 6. ``Done when: ...``, exactly one each. When a hazard or a declined
   condition blocks the first measured gate, both are that blocker's (item 3), whatever the Top 3
   holds (#1757). Otherwise: the first open entry of
   ``.assess/actions.json`` by rank (``first_action``; its ``first_step``, in backticks unless
   it already holds some, else its ``action``, and its ``done_when``). With no open action:
   below the top Step, the first blocking gate that was measured, else the first
   (``step_reading.first_measured``, the gate the badge's ``next:`` names, #1640), as a task (``GATE_TASK``), linked to its
   catalog entry; at the top Step, the next run of ``/assess`` (``Done when: the next `/assess`
   run still holds every gate.``). The core reads ``actions.json``
   as it stands when the run starts, the file the previous run's finalize step wrote (or the
   committed one), because this run's finalize writes its own Top 3 later. ``assess_finalize.py``
   then re-renders these two lines from the Top 3 it has just written (``lib/card_refresh.py``,
   which calls ``start_lines``), so the finished card names this run's first open action
   (or keeps the hazard's or decline's lines).
   The file read is ``<assess_dir>/actions.json`` only: a scoped run reads
   ``.assess/<slug>/actions.json`` and never the whole-repo ``.assess/actions.json``, whose
   actions belong to another scope; without its own file it falls back as above.

7. the disclosures of the card's headline kind (``headline_kinds.disclosure_facts``, #1697), one
   paragraph each, fact ids ``disclosure:<id>``; ``step`` has none. A lens passes its own ordered
   ids (``disclosures``, #1698). ``kind`` is checked with
   ``headline_kinds.require_kind``: an unknown kind, or ``step`` for a model with no Steps,
   raises ``HeadlineKindError``.

A profile or ``--levels`` run leads the card with ``profiles.model_lines`` (``lib/exec_summary.py``
adds them). ``card_markdown(lines, lead_at, named)`` joins the lines into paragraphs with the lead line bold and
its first "Step" (or "Steps") linked to the glossary (``headline.GLOSSARY_URL``, #1102), as are
"measured catalogue conditions" and "verified" on the Holding line and "not known" on the Since
line (to the glossary's Not measured entry); the profile lines before the lead link the profile
to its file and put a custom model's file name in backticks (``_model_markdown``); under the
``readiness`` kind the lead is the readiness line among them (``lead_at`` below ``named``). ``lines`` stay
plain text. Every rendered line so carries a number, a link or a command (#1253).
The badge message and the ``log.md`` readiness line (``headline.summary``) read the same
``card_facts`` functions.
Tests: ``tests/test_top_card.py``.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, TypedDict

from lib.card_facts import (CardFact, advisories, blocking_gates, fully_in_place, holds, step_gate_ids, step_name,
                             top_step)
from lib.headline_kinds import HeadlineKind, HeadlineKindError, disclosure_facts, require_kind
from lib.scoring.gate_words import GATE_GAP, GATE_TASK
from lib.scoring.instruction_gaps import gap_words, task_words
from lib.scoring.headline import (GATE_CHANGE, GATE_NOUN, GLOSSARY_URL, excluded_hazards_note, gate_note,
                                  one_change_ceiling, reason_word, verified_count)
from lib.scoring.step_reading import first_measured, next_unread, step_reading, unread_gap
from lib.scoring.levels import MaturityModel
from lib.model_change import model_changed_line
from lib.run.decline_markers import HOOKS_DISABLED
from lib.since_last_run import FIRST_RUN, UNKNOWN_CLOSED, step_words
from lib.vocabulary import IN_PLACE

__all__ = ["FACT_IDS", "GATE_GAP", "GATE_TASK", "PROFILES_URL", "STEP_GATES_URL", "CardAction", "card_facts",
           "card_lines", "in_place_section",
           "card_markdown", "first_action", "since_line", "read_first_action", "start_lines"]

# The catalog's Step gates entry: what each gate covers. measured_appendix.CATALOG_URL names the
# same page; importing it here would close a cycle through lib.run.signals.
STEP_GATES_URL = "https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/what-we-measure.md#step-gates"

# Each Step gate as a task a person can do (``GATE_TASK``) and as the gap the card's Blocks
# line names (``GATE_GAP``): ``lib/scoring/gate_words.py`` (#1641). The instructions gate words
# its failing criteria instead: ``lib/scoring/instruction_gaps.py`` (#1746).


# Where each shipped profile lives, linked from the profile lines before the lead.
PROFILES_URL = "https://github.com/bjcoombs/ai-native-toolkit/blob/main/skills/assess/levels/profiles"
DEFAULT_MODEL_URL = "https://github.com/bjcoombs/ai-native-toolkit/blob/main/skills/assess/levels/default.toml"

# The card's facts, each stated by one line at most (tests/test_card_construction.py).
FACT_IDS = ("lead", "in_place", "holding", "blocks", "since", "start_here", "done_when")

# The practices in place the card names by title (#1334); the rest are counted. Their whys are the
# report's In place section: a condition's why runs to 84 words (layer-0-instructions.2), so no
# why fits the first screen's word budget (tests/test_card_construction.py).
IN_PLACE_NAMES = 3

# "Step" or "Steps" as a word (the no-Steps lead links "Steps")
_STEP_WORD = re.compile(r"\bSteps?\b")
# The two places a profile's name stands: the model line's opening and the "(profile: x)" label.
# A row title that holds the word "profile" is never linked.
_PROFILE = re.compile(r"^(Maturity model: )profile ([A-Za-z0-9_.-]+)|(\()profile: ([A-Za-z0-9_.-]+)(\))")
_CUSTOM = re.compile(r"^(Maturity model: )(.+?)(, a custom file)|(\(model: )([^)]+)(\))")


class CardAction(TypedDict):
    """The rank-1 open action the card's Start here and Done when lines read."""

    start: str
    done_when: str


def _lower_first(text: str) -> str:
    """``text`` with its first letter lowered, unless it opens an acronym (``CI-gated merges``)."""
    return text if text[1:2].isupper() else text[:1].lower() + text[1:]


def _sentence(text: str) -> str:
    text = " ".join(text.split()).rstrip(".")
    return f"{text}." if text else text


def first_action(payload: Any) -> CardAction | None:
    """The first open entry of an ``actions.json`` payload by rank: its ``first_step`` (in
    backticks unless it already holds some) or ``action``, and its ``done_when``; None when
    no entry is open and complete."""
    entries = payload.get("actions") if isinstance(payload, Mapping) else None
    if not isinstance(entries, list):
        return None
    open_ = [e for e in entries if isinstance(e, Mapping) and e.get("status") != "done"
             and isinstance(e.get("done_when"), str) and e["done_when"].strip()
             and isinstance(e.get("rank"), int)]
    for entry in sorted(open_, key=lambda e: e["rank"]):
        step, action = entry.get("first_step"), entry.get("action")
        if isinstance(step, str) and step.strip():
            step = " ".join(step.split())
            return {"start": step if "`" in step else f"`{step}`", "done_when": entry["done_when"]}
        if isinstance(action, str) and action.strip():
            return {"start": " ".join(action.split()), "done_when": entry["done_when"]}
    return None


def read_first_action(assess_dir: Path | None) -> CardAction | None:
    """``first_action`` of ``<assess_dir>/actions.json``; None when it is absent or unreadable."""
    if assess_dir is None:
        return None
    try:
        payload = json.loads((assess_dir / "actions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return first_action(payload)


def _gap(blocker: Mapping[str, Any], level: Mapping[str, Any] | None = None) -> str:
    gate = str(blocker.get("gate", ""))
    noun = GATE_NOUN.get(gate, gate)
    if blocker.get("polarity") == "hazard":  # #828: the gate's own conditions are met
        return f"the hazard {blocker.get('condition', '')} undermines the {noun} gate"
    if blocker.get("state") == "declined":  # #828: a declined condition never holds a gate
        return f"the repository declined {blocker.get('condition', '')}, so the {noun} gate cannot hold"
    if blocker.get("state") == "not_measured":  # #1640: never read as a gate not held
        return unread_gap(noun, reason_word(str(blocker.get("reason", ""))) if blocker.get("reason") else "")
    words = gap_words(level, gate) or GATE_GAP.get(gate, f"the {gate} gate does not hold yet")
    return words + gate_note(blocker)  # type: ignore[arg-type]


def _special_start(level: Mapping[str, Any], blocker: Mapping[str, Any]) -> tuple[str, str] | None:
    """Start here and Done when for a gate held by a hazard or a decline (#828); None otherwise."""
    cid = str(blocker.get("condition", ""))
    if blocker.get("polarity") == "hazard":
        hazards = level.get("hazards")
        fix = next((h.get("fix") for h in hazards if isinstance(h, Mapping) and h.get("id") == cid), "") \
            if isinstance(hazards, list) else ""
        task = f"clear the hazard {cid}" + (f": {_lower_first(str(fix))}" if fix else "")
        return (f"Start here: {_sentence(task[:1].upper() + task[1:])}",
                f"Done when: the next `/assess` run no longer reads the hazard {cid}.")
    if blocker.get("state") == "declined":
        declined = level.get("declined")
        hooks = isinstance(declined, list) and any(
            isinstance(d, Mapping) and d.get("id") == cid and d.get("source") == HOOKS_DISABLED for d in declined)
        why, lift = (("the repository's agent hooks are disabled", "remove the `.disabled` suffix from those hook files")
                     if hooks else ("the repository declines agents", "remove `.assess/agents-declined.json`"))
        return (f"Start here: nothing, while {why}. To lift the decline, {lift}.",
                f"Done when: the decline is lifted and the next `/assess` run reads {cid} met.")
    return None


def _lead(level: Mapping[str, Any], model: MaturityModel) -> str | None:
    top = top_step(model)
    step, nxt = level.get("step"), level.get("next_step")
    if top is None:
        return None  # a model without Steps leads with its readiness verdict (#1697)
    if step is None:
        target = nxt.get("step", 1) if isinstance(nxt, Mapping) else 1
        return f"Not yet at Step {target} of {top}."
    note = excluded_hazards_note(level)  # #1767: the excluded hazard that released a gate, beside the Step
    if nxt is None:
        k = advisories(level, model)
        tail = ("" if k == 0 else " · 1 advisory, and it blocks no Step" if k == 1
                else f" · {k} advisories, none blocks the Step")
        return f"Holding Step {step} of {top}{note}{tail}."
    name = step_name(model, step)
    of = f"Step {step} of {top}{note}"
    reading = step_reading(level)
    if reading is not None:  # #1640: the next Step's open gates were not measured
        held = f"{of}: {_lower_first(name)}" if name else of
        return f"{reading} · {held}."  # the held Step's name stays beside its number
    return f"{of}: {_lower_first(name)}." if name else f"{of}."


def _conditions(level: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    conditions = level.get("conditions")
    return [c for c in conditions if isinstance(c, Mapping)] if isinstance(conditions, list) else []


# The roll-up's states after the first four, each named only when some condition is in it (#1698).
_ROLLUP_EXTRA = (("not_applicable", "not applicable"), ("declined", "declined"),
                 ("waiting", "waiting on another condition"))


def _rollup_state(condition: Mapping[str, Any]) -> str:
    """The roll-up state of one condition: held, not held (measured and not holding), not
    measured, excluded by the owner, not applicable, declined, or waiting (a ``requires:`` not met)."""
    if condition.get("disposition") == "excluded_by_owner":
        return "excluded"
    if holds(condition):
        return "held"
    if str(condition.get("reason", "")).startswith("requires:"):
        return "waiting"
    state = str(condition.get("state"))
    return state if state in ("not_measured", "not_applicable", "declined") else "not_held"


def _rollup(level: Mapping[str, Any]) -> str:
    """The ``rollup`` headline (#1697): every condition counted in one state, "not held" only
    for a measured condition that does not hold (#1698)."""
    conditions = _conditions(level)
    states = [_rollup_state(c) for c in conditions]
    extra = "".join(f", {words} {states.count(s)}" for s, words in _ROLLUP_EXTRA if s in states)
    return (f"Roll-up of {len(conditions)} conditions: held {states.count('held')}, not held "
            f"{states.count('not_held')}, not measured {states.count('not_measured')}, excluded by the owner "
            f"{states.count('excluded')}{extra}.")


def _first_gap(condition: Mapping[str, Any] | None) -> str:
    """Why a practice stands below level 1: never an unknown read as a gap (#1640)."""
    if condition is not None and condition.get("disposition") == "excluded_by_owner":
        return "excluded by the owner"
    if condition is None or condition.get("state") == "not_measured":
        return "not measured"
    return "not held"


def _level_line(level: Mapping[str, Any], model: MaturityModel) -> str:
    """The ``level`` headline (#1697): the highest level every practice holds from level 1 up,
    out of the fewest levels any practice defines, so the level named exists in each."""
    by_id = {str(c.get("id")): c for c in _conditions(level)}
    reached = []
    for row in model["rows"]:
        n = 0
        while (c := by_id.get(f"{row['id']}.{n + 1}")) is not None and holds(c):
            n += 1
        reached.append(n)
    top = min((len(row["levels"]) for row in model["rows"]), default=0)
    least = min(reached, default=0)
    if least:
        return f"Level {least} of {top}: every practice holds level {least}."
    gaps = [_first_gap(by_id.get(f"{row['id']}.1")) for row, n in zip(model["rows"], reached) if n == 0]
    parts = [f"{word} for {gaps.count(word)}" for word in ("not held", "not measured", "excluded by the owner")
             if word in gaps]
    return f"Below level 1 of {top} across {len(reached)} practices: level 1 {', '.join(parts)}."


def _title(row_id: str, model: MaturityModel) -> str:
    return next((r["title"] for r in model["rows"] if r["id"] == row_id), row_id)


def _in_place(level: Mapping[str, Any], model: MaturityModel) -> str | None:
    """The In place line (#1334): how many practices are fully in place, the first
    ``IN_PLACE_NAMES`` by title and how many more; None when none is."""
    entries = fully_in_place(level)
    if not entries:
        return None
    n = len(entries)
    names = "; ".join(_title(e["row"], model) for e in entries[:IN_PLACE_NAMES])
    rest = n - IN_PLACE_NAMES
    tail = f"; and {rest} more" if rest > 0 else ""
    return f"{IN_PLACE} {n} {'practice at its' if n == 1 else 'practices at their'} top level: {names}{tail}."


def in_place_section(level: Any, model: MaturityModel) -> str:
    """The report's "In place" section (#1334): every practice fully in place with its level and
    its why, the one place the whys are stated; ``""`` when none is."""
    entries = fully_in_place(level)
    if not entries:
        return ""
    n = len(entries)
    lines = ["## In place", "",
             f"{IN_PLACE} {n} {'practice' if n == 1 else 'practices'} at the top level, each with why it matters.", ""]
    for entry in entries:
        why = entry.get("why", "")
        lines.append(f"- **{_title(entry['row'], model)}**, level {entry['level']} of {entry['level']}"
                     + (f": {why}" if why else "."))
    return "\n".join(lines) + "\n\n"


def _holding(level: Mapping[str, Any], model: MaturityModel, head_sha: str | None) -> str:
    nxt = level.get("next_step")
    target = nxt.get("step") if isinstance(nxt, Mapping) else level.get("step")
    gates = step_gate_ids(model, target) if isinstance(target, int) else []
    blocked = {b.get("gate") for b in blocking_gates(level)}
    held = sum(1 for g in gates if g not in blocked)
    which = "gates" if not isinstance(nxt, Mapping) else f"Step {target} gates"
    at = f" at `{head_sha[:7]}`" if head_sha else ""
    tally = level["tally"]
    return (f"Holding: {held} of {len(gates)} {which} held{at} · {tally['met']} of {tally['measured']} "
            f"measured catalogue conditions met, {verified_count(level['conditions'])} verified.")


def _sibling(gate: str, rollup: Any) -> str | None:
    entries = rollup.get("learn_from") if isinstance(rollup, Mapping) else None
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, Mapping):
            continue
        names = entry.get("names")
        if entry.get("gate") == gate and isinstance(names, list) and names and isinstance(names[0], str):
            return names[0]
    return None


def _blocks(level: Mapping[str, Any], model: MaturityModel, rollup: Any) -> str | None:
    gates = blocking_gates(level)
    nxt = level.get("next_step")
    if not gates or not isinstance(nxt, Mapping):
        return None
    lead = f"Step {nxt.get('step')} not measured" if next_unread(level) is not None else f"Blocks Step {nxt.get('step')}"
    line = f"{lead}: {'; '.join(_gap(b, level) for b in gates)}."
    ceiling = one_change_ceiling(level, model.get("steps", []))
    if ceiling is not None:
        line = f"{line[:-1]}; that one change reaches Step {ceiling}."
    sibling = _sibling(str(gates[0].get("gate", "")), rollup)
    return f"{line} `{sibling}` already does this; copy it." if sibling else line


def _gate_words(gates: Sequence[str]) -> str:
    return " and ".join(GATE_CHANGE.get(g, f"the {g} gate holds") for g in gates)


def since_line(since: Any) -> str | None:
    """The dark-cockpit since line: only what is non-zero, changed or unknown; None when nothing moved."""
    if not isinstance(since, Mapping) or since.get("available") is not True:
        return "Since last run: not known."
    if since.get("first_run") is True:
        return FIRST_RUN
    closed, gained, lost = since.get("closed_count"), since.get("gates_gained"), since.get("gates_lost")
    pruned = since.get("pruned")
    changed = model_changed_line(since)
    steps = step_words(since, changed is not None)  # both Steps whenever they differ (#1773)
    parts: list[str] = [steps] if steps is not None else []
    if isinstance(closed, int) and closed:
        shas = [c.get("completed_sha") for c in since.get("closed") or [] if isinstance(c, Mapping)]
        named = ", ".join(f"`{sha[:7]}`" for sha in shas[:3] if isinstance(sha, str))
        parts.append(("1 action closed" if closed == 1 else f"{closed} actions closed")
                     + (f" ({named}{', ...' if len(shas) > 3 else ''})" if named else ""))
    still, unflagged = since.get("still_open"), since.get("unflagged")
    if isinstance(still, int) and still:  # #1793: finished work left marked open is said, never credited
        cleared = len(unflagged) if isinstance(unflagged, list) else 0
        parts.append(f"{still} earlier action{' still' if still == 1 else 's still'} marked open"
                     + (f", {cleared} no longer flagged" if cleared else ""))
    if isinstance(gained, list) and gained:
        parts.append(f"now in place: {_gate_words(gained)}")
    if isinstance(lost, list) and lost:
        parts.append(f"no longer in place: {_gate_words(lost)}")
    for entry in pruned if isinstance(pruned, list) else []:
        if isinstance(entry, Mapping) and isinstance(entry.get("path"), str) and isinstance(entry.get("saved"), int):
            parts.append(f"pruned always-on text in `{entry['path']}`, saved {entry.get('saved')} always-on lines")
    if changed is not None and not isinstance(gained, list):
        parts.append(_lower_first(changed).replace(" since last run", ""))
    elif not isinstance(gained, list) or not isinstance(lost, list):
        parts.append("gate changes not known")
    if not isinstance(closed, int):
        reason = since.get("closed_reason")
        why = UNKNOWN_CLOSED.get(reason, "") if isinstance(reason, str) else ""
        parts.append(f"closed actions not known ({why})" if why else "closed actions not known")
    return f"Since last run: {'; '.join(parts)}." if parts else None


def start_lines(level: Mapping[str, Any], action: CardAction | None) -> tuple[str, str]:
    """The card's ``Start here:`` and ``Done when:`` lines: the hazard's or decline's when one
    blocks the first measured gate (#1757), else ``action``'s, else that gate as a task, else the
    next run of ``/assess``."""
    # the first measured blocking gate, the one the badge's next: names (#1640)
    first = first_measured(blocking_gates(level))
    special = None if first is None else _special_start(level, first)
    if special is not None:  # no Top 3 row words a hazard or a decline
        return special
    if action is not None:
        return f"Start here: {action['start']}", f"Done when: {_sentence(action['done_when'])}"
    if first is not None:
        gate = str(first.get("gate", ""))
        # the instructions gate names only its failing criteria (#1746)
        task = ". ".join(task_words(level, gate)) or GATE_TASK.get(gate, f"make the {gate} gate hold")
        return (f"Start here: [{task[:1].upper()}{task[1:]}]({STEP_GATES_URL}){gate_note(first)}",  # type: ignore[arg-type]
                f"Done when: the next `/assess` run reads that {GATE_CHANGE.get(gate, f'the {gate} gate holds')}.")
    return ("Start here: run `/assess` again after your next change",
            "Done when: the next `/assess` run still holds every gate.")


def card_facts(level: Any, model: MaturityModel, since: Any, rollup: Any = None,
               head_sha: str | None = None, action: CardAction | None = None,
               kind: HeadlineKind = "step", disclosures: Sequence[str] | None = None) -> list[CardFact]:
    """The card's lines in order, each with its fact id (see the module docstring), then the
    disclosures of ``kind``; ``[]`` when ``level`` is not a level result. ``HeadlineKindError``
    for an unknown kind or a ``step`` headline over a model with no Steps."""
    kind = require_kind(kind)
    stepped = top_step(model) is not None
    if kind == "step" and not stepped:
        raise HeadlineKindError("headline kind step needs a model with Steps; this model defines none")
    if not isinstance(level, Mapping) or "tally" not in level:
        return []
    start, done = start_lines(level, action)
    steps = kind in ("step", "readiness")
    lead = _lead(level, model) if steps else _rollup(level) if kind == "rollup" else _level_line(level, model)
    texts = (lead, _in_place(level, model),
             _holding(level, model, head_sha) if steps and stepped else None,
             _blocks(level, model, rollup) if steps else None, since_line(since), start, done)
    facts: list[CardFact] = [{"fact_id": fid, "text": text} for fid, text in zip(FACT_IDS, texts) if text]
    return [*facts, *disclosure_facts(kind, disclosures)]


def card_lines(level: Any, model: MaturityModel, since: Any, rollup: Any = None,
               head_sha: str | None = None, action: CardAction | None = None,
               kind: HeadlineKind = "step", disclosures: Sequence[str] | None = None) -> list[str]:
    """The card's lines in order, as plain text; ``[]`` when ``level`` is not a level result."""
    return [f["text"] for f in card_facts(level, model, since, rollup, head_sha, action, kind, disclosures)]


def _model_markdown(line: str) -> str:
    """A profile line before the lead: the profile linked to its file, a custom model's file
    name in backticks, and "default model" linked to the default model's file."""
    line = _PROFILE.sub(lambda m: f"{m.group(1)}[profile {m.group(2)}]({PROFILES_URL}/{m.group(2)}.toml)"
                        if m.group(1) else f"([profile: {m.group(4)}]({PROFILES_URL}/{m.group(4)}.toml))",
                        line, count=1)
    line = _CUSTOM.sub(lambda m: f"{m.group(1)}`{m.group(2)}`{m.group(3)}" if m.group(1)
                       else f"{m.group(4)}`{m.group(5)}`{m.group(6)}", line, count=1)
    return line.replace("Not in the default model:", f"Not in the [default model]({DEFAULT_MODEL_URL}):", 1)


def card_markdown(lines: Sequence[str], lead_at: int = 0, named: int | None = None,
                  step_at: int | None = None) -> str:
    """The lines as paragraphs: the lead line (index ``lead_at``) bold, its first "Step" linked
    to the glossary, "measured catalogue conditions" and "verified" on the Holding line linked
    to the catalogue coverage and evidence grade entries, "not known" on the Since line to the
    Not measured entry, and the first ``named`` lines, the profile lines (``lead_at`` when
    None), through ``_model_markdown``. The Step line (``step_at``, ``lead_at`` when None) has
    its first "Step" linked, bold or not."""
    named = lead_at if named is None else named
    step_at = lead_at if step_at is None else step_at
    out: list[str] = []
    for i, line in enumerate(lines):
        if i < named:
            line = _model_markdown(line)
        if i == step_at:
            line = _STEP_WORD.sub(lambda m: f"[{m.group(0)}]({GLOSSARY_URL}#step)", line, count=1)
        if i == lead_at:
            line = f"**{line}**"
        elif line.startswith("Holding: "):
            line = line.replace(" measured catalogue conditions met,",
                                f" [measured catalogue conditions]({GLOSSARY_URL}#catalogue-coverage) met,", 1)
            line = line.replace(" verified.", f" [verified]({GLOSSARY_URL}#evidence-grade).", 1)
        elif line.startswith("Since last run: "):
            line = line.replace("not known", f"[not known]({GLOSSARY_URL}#not-measured)", 1)
        out.append(line)
    return "\n\n".join(out)

