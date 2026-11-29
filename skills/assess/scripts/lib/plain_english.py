"""A plain-English lint for the fixed lines the /assess report pastes verbatim (#1174).

Readers whose first language is not English read the report's fixed lines (the summary at
the top, the call to action, the Step sentences, the gate wording and the finding actions)
least easily, so those lines follow one rule: short sentences in common words, with no idiom
and no phrasal verb. ``lint(text)`` returns a ``PlainIssue`` per sentence that breaks it:

- a sentence of more than ``MAX_WORDS`` words (a sentence ends at ``.``, ``!``, ``?`` or ``;``,
  and a backticked span counts as one word);
- a word or phrase from ``IDIOMS``: idioms and phrasal verbs whose meaning is not the sum of
  their words, matched as whole words, case-insensitively.

``fixed_lines()`` names every fixed line by source and key: ``headline.GATE_CHANGE`` and
``GATE_NOUN``, ``top_card.GATE_TASK`` and ``GATE_GAP``, ``assess_diagrams_ladder.STEP_MEANING``,
``keyhole_signals.FINDING_ACTIONS``, ``headline_kinds.DISCLOSURES`` (#1697), and the summary lines and call to action rendered for
every Step of the default model (``top_card.card_lines``, #1252), so the words as printed
are checked, not only the tables. ``tests/test_plain_english.py`` asserts the
lint passes on all of them. Machine-read output (run-context keys, reason codes, the badge)
is not prose and is not linted.

``manifest_lines()`` (#1186) names every prose string of the check manifest the report or the
catalog prints, keyed ``<entry id>.<field path>``: the ``MANIFEST_PROSE`` fields (titles,
summaries, condition fixes, finding actions, reason-code meanings and next steps, and what a
null reading means). The ``why``
and ``whys`` texts are left out: each was approved by the maintainer under #939, so a shorter
one is proposed and joins the lint only once approved, by its key in ``APPROVED_WHYS``.

``rendered_lines()`` (#1735) is every string code renders as prose: ``fixed_lines()``, the
next-step guidance and measure hints, the shipped models' ``decides`` and ``blind_to`` lines and
the prose in the top card's and the fleet page's sources (``lib/plain_language_pages.py``). ``tests/test_plain_english.py`` lints it, and
``tests/test_plain_language.py`` applies the plain-language rules file to it
(``lib/plain_language.py``).

``untranslated_tokens(english, translation)`` serves the findings template's translation rule
(the labelled translation under the English summary, #1174): it returns each token of the
English that must appear unchanged in the translation and does not, in order. Those are the
backticked spans (ids, paths, commands, code), the link targets, and the bare file names and
paths (a word with a ``/`` or a file extension).

``CRITICAL_WORDS`` (#744, #889) are the words of blame or loss the report and the fleet pages
never use about a team's progress; ``critical_words(text)`` returns those ``text`` holds as a
substring, after removing the exact text of each ``CRITICAL_WORD_EXEMPT`` entry. The fleet credit tests and the engine-text test (the headline, the Next line, the
gate notes and reason words) read the one tuple. Tests: ``tests/test_plain_english.py``.
"""
from __future__ import annotations

import re
from typing import TypedDict


__all__ = ["APPROVED_WHYS", "CRITICAL_WORDS", "CRITICAL_WORD_EXEMPT", "IDIOMS", "MAX_WORDS", "MANIFEST_PROSE", "PlainIssue", "fixed_lines", "lint", "rendered_lines",
           "critical_words", "manifest_lines", "untranslated_tokens"]

# Long sentences are the first thing a reader in a second language loses track of.
MAX_WORDS = 25

# Idioms and phrasal verbs a reader in a second language may not know: each one means more
# than its words. Small on purpose: the list names the forms the fixed lines are most likely
# to drift into, not every idiom in English.
IDIOMS = (
    "at the end of the day", "bear in mind", "boils down", "by and large", "carry out",
    "come up with", "figure out", "find out", "going forward", "heads up", "in a nutshell",
    "keep an eye on", "keep track of", "kick off", "look into", "low-hanging fruit", "moving forward",
    "on the fly", "out of the box", "pick up", "point out", "rule of thumb", "set up",
    "sort out", "take care of", "under the hood", "work out", "moved on", "moves on",
)

_SENTENCE = re.compile(r"(?<=[.!?;])\s+")
# Sentence marks inside a code span are hidden while splitting, so code never ends a sentence.
_HIDE = str.maketrans({".": "\0", "!": "\1", "?": "\2", ";": "\3"})
_SHOW = str.maketrans({"\0": ".", "\1": "!", "\2": "?", "\3": ";"})
_CODE = re.compile(r"`[^`]*`")


class PlainIssue(TypedDict):
    """One sentence that breaks the plain-English rule."""

    sentence: str
    reason: str  # "too_long" or "idiom:<the idiom>"


def _words(sentence: str) -> int:
    return len(_CODE.sub("CODE", sentence).split())


def lint(text: str) -> list[PlainIssue]:
    """Each sentence of ``text`` that is too long or holds an idiom, in order."""
    issues: list[PlainIssue] = []
    for sentence in (s.strip() for s in _SENTENCE.split(_CODE.sub(lambda m: m.group(0).translate(_HIDE), text))):
        if not sentence:
            continue
        shown = sentence.translate(_SHOW)
        if _words(shown) > MAX_WORDS:
            issues.append({"sentence": shown, "reason": "too_long"})
        prose = _CODE.sub(" ", shown).lower()
        for idiom in IDIOMS:
            words = r"\s+".join(re.escape(w) for w in idiom.split())  # a line wrap is still a space
            if re.search(rf"(?<![\w-]){words}(?![\w-])", prose):
                issues.append({"sentence": shown, "reason": f"idiom:{idiom}"})
    return issues


def _rendered() -> dict[str, str]:
    """The top card's lines as printed, for each Step of the default model (#1252)."""
    from lib.scoring.level_tally import default_model
    from lib.top_card import card_lines
    model = default_model()
    steps = model.get("steps", [])
    tally = {"met": 0, "measured": 0, "not_measured": 0}
    out: dict[str, str] = {}
    for s in steps:
        gates = [g for g in s["gates"] if g["id"] not in
                 {x["id"] for p in steps if p["step"] == s["step"] - 1 for x in p["gates"]}]
        blockers = [{"kind": "gate", "gate": g["id"], "condition": f"{g['row']}.{g['level']}", "state": "unmet"}
                    for g in gates]
        level: dict[str, object] = {"step": s["step"] - 1 or None, "next_step": {"step": s["step"], "blockers": blockers},
                 "tally": tally, "conditions": []}
        if s["step"] > 1:
            for i, line in enumerate(card_lines(level, model, None)):
                out[f"card.step{s['step'] - 1}.{i}"] = line
    top = max((s["step"] for s in steps), default=0)
    if top:
        level = {"step": top, "next_step": None, "tally": tally, "conditions": []}
        for i, line in enumerate(card_lines(level, model, {"available": True, "first_run": True})):
            out[f"card.step{top}.{i}"] = line
    return out


def fixed_lines() -> dict[str, str]:
    """Every fixed user-facing line, keyed ``<source>.<key>``."""
    from lib.assess_diagrams_ladder import STEP_MEANING
    from lib.scoring.headline import GATE_CHANGE, GATE_NOUN
    from lib.keyhole.keyhole_signals import FINDING_ACTIONS
    from lib.headline_kinds import DISCLOSURES
    from lib.top_card import GATE_GAP, GATE_TASK
    out: dict[str, str] = {}
    for source, table in (("GATE_CHANGE", GATE_CHANGE), ("GATE_NOUN", GATE_NOUN), ("GATE_TASK", GATE_TASK),
                          ("GATE_GAP", GATE_GAP),
                          ("STEP_MEANING", STEP_MEANING), ("FINDING_ACTIONS", FINDING_ACTIONS),
                          ("DISCLOSURES", DISCLOSURES)):
        out.update({f"{source}.{k}": str(v) for k, v in table.items()})
    out.update(_rendered())
    return out


def _guidance_lines() -> dict[str, str]:
    """The next-step guidance for every criterion of the shipped models, and each measure hint."""
    from lib.scoring.levels import load_levels
    from lib.scoring.next_step_guidance import guidance, measure_hint
    from lib.scoring.next_step_guidance_outside import ELSEWHERE_CONDITIONS, ELSEWHERE_SIGNALS, not_found_note
    from lib.scoring.signal_grades import DEFAULT_LEVELS
    out: dict[str, str] = {}
    for path in (DEFAULT_LEVELS, *sorted((DEFAULT_LEVELS.parent / "profiles").glob("*.toml"))):
        model = load_levels(path)
        for row in model["rows"]:
            for level in row["levels"]:
                for c in level["criteria"]:
                    words = guidance(c["signal"], c["op"], c["value"])
                    key = f"guidance.{c['signal']}.{c['op']}.{c['value']}"
                    if words:
                        out[f"{key}.change"], out[f"{key}.done_when"] = words["change"], words["done_when"]
                    out[f"hint.{c['signal'].split('.', 1)[0]}"] = measure_hint(c["signal"])
        for kind, entries in (("row", model["rows"]), ("step", model.get("steps", []))):
            for entry in entries:
                ident = entry.get("id", entry.get("step"))
                for line in ("title", "name", "decides", "blind_to"):
                    if isinstance(entry.get(line), str):
                        out[f"{path.stem}.{kind}.{ident}.{line}"] = str(entry.get(line))
    for where in (*ELSEWHERE_CONDITIONS.values(), *ELSEWHERE_SIGNALS.values()):
        out[f"not_found.{where[:24]}"] = not_found_note(where)
    return out


def rendered_lines() -> dict[str, str]:
    """Every string /assess code renders as prose (#1735): ``fixed_lines()``, the next-step
    guidance and measure hints, the shipped models' ``decides`` and ``blind_to`` lines, and the
    prose in the top card's and the fleet page's sources (``lib.plain_language_pages``). ``lint``
    and the plain-language rules (``lib.plain_language``) read it."""
    from lib.plain_language_pages import card_source_lines, page_lines
    return {**fixed_lines(), **_guidance_lines(), **card_source_lines(), **page_lines()}


_LINK_TARGET = re.compile(r"\]\(([^)]+)\)")
_PATHLIKE = re.compile(r"(?<![\w`])([\w.-]+/[\w./-]*[\w]|[\w-]+\.(?:md|py|toml|json|yml|yaml|txt))(?![\w`])")


def untranslated_tokens(english: str, translation: str) -> list[str]:
    """Each id, path, command, code span or link target of ``english`` missing from ``translation``."""
    tokens = [m.group(0) for m in _CODE.finditer(english)]
    tokens += [m.group(1) for m in _LINK_TARGET.finditer(english)]
    prose = _LINK_TARGET.sub("](", _CODE.sub(" ", english))
    tokens += [m.group(1) for m in _PATHLIKE.finditer(prose)]
    # a whole token: AGENTS.md inside OLD_AGENTS.md is not the same file
    return [t for t in dict.fromkeys(tokens)
            if not re.search(rf"(?<![\w./-]){re.escape(t)}(?![\w/-])", translation)]


# The manifest fields the report and the catalog print as prose (#1186).
MANIFEST_PROSE = frozenset({"title", "summary", "fix", "action", "means", "null_means", "next_step"})
# ``why`` and ``whys`` keys whose shorter text the maintainer approved (#939, #1186); each joins
# the lint once approved. Empty until the first approval.
APPROVED_WHYS: frozenset[str] = frozenset()


def manifest_lines() -> dict[str, str]:
    """Every prose string of the check manifest, keyed ``<entry id>.<field path>`` (see the docstring)."""
    from lib.manifest.check_manifest import core_manifest
    out: dict[str, str] = {}

    def walk(value: object, path: tuple[str, ...]) -> None:
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, (*path, str(k)))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, (*path, str(i)))
        elif isinstance(value, str) and len(path) > 1:
            key = ".".join(path)
            why = path[-1] == "why" or path[-2] == "whys"
            if (not why and path[-1] in MANIFEST_PROSE) or (why and key in APPROVED_WHYS):
                out[key] = value
    for entry in core_manifest()["entries"]:
        walk({k: v for k, v in entry.items() if k != "id"}, (str(entry.get("id")),))
    return out


# Words that read as blame or loss, kept out of what the report and the fleet pages say about a
# team's progress (#744, #889): the fleet credit section and the engine's own text (the headline,
# the Next line, gate notes and reason words) are tested against them.
CRITICAL_WORDS = ("regress", "lost", "broke", "behind", "worst", "fail", "bad", "rank")


# Engine text that holds a critical word yet describes what a check does, not how a team is doing.
# Keyed by its ``fixed_lines()`` location, with its exact text: a change to the text fails the
# engine-text test until this entry is looked at again (#889).
class Exemption(TypedDict):
    text: str
    reason: str


CRITICAL_WORD_EXEMPT: dict[str, Exemption] = {
    "GATE_CHANGE.ci_runs_tests": {"text": "CI turns red on a broken check",
                                  "reason": "describes what a check does, not how the team is doing"},
}


def critical_words(text: str, words: tuple[str, ...] = CRITICAL_WORDS) -> list[str]:
    """Each of ``words`` that ``text`` holds, as a substring, case-insensitively, in order.

    A substring catches every inflection ("failed", "regressed", "falling behind"). The exact
    text of each ``CRITICAL_WORD_EXEMPT`` entry is removed first, wherever it is quoted. A word
    that only contains a stem ("badge" holds "bad") is a false match: give it an exemption,
    never shorten the tuple."""
    lower = text.lower()
    for exempt in CRITICAL_WORD_EXEMPT.values():
        lower = lower.replace(exempt["text"].lower(), " ")
    return [w for w in words if w in lower]
