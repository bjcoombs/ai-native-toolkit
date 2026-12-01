"""Opposite rules on one subject in instruction files that load together (#1895, part of #1850).

Two instruction files an agent reads together can carry opposite rules ("always run
`make check`" in one, "never run `make check`" in another), and the agent then follows
whichever it read last. ``/doc-contradictions`` finds such pairs with a model, one cluster at
a time, which is too costly for every ``/assess``. This pass catches the explicit opposites
offline and names ``/doc-contradictions`` (``BACKSTOP``) as the pass for the rest: paraphrase,
rules with no code span, and a document against the code. Precision over recall, as in
``instruction_placement``: a false contradiction costs more trust than a missed one, so every
doubtful unit is left untagged. Informational: no condition, Step or grade reads it.

Tagging (``tag_rule``), per ``instruction_complexity.split_units`` unit, on its masked prose
(each code span one word, so a modal word inside code is code):

- modality: ``MUST NOT`` (never, must not, do not, don't), else ``MUST`` (must, always,
  required, shall) or ``MAY`` (may, optional, is or are allowed to). The ``MUST NOT`` phrases
  are read first and blanked, so "must not" is not also a ``MUST``. A unit with words from two
  classes, a modal word after "not", "cannot" or the "n't" of a contraction ("not always",
  "shouldn't always"), a condition (if, when, unless) in the unit or in a list item it sits
  under at any depth (``tag_units``), or a closing ``?`` is not tagged.
- bare: only a bare rule is tagged. With the modal words, the verb, the code spans and the
  articles taken out, at most one other word (``MAX_OTHER_WORDS``) may remain, as "you" in
  "You must run `make check`." A longer rule is qualified ("before pushing", "inside a
  worktree", "via a PR", "once checks pass", "directly") and two qualified rules need not
  clash, so it stays untagged.
- subject: the first word after the first modal phrase, lowercased, skipping ``to``, then the
  sorted distinct backticked spans of the unit's ``text``, as "run `make check`". No
  backticked span, or no word after the modal phrase, gives no subject and no tag; so does a
  code span, an article ("is optional, a ...") or a form of be or have there, since "`name`
  must be short" and "`name` must not be empty" share that word but not their predicate.

Pairing (``scan_instruction_contradictions``): two tagged rules with one subject and opposite
modality (``MUST`` with ``MUST NOT``, ``MAY`` with ``MUST NOT``; never ``MUST`` with ``MAY``)
pair when both sit in one file, in the Claude Code always-loaded set
(``nested_instructions.budget.claude_code.files``: the root ``CLAUDE.md``, its ``@imports`` by
``instruction_budget.follow_imports``, and unscoped ``.claude/rules``), or in one skill or
agent file with the ``.md`` references ``skill_disclosure`` resolved for it
(``skill_disclosure.find_references``). Two unrelated skills never pair. The files read are
the present root instruction files (``instruction_files``), the nested ones
(``nested_instructions.files``), that always-loaded set, and each skill or agent file with its
references; an unavailable input block adds none. A pair found in several groups is listed
once; ``a`` is the side earlier by path, then line.

The ``instruction_contradictions`` block, in run-context.json and the headless document: ``available``, ``files_considered`` (files read),
``rules_tagged``, ``pairs`` (``subject``, ``a`` and ``b``, each ``path``, ``line``,
``modality`` and ``text``, the unit's text cut to ``MAX_TEXT`` characters; at most
``MAX_PAIRS``, sorted by ``a`` then ``b``), ``pairs_total`` and ``backstop``. Counts-only
keeps the counts, paths, lines and modalities and drops the subject and text
(``checks/core/instruction_contradictions.toml``). The report line is
``lib/report/contradictions_report.py``. Tests: ``tests/test_instruction_contradictions.py``.
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, TypedDict

from lib.instructions.instruction_complexity import InstructionUnit, split_units

__all__ = [
    "BACKSTOP", "MAX_OTHER_WORDS", "MAX_PAIRS", "MAX_TEXT", "ContradictionPair", "InstructionContradictionsBlock",
    "Rule", "RuleSide", "scan_instruction_contradictions", "tag_rule", "tag_units",
]

BACKSTOP: Final = "doc-contradictions"
MAX_PAIRS: Final = 50
MAX_TEXT: Final = 200

_MUST_NOT = re.compile(r"\b(?:must\s+not|mustn['’]t|never|do\s+not|don['’]?t)\b", re.IGNORECASE)
_MUST = re.compile(r"\b(?:must|always|required|shall)\b", re.IGNORECASE)
_MAY = re.compile(r"\b(?:may|optional|(?:is|are)\s+allowed\s+to)\b", re.IGNORECASE)
# "not" as a word, or the "n't" of a contraction (doesn't, shouldn't, can't), before a modal word.
_NEGATED = re.compile(r"(?:\bnot|\bcannot|n['’]t)\s*$", re.IGNORECASE)
MAX_OTHER_WORDS: Final = 1
_ARTICLES: Final = frozenset({"a", "an", "the"})
_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_CODE_SPAN: Final = "codespan"  # plain_language.mask_prose's stand-in for a code span
# The code span, the articles, and be and have, whose
# predicate (not the word) carries the rule: no subject verb follows.
_NOT_VERBS: Final = frozenset({_CODE_SPAN, *_ARTICLES, "be", "been", "being", "is", "are",
                               "have", "has", "had"})
_OPPOSITE: Final = frozenset({frozenset({"MUST", "MUST NOT"}), frozenset({"MAY", "MUST NOT"})})


@dataclass(frozen=True)
class Rule:
    """One tagged instruction unit."""

    path: str
    line: int
    modality: str  # MUST | MUST NOT | MAY
    subject: str
    text: str


class RuleSide(TypedDict):
    path: str
    line: int
    modality: str
    text: str


class ContradictionPair(TypedDict):
    subject: str
    a: RuleSide
    b: RuleSide


class InstructionContradictionsBlock(TypedDict):
    available: bool
    files_considered: int
    rules_tagged: int
    pairs: list[ContradictionPair]
    pairs_total: int
    backstop: str


def _modality(prose: str) -> tuple[str, int] | None:
    """The unit's one modality and where its first phrase ends, or None when unclear."""
    found: dict[str, int] = {}
    hits = list(_MUST_NOT.finditer(prose))
    if hits:
        found["MUST NOT"] = hits[0].end()
    blanked = _MUST_NOT.sub(lambda m: " " * len(m.group(0)), prose)
    for name, pattern in (("MUST", _MUST), ("MAY", _MAY)):
        for match in pattern.finditer(blanked):
            if _NEGATED.search(blanked[:match.start()]):
                return None
            found.setdefault(name, match.end())
    for match in hits:
        if _NEGATED.search(prose[:match.start()]):
            return None
    if len(found) != 1:
        return None
    ((name, end),) = found.items()
    return name, end


def _verb(rest: str) -> str | None:
    for word in _WORD.findall(rest):
        lower = word.lower()
        if lower == "to":
            continue
        return None if lower in _NOT_VERBS else lower
    return None


def _other_words(prose: str, verb: str) -> int:
    """Words left once the modal phrases, the verb, the code spans and the articles are out."""
    for pattern in (_MUST_NOT, _MUST, _MAY):
        prose = pattern.sub(" ", prose)
    words = [w.lower() for w in _WORD.findall(prose)]
    words = [w for w in words if w != _CODE_SPAN and w not in _ARTICLES]
    if verb in words:
        words.remove(verb)
    return len(words)


def tag_rule(unit: InstructionUnit, path: str = "", under_condition: bool = False) -> Rule | None:
    """The unit as a rule with a modality and subject, or None (see the module doc).

    ``under_condition``: a list item the unit sits under carries a condition."""
    if under_condition or unit.conditions or unit.text.rstrip().endswith("?"):
        return None
    spans = sorted({m.group(2).strip() for m in _SPAN.finditer(unit.text) if m.group(2).strip()})
    if not spans:
        return None
    modal = _modality(unit.prose)
    if modal is None:
        return None
    verb = _verb(unit.prose[modal[1]:])
    if verb is None:
        return None
    if _other_words(unit.prose, verb) > MAX_OTHER_WORDS:
        return None
    subject = " ".join([verb, *(f"`{s}`" for s in spans)])
    return Rule(path, unit.line, modal[0], subject, unit.text[:MAX_TEXT])


def tag_units(units: list[InstructionUnit], path: str = "") -> list[Rule]:
    """The tagged rules among one file's ``split_units``, a unit under a conditional item untagged."""
    out: list[Rule] = []
    for unit in units:
        up, under = unit.parent, False
        while up is not None and not under:
            under, up = bool(units[up].conditions), units[up].parent
        rule = tag_rule(unit, path, under)
        if rule is not None:
            out.append(rule)
    return out


def _read(repo: Path, rel: str) -> str | None:
    path = (repo / rel).resolve()
    if not path.is_relative_to(repo) or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _available(block: Any) -> bool:
    return isinstance(block, Mapping) and block.get("available") is True


def _always_loaded(nested: Any) -> list[str]:
    if not _available(nested):
        return []
    budget = nested.get("budget")
    claude = budget.get("claude_code") if isinstance(budget, Mapping) else None
    files = claude.get("files") if isinstance(claude, Mapping) else None
    return [f for f in files if isinstance(f, str)] if isinstance(files, list) else []


def _skill_groups(skills: Any) -> list[list[str]]:
    if not _available(skills) or not isinstance(skills.get("files"), list):
        return []
    groups: list[list[str]] = []
    for entry in skills["files"]:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("path"), str):
            continue
        folder = posixpath.dirname(entry["path"])
        found = entry.get("references")
        refs: list[Any] = found if isinstance(found, list) else []
        groups.append([entry["path"], *(
            posixpath.normpath(posixpath.join(folder, r["target"])) for r in refs
            if isinstance(r, Mapping) and r.get("resolved") is True
            and isinstance(r.get("target"), str) and r["target"].endswith(".md"))])
    return groups


def _root_files(instruction_files: Any, nested: Any) -> list[str]:
    paths = [rel for rel, entry in instruction_files.items()
             if isinstance(entry, Mapping) and entry.get("present") and not entry.get("is_alias")
             ] if isinstance(instruction_files, Mapping) else []
    if _available(nested) and isinstance(nested.get("files"), list):
        paths.extend(f["path"] for f in nested["files"]
                     if isinstance(f, Mapping) and isinstance(f.get("path"), str))
    return paths


def _side(rule: Rule) -> RuleSide:
    return {"path": rule.path, "line": rule.line, "modality": rule.modality, "text": rule.text}


def _pairs(groups: Iterable[list[str]], rules: Mapping[str, list[Rule]]) -> list[ContradictionPair]:
    seen: dict[tuple[str, int, str, int], ContradictionPair] = {}
    for group in groups:
        by_subject: dict[str, list[Rule]] = {}
        for path in dict.fromkeys(group):
            for rule in rules.get(path, []):
                by_subject.setdefault(rule.subject, []).append(rule)
        for subject, tagged in by_subject.items():
            for i, one in enumerate(tagged):
                for two in tagged[i + 1:]:
                    if frozenset({one.modality, two.modality}) not in _OPPOSITE:
                        continue
                    a, b = sorted((one, two), key=lambda r: (r.path, r.line))
                    key = (a.path, a.line, b.path, b.line)
                    seen.setdefault(key, {"subject": subject, "a": _side(a), "b": _side(b)})
    return [seen[k] for k in sorted(seen)]


def scan_instruction_contradictions(
    repo_root: Path, instruction_files: Any, nested_instructions: Any, skill_disclosure: Any,
) -> InstructionContradictionsBlock:
    """Build the ``instruction_contradictions`` block (see the module doc)."""
    repo = repo_root.resolve()
    loaded = _always_loaded(nested_instructions)
    skills = _skill_groups(skill_disclosure)
    candidates = list(dict.fromkeys(
        [*_root_files(instruction_files, nested_instructions), *loaded,
         *(p for group in skills for p in group)]))
    rules: dict[str, list[Rule]] = {}
    for rel in candidates:
        text = _read(repo, rel)
        if text is None:
            continue
        rules[rel] = tag_units(split_units(text), rel)
    pairs = _pairs([[p] for p in rules] + [loaded] + skills, rules)
    return {
        "available": True,
        "files_considered": len(rules),
        "rules_tagged": sum(len(r) for r in rules.values()),
        "pairs": pairs[:MAX_PAIRS],
        "pairs_total": len(pairs),
        "backstop": BACKSTOP,
    }
