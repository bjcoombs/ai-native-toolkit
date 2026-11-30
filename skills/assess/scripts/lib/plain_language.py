"""The plain-language rules linter for the strings /assess code renders (#1735).

The rules are data: ``plain-language-rules.yaml``, kept in the deslop skill's ``references/``
and copied into this skill's ``references/`` by the standalone build. ``rules_path()`` finds the
copy beside this skill first, then the deslop original; nothing is imported from deslop. The
caller parses the file (the test does it with PyYAML, a dev dependency) and passes the mapping in,
so this module needs no YAML library.

``check(text, rules)`` splits ``text`` into sentences at the file's end marks, sorts each into an
instruction or a description by its first words, and applies every rule whose ``applies_to``
names that kind. It returns one ``PlainFinding`` per rule a sentence breaks, with the severity the
rule gives that kind: ``breach`` must be fixed, ``advice`` may stay. ``breaches`` keeps the first.

Before matching, markdown links read as their text, bold marks go, and each backticked span is
masked to one word (``mask_code_spans``, which ``skill_disclosure`` reuses for its
third-person description check), so a command, a path or an id never counts as prose. Joiners
(``one-instruction``) and glossary words are matched on the masked text, so a ``;`` or an ``and``
inside code starts no second instruction. A description's ``;`` list items are measured one at a
time, as the existing 25-word lint (``lib.plain_english.lint``) splits them. The detection is a heuristic, as the rules file says:
a participle ending, a word after a preposition. A false breach is fixed in the rules file (its
word lists), never by a per-string exemption here.

``plain``, ``mask_prose`` and ``split_sentences`` are public so the instruction complexity
ratios (``lib.instructions.instruction_complexity``, #1893) read prose the same way.

The strings it checks are ``plain_english.rendered_lines()``: the fixed lines (the top card, gate
words, disclosures), the next-step guidance, the shipped models' ``decides`` and ``blind_to``
lines and the top card's and fleet page's source prose. Tests: ``tests/test_plain_language.py``.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, TypedDict

__all__ = [
    "RULES_FILE", "PlainFinding", "breaches", "check", "mask_code_spans", "mask_prose", "plain",
    "rules_path", "sentences", "split_sentences",
]

RULES_FILE = "plain-language-rules.yaml"
_SKILL = Path(__file__).resolve().parents[2]

# A code span opens and closes with backtick fences of one length (``a`b`` is one span).
_CODE = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)", re.S)
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_MASK = "codespan"
_STRIP = ".,;:!?\"'()[]*"

Rules = Mapping[str, Any]


class PlainFinding(TypedDict):
    """One rule one sentence breaks."""

    rule: str
    severity: str  # "breach" or "advice"
    sentence: str


def rules_path(skill_dir: Path = _SKILL) -> Path:
    """The rules file: the copy in this skill's ``references/``, else the deslop original."""
    bundled = skill_dir / "references" / RULES_FILE
    return bundled if bundled.is_file() else skill_dir.parent / "deslop" / "references" / RULES_FILE


def plain(text: str) -> str:
    """``text`` with links read as their text and bold marks removed."""
    return _LINK.sub(r"\1", text).replace("**", "")


def mask_prose(text: str) -> str:
    """``plain(text)`` with each code span masked to one word, so code never reads as prose."""
    return mask_code_spans(plain(text))


def sentences(text: str, rules: Rules) -> list[str]:
    """The sentences of ``text``; an end mark inside a code span ends none."""
    return split_sentences(text, rules["sentences"]["end_marks"])


def split_sentences(text: str, marks: str | list[str] | tuple[str, ...]) -> list[str]:
    """The sentences of ``text`` split after any of ``marks``; an end mark inside a code span ends none.

    Each sentence is a substring of ``plain(text)``.
    """
    hidden: dict[str, str] = {}

    def hide(m: re.Match[str]) -> str:
        key = f"\0{len(hidden)}\0"
        hidden[key] = m.group(0)
        return key

    masked = _CODE.sub(hide, plain(text).strip())
    ends = "".join(re.escape(c) for c in marks)
    out = []
    for part in re.split(rf"(?<=[{ends}])\s+", masked):
        for key, code in hidden.items():
            part = part.replace(key, code)
        if part.strip():
            out.append(part.strip())
    return out


def mask_code_spans(text: str) -> str:
    """``text`` with each backticked span replaced by one word, so code never reads as prose."""
    return _CODE.sub(_MASK, text)


def _masked(sentence: str) -> str:
    return mask_code_spans(sentence)


def _words(sentence: str) -> list[str]:
    words = (w.strip(_STRIP).lower() for w in _masked(sentence).split())
    return [w for w in words if re.search(r"\w", w)]


def _by_id(rules: Rules) -> dict[str, Mapping[str, Any]]:
    return {r["id"]: r for r in rules["rules"]}


def _kind(words: list[str], rules: Rules) -> str:
    opener = rules["sentences"]["instruction"]
    if words and (" ".join(words[:2]) in opener["phrases"] or words[0] in opener["phrases"]):
        return "instruction"
    if words and words[0] in opener["verbs"]:
        be_forms = _by_id(rules)["active-voice"]["detect"]["be_forms"]
        window = words[1:1 + opener["noun_opener_window"]]
        return "description" if any(w in be_forms for w in window) else "instruction"
    return "description"


def _too_long(rule: Mapping[str, Any], sentence: str, words: list[str], rules: Rules) -> bool:
    if "description" not in rule["applies_to"]:
        return len(words) > int(rule["max_words"])
    # A description's list items are measured one at a time (``description_item_marks``).
    marks = "".join(re.escape(m) for m in rules["sentences"]["description_item_marks"])
    return any(len(_words(item)) > int(rule["max_words"]) for item in re.split(rf"[{marks}]", _masked(sentence)))


def _stacked(rule: Mapping[str, Any], sentence: str, words: list[str], rules: Rules) -> bool:
    verbs = "|".join(map(re.escape, rules["sentences"]["instruction"]["verbs"]))
    joiners = rule["detect"]["joiners"]
    word_j = "|".join(re.escape(j) for j in joiners if j[0].isalpha())
    mark_j = "|".join(re.escape(j).replace(r"\ ", r"\s*") for j in joiners if not j[0].isalpha())
    either = "|".join(part for part in (word_j and rf"(?<!\w)(?:{word_j})", mark_j) if part)
    pattern = rf"(?:{either})\s+(?:{verbs})\b"
    return bool(re.search(pattern, _masked(sentence).lower()))


def _passive(rule: Mapping[str, Any], sentence: str, words: list[str], rules: Rules) -> bool:
    d = rule["detect"]
    for i, w in enumerate(words[:-1]):
        if w not in d["be_forms"]:
            continue
        nxt = words[i + 1]
        if nxt in d["may_come_between"] and i + 2 < len(words):
            nxt = words[i + 2]
        if nxt in d["not_participles"]:
            continue
        if nxt in d["irregular_participles"] or any(
                nxt.endswith(e) and len(nxt) > len(e) + 2 for e in d["participle_endings"]):
            return True
    return False


def _ing_noun(rule: Mapping[str, Any], sentence: str, words: list[str], rules: Rules) -> bool:
    d = rule["detect"]
    joins = {*d["after_determiners"], *d["after_prepositions"], *d["determiner_then"]}
    for i, w in enumerate(words[1:], start=1):
        if not w.endswith("ing") or w in d["not_ing_forms"] or len(w) < 5:
            continue
        before = words[i - 1]
        after = words[i + 1] if i + 1 < len(words) else None
        adjective = w in d["participial_adjectives"] and before not in d["gerund_prepositions"]
        if adjective and after is not None and after not in joins:
            continue  # "a list of existing files": an adjective before its noun
        if before in d["after_prepositions"] or (
                before in d["after_determiners"] and (after is None or after in d["determiner_then"])):
            return True
    return False


def _off_glossary(rule: Mapping[str, Any], sentence: str, words: list[str], rules: Rules) -> bool:
    lowered = _masked(sentence).lower()
    return any(re.search(rf"(?<![\w-]){re.escape(a.lower())}(?![\w-])", lowered)
               for entry in rules["glossary"] for a in entry["avoid"])


_DETECTORS = {
    "instruction-length": _too_long,
    "description-length": _too_long,
    "one-instruction": _stacked,
    "active-voice": _passive,
    "no-ing-nouns": _ing_noun,
    "glossary": _off_glossary,
}


def check(text: str, rules: Rules) -> list[PlainFinding]:
    """Every rule each sentence of ``text`` breaks, in order, with its severity."""
    out: list[PlainFinding] = []
    for sentence in sentences(text, rules):
        words = _words(sentence)
        kind = _kind(words, rules)
        for rule in rules["rules"]:
            severity = rule["applies_to"].get(kind)
            if severity and _DETECTORS[rule["id"]](rule, sentence, words, rules):
                out.append({"rule": rule["id"], "severity": severity, "sentence": sentence})
    return out


def breaches(text: str, rules: Rules) -> list[PlainFinding]:
    """The findings of ``check`` that must be fixed."""
    return [f for f in check(text, rules) if f["severity"] == "breach"]
