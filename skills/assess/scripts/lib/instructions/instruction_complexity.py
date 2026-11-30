"""Instruction complexity as ratios, per section and per file (#1893, part of #1850).

A size count says how long an instruction file is, not how hard it is to follow: a skill
full of branches and a flat checklist of the same length read alike. After the HECATE
paper (arXiv 2607.01903), this module splits a Markdown file into instruction units and
reports the share of units that carry a condition, the nested conditions and the
directive density. No model and no new dependency. No condition or Step reads it; the
instruction-file map (#1850) draws it. A proxy, not a grade.

Units (``split_units``, public: the contradiction pass and the ``instruction_map`` block
build on it). Outside the frontmatter (``instruction_placement.frontmatter_end``) and
fences (``instruction_placement.fence_mask``), skipping headings and blank lines:

- a list item (``-``, ``*``, ``+`` or ``1.``) with its continuation lines is one unit;
  its ``parent`` is the nearest enclosing item, by indent, that is itself a unit;
- a prose paragraph splits into sentences at ``.``, ``!`` and ``?``
  (``plain_language.split_sentences``: an end mark inside a code span ends none);
- a table row is one unit, its prose read without the outer pipes so a first cell opening
  with a directive counts; a separator row and the header row above it are none;
- a leading blockquote ``>`` is dropped, HTML comments (one line or several) are dropped
  without ending a paragraph (an opener inside a code span is text), and a unit with no word character is no unit.

Setext headings and indented (four-space) code blocks read as prose, as they do in
``split_sections`` and ``fence_mask``. An abbreviation such as ``e.g.`` ends a sentence, as it does
in ``split_sentences``.

Each unit keeps its ``text`` in ``plain_language.plain`` form, whatever its kind (links
read as their text, bold marks gone, whitespace collapsed; code spans keep their
backticks for a caller that keys on them, though ``plain`` also drops a ``**`` or reads a
link inside one), and its masked ``prose`` (``plain_language.mask_prose``: links read as their
text, each code span one word), and every reading uses the masked prose, so an ``if``
in a backticked command or a fence is not a condition.

Readings per unit. ``conditions``: the words ``if``, ``when`` and ``unless`` in the
prose. ``nested``: each condition after the first in the unit, plus one when a
conditional list item sits under a conditional item at any depth above it (an
unconditional middle level does not undo the nesting). ``directive``: the
``hard_rules`` pattern ``instruction_placement.DIRECTIVE`` matches the prose (its lower-case words
count only at the start of a unit, so a directive after a leading condition, such as
``If red, never merge.``, is not counted).

``ratios`` over any list of units gives ``units``, ``conditional_units``,
``conditional_share``, ``nested_conditions``, ``nested_per_unit``, ``directive_units``
and ``directive_density``, the ratios rounded to four places. Ratios, not counts, so
repeating a file's body leaves every ratio unchanged. No units reads ``null`` ratios,
never 0: an empty section has nothing to measure.

``file_complexity(text)`` gives the file's ratios and one entry per
``instruction_placement.split_sections`` section (``heading``, ``start_line``,
``end_line``, ``ratios``). Nesting is read over the whole file before the units are
grouped, so a section boundary never changes a unit's reading.
Tests: ``tests/test_instruction_complexity.py``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, TypedDict

from lib.instructions.instruction_placement import (
    DIRECTIVE,
    fence_mask,
    frontmatter_end,
    split_sections,
)
from lib.plain_language import mask_prose, plain, split_sentences

__all__ = [
    "END_MARKS", "RATIO_FIELDS", "ComplexityRatios", "FileComplexity", "InstructionUnit",
    "SectionComplexity", "file_complexity", "ratios", "split_units",
]

END_MARKS: Final = (".", "!", "?")
RATIO_FIELDS: Final = (
    "units", "conditional_units", "conditional_share", "nested_conditions",
    "nested_per_unit", "directive_units", "directive_density",
)

_CONDITION = re.compile(r"\b(?:if|when|unless)\b", re.IGNORECASE)
_ITEM = re.compile(r"^([ \t]*)(?:[-*+]|\d+[.)])\s+(.*)$")
_HEADING = re.compile(r"^#{1,6}\s")
_QUOTE = re.compile(r"^\s*(?:>\s?)+")
_WORD = re.compile(r"\w")
_SEPARATOR = re.compile(r"^\|\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_COMMENT_OPEN = "<!--"
_COMMENT_CLOSE = "-->"
# A code span on one line; a comment opener inside one is text, not a comment.
_SPAN = re.compile(r"(?<!`)(`+)(?!`).+?(?<!`)\1(?!`)")


@dataclass(frozen=True)
class InstructionUnit:
    """One list item, table row or prose sentence."""

    line: int  # 1-based line the unit starts on
    end_line: int  # 1-based, inclusive
    text: str  # plain_language.plain form, whitespace collapsed, code spans keep their backticks
    prose: str  # masked: links read as text, each code span one word
    list_item: bool
    parent: int | None  # index of the enclosing list item in the same split, if any
    conditions: int
    nested: int
    directive: bool


class ComplexityRatios(TypedDict):
    units: int
    conditional_units: int
    conditional_share: float | None
    nested_conditions: int
    nested_per_unit: float | None
    directive_units: int
    directive_density: float | None


class SectionComplexity(TypedDict):
    heading: str
    start_line: int
    end_line: int
    ratios: ComplexityRatios


class FileComplexity(TypedDict):
    ratios: ComplexityRatios
    sections: list[SectionComplexity]


@dataclass
class _Raw:
    line: int
    end_line: int
    text: str
    list_item: bool
    parent: int | None


def _collapse(text: str) -> str:
    return " ".join(text.split())


def _sentences(lines: list[tuple[int, str]]) -> list[_Raw]:
    """The sentences of one paragraph, each with the line it starts on."""
    joined = "\n".join(text for _, text in lines)
    base = plain(joined).strip()
    out: list[_Raw] = []
    cursor = 0
    for sentence in split_sentences(joined, END_MARKS):
        pos = base.find(sentence, cursor)
        pos = cursor if pos < 0 else pos
        cursor = pos + len(sentence)
        first = min(base[:pos].count("\n"), len(lines) - 1)
        last = min(first + sentence.count("\n"), len(lines) - 1)
        out.append(_Raw(lines[first][0], lines[last][0], _collapse(sentence), False, None))
    return out


class _Splitter:
    """One pass over the lines; a paragraph or list item is flushed when it ends."""

    def __init__(self) -> None:
        self.raw: list[_Raw] = []
        self.paragraph: list[tuple[int, str]] = []
        self.item: _Raw | None = None
        self.stack: list[tuple[int, int]] = []  # (indent, index in raw) of open list items
        self.in_comment = False

    def flush(self) -> None:
        if self.paragraph:
            self.raw.extend(_sentences(self.paragraph))
            self.paragraph = []
        self.item = None

    def open_item(self, number: int, indent: int, text: str) -> None:
        self.flush()
        while self.stack and self.stack[-1][0] >= indent:
            self.stack.pop()
        parent = self.stack[-1][1] if self.stack else None
        self.item = _Raw(number, number, text.strip(), True, parent)
        self.stack.append((indent, len(self.raw)))
        self.raw.append(self.item)

    def uncomment(self, line: str) -> str:
        """``line`` without HTML comments, carrying an open comment to the next line."""
        out: list[str] = []
        while line:
            if self.in_comment:
                end = line.find(_COMMENT_CLOSE)
                if end < 0:
                    return "".join(out)
                line, self.in_comment = line[end + len(_COMMENT_CLOSE):], False
                continue
            start = _SPAN.sub(lambda m: " " * len(m.group(0)), line).find(_COMMENT_OPEN)
            if start < 0:
                out.append(line)
                break
            out.append(line[:start])
            line, self.in_comment = line[start + len(_COMMENT_OPEN):], True
        return "".join(out)

    def line(self, number: int, line: str) -> None:
        if self.in_comment or _COMMENT_OPEN in line:
            line = self.uncomment(line)
            if not line.strip():
                return  # a comment-only line ends nothing
        line = _QUOTE.sub("", line)
        stripped = line.strip()
        if not stripped:
            self.flush()
            return
        if _HEADING.match(stripped) or stripped.startswith("|"):
            self.flush()
            self.stack = []
            if not _SEPARATOR.match(stripped):
                if stripped.startswith("|"):
                    self.raw.append(_Raw(number, number, stripped, False, None))
            elif self.raw and self.raw[-1].line == number - 1 and self.raw[-1].text.startswith("|"):
                self.raw.pop()  # the header row above a separator labels columns, it is no rule
            return
        match = _ITEM.match(line)
        if match:
            self.open_item(number, len(match.group(1).expandtabs(4)), match.group(2))
        elif self.item is not None:
            self.item.text = f"{self.item.text} {stripped}"
            self.item.end_line = number
        else:
            if not line[:1].isspace():
                self.stack = []
            self.paragraph.append((number, stripped))


def split_units(text: str) -> list[InstructionUnit]:
    """The instruction units of a Markdown file, in order (see the module docstring)."""
    lines = text.splitlines()
    start = frontmatter_end(lines)
    code = [True] * start + fence_mask(lines[start:])
    splitter = _Splitter()
    for i, (line, in_code) in enumerate(zip(lines, code, strict=True)):
        if in_code:
            splitter.flush()
            continue
        splitter.line(i + 1, line)
    splitter.flush()

    kept = [r for r in splitter.raw if _WORD.search(mask_prose(r.text))]
    index = {id(r): n for n, r in enumerate(kept)}
    units: list[InstructionUnit] = []
    for raw in kept:
        prose = mask_prose(raw.text.strip("| ") if raw.text.startswith("|") else raw.text)
        conditions = len(_CONDITION.findall(prose))
        parent = _kept_parent(splitter.raw, raw, index)
        nested = max(conditions - 1, 0)
        if conditions and _conditional_ancestor(units, parent):
            nested += 1
        units.append(InstructionUnit(
            raw.line, raw.end_line, _collapse(plain(raw.text)), prose, raw.list_item, parent,
            conditions, nested, bool(DIRECTIVE.search(prose)),
        ))
    return units


def _kept_parent(raw: list[_Raw], unit: _Raw, index: dict[int, int]) -> int | None:
    """The nearest enclosing item that is a unit: a dropped level is skipped, not the chain's end."""
    up = unit.parent
    while up is not None and id(raw[up]) not in index:
        up = raw[up].parent
    return index[id(raw[up])] if up is not None else None


def _conditional_ancestor(units: list[InstructionUnit], parent: int | None) -> bool:
    while parent is not None:
        if units[parent].conditions:
            return True
        parent = units[parent].parent
    return False


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def ratios(units: list[InstructionUnit]) -> ComplexityRatios:
    """The complexity reading of ``units``; ``null`` ratios when there are none."""
    total = len(units)
    conditional = sum(1 for u in units if u.conditions)
    nested = sum(u.nested for u in units)
    directive = sum(1 for u in units if u.directive)
    return {
        "units": total,
        "conditional_units": conditional,
        "conditional_share": _share(conditional, total),
        "nested_conditions": nested,
        "nested_per_unit": _share(nested, total),
        "directive_units": directive,
        "directive_density": _share(directive, total),
    }


def file_complexity(text: str) -> FileComplexity:
    """The file's ratios and each heading section's, in order."""
    units = split_units(text)
    sections: list[SectionComplexity] = [
        {
            "heading": section.heading,
            "start_line": section.start,
            "end_line": section.end,
            "ratios": ratios([u for u in units if section.start <= u.line <= section.end]),
        }
        for section in split_sections(text)
    ]
    return {"ratios": ratios(units), "sections": sections}
