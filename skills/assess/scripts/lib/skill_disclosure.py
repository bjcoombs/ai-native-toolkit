"""Progressive disclosure of each skill and agent file: size in tokens, description and references (#1045).

A skill loads its whole ``SKILL.md`` every time it triggers, and an agent loads its whole
definition. Anthropic's skill authoring guidance keeps that cost down: a small body, a
description within its limit, and detail in files referenced one level deep. This module
measures each file the ``instruction_placement`` scan reads (``skill_and_agent_files``: the
skills and agents Claude Code loads, plus manifest-less agents) against that guidance and
lists the rules each file breaks. No model is involved, and nothing here sets a condition;
the condition, its per-skill-unit reading and its advice are the next step (#1045).

The tendency it compensates for is accretion: a skill grows a branch at a time, and every
trigger pays for every branch.

**The rules** (``BREAKS``), each a named constant with its source:

- ``body_lines``: the body (the text after the frontmatter) is over ``SKILL_BODY_MAX_LINES``
  (500) lines.
- ``tokens``: the whole file is over ``SKILL_MAX_TOKENS`` (5000) estimated tokens, the
  ``instruction_placement`` threshold (``LOADED_IN_FULL_MIN_TOKENS``), estimated as the
  always-on grading does (``instruction_budget.CHARS_PER_TOKEN``, 4 characters a token).
- ``name_missing``, ``description_missing``: the frontmatter has no ``name`` or no
  ``description`` (both are required).
- ``description_long``: the description is over ``DESCRIPTION_MAX_CHARS`` (1024) characters.
  A YAML block scalar (``description: >`` or ``|``) is unfolded before it is counted.
- ``reference_missing``: a reference names a file that does not exist.
- ``reference_deep``: a referenced file names a further reference that the file itself does
  not, so the detail sits two levels deep.

The authoring rules (``AUTHORING_BREAKS``, #1894). The first two hold for a skill only
(``SKILL_ONLY_BREAKS``): an agent's name and description follow the sub-agent docs instead.

- ``name_format``: the ``name`` is over ``SKILL_NAME_MAX_CHARS`` (64) characters, holds
  anything outside ``[a-z0-9-]``, or contains a reserved word (``NAME_RESERVED_WORDS``:
  ``anthropic``, ``claude``). A missing name is ``name_missing`` alone.
- ``description_person``: the description, with code spans masked
  (``plain_language.mask_code_spans``) and quoted phrases masked (a TRIGGER clause quotes the
  user: ``'do our docs disagree?'``), has a first-person (``I``, ``I'm``, ``me``, ``my``,
  ``we``, ``our``) or second-person (``you``, ``your``) pronoun. An imperative opening ("Use
  when") is not a break; ``i.e.`` and ``I/O`` are not ``I``.
- ``windows_path``: outside fences, a Markdown link target or a backticked span holds a
  backslash between two path segments (``scripts\\helper.py``). Precision over recall: a
  regex escape (``\\d+``, ``config\\.json``) or a string escape (``line1\\nline2``) is not a
  path, so the run must be a drive path or end in a file extension.
- ``dated_instruction``: outside fences and code spans (the frontmatter included, as for
  ``windows_path``: the description loads with the skill), a sentence pairs ``before``,
  ``after``, ``until`` or ``as of`` with a month and year (``August 2025``) or an ISO date
  (``2025-08-01``). A heading naming "Old patterns" or "Deprecated" and the lines under it,
  down to the next heading of its level or higher, are exempt.

Sources: the 500-line body, the required name and description, the 1024-character
description, references one level deep and the table of contents past about 100 lines are
from https://docs.claude.com/en/docs/agents-and-tools/agent-skills/best-practices; the 5000
tokens from https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview (level 2,
the instructions a skill loads when it triggers). The name format, the third-person
description, forward-slash paths and no time-sensitive instructions (with an "Old patterns"
section for history) are from both pages.

**References, precision over recall.** A reference is a path into the file's own folder whose
first part is ``references/``, outside fenced code: a Markdown link
(``[text](references/x.md)``, resolved against the linking file's folder), a
``${CLAUDE_SKILL_DIR}/references/...`` path, or a bare backticked ``references/...`` path. The
first two name the file's own folder, so a missing target is ``reference_missing``; a bare
backticked path may name another skill's folder (the prose says "the fleet skill's
``references/level.schema.json``"), so it counts only when it resolves. Other links are not references: a link out of
the folder (``../../docs/windows.md``) and a path the skill writes as output
(``./complexity-heatmap.svg``) are not the skill's own detail, and counting them would report
a working skill as broken. A referenced Markdown file is read for its own references one hop
down (depth 2). Each reference records ``resolved``, its ``depth``, its ``lines`` and, past
``REFERENCE_TOC_MIN_LINES`` (100) lines, whether it has a table of contents (``toc``: a
"Contents" heading, or ``TOC_MIN_ANCHORS`` in-page links in its first ``TOC_WINDOW_LINES``
lines). ``toc`` is recorded, not a rule.

Block (``skill_disclosure`` in run-context.json)::

    {"available": True,
     "thresholds": {"body_lines": 500, "tokens": 5000, "description_chars": 1024,
                    "reference_toc_lines": 100},
     "files": [{"path", "kind" (skill | agent), "total_lines", "body_lines", "est_tokens",
                "name_present", "description_present", "description_chars" (int | None),
                "references": [{"target", "resolved", "depth", "lines" (int | None),
                                "toc" (bool | None)}],
                "breaks": [rule, ...]}],
     "files_considered": int, "files_breaking": int}

With ``scope`` (the ``--scope`` folders, #1110, or a skill unit's folder in the unit pass), the files are
the repository's, kept when they sit under it: discovery starts at the repository root, since a
skill folder holds no plugin manifest or ``.claude/`` of its own. ``files`` is sorted by path. A file that cannot be read is left out, so ``files_considered``
counts the files listed. With no skill or agent file the list is empty and
``files_considered`` is 0, which the condition reads as not measured, never as met.

Skill and agent disclosure (#1045), no model. `scan_skill_disclosure(repo_root, scope,
excludes)` reads each file `instruction_placement.skill_and_agent_files` lists and records
`body_lines` (after the frontmatter), `est_tokens` (whole file, `instruction_placement.est_tokens`),
name and description presence, `description_chars` (block scalars unfolded,
`description_text`, the parser's `FmEntry.text`), and its `references` (`find_references`: `references/` paths in Markdown
links or backticks outside fences, one hop down for depth 2; `resolved`, `lines`, `toc` past
100 lines via `has_toc`), and `breaks` from `BREAKS` against `SKILL_BODY_MAX_LINES` (500),
`SKILL_MAX_TOKENS` (5000), `DESCRIPTION_MAX_CHARS` (1024), plus `authoring_breaks` (#1894:
`name_format`, `description_person`, `windows_path`, `dated_instruction`).
Tests: `tests/test_skill_disclosure.py`.
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from pathlib import Path
from typing import TypedDict

from lib.run.run_scope import Scope
from lib.instructions.claude_config import parse_frontmatter
from lib.instructions.instruction_placement import LOADED_IN_FULL_MIN_TOKENS, est_tokens, fence_mask, skill_and_agent_files
from lib.plain_language import mask_code_spans

# --- thresholds (#1045; sources in the module doc) -------------------------------------

SKILL_BODY_MAX_LINES = 500
SKILL_MAX_TOKENS = LOADED_IN_FULL_MIN_TOKENS  # 5000, the Agent Skills overview's level-2 budget
DESCRIPTION_MAX_CHARS = 1024
REFERENCE_TOC_MIN_LINES = 100
# A table of contents: a "Contents" heading, or this many in-page links near the top.
TOC_MIN_ANCHORS = 3
TOC_WINDOW_LINES = 40

SKILL_NAME_MAX_CHARS = 64

AUTHORING_BREAKS = ("name_format", "description_person", "windows_path", "dated_instruction")
BREAKS = ("body_lines", "tokens", "name_missing", "description_missing", "description_long",
          "reference_missing", "reference_deep", *AUTHORING_BREAKS)
# The rules a skill alone is held to: an agent's name and description follow the sub-agent docs.
SKILL_ONLY_BREAKS = ("name_format", "description_person")
REFERENCE_DIR = "references"

_LINK = re.compile(r"\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
_TICKED = re.compile(r"`(\$\{CLAUDE_SKILL_DIR\}/|\./)?(references/[^`\s]+)`")
_TOC_HEADING = re.compile(r"^#{1,6}\s+(?:table of\s+)?contents\b", re.IGNORECASE)
_ANCHOR = re.compile(r"\]\(#[^)]+\)")

# --- the authoring rules (#1894) --------------------------------------------------------

_NAME_FORMAT = re.compile(r"[a-z0-9-]+")
NAME_RESERVED_WORDS = ("anthropic", "claude")
# First and second person. A capital ``I`` alone (``I``, ``I'm``), not ``i.e.`` or ``I/O``.
_PERSON = re.compile(r"(?<![\w/.-])I(?![\w/.-])|(?<![\w'’-])(?i:me|my|we|our|you|your)(?![\w-])")
# A Roman numeral after a numbered noun ("Phase I", "Tier I") is not the pronoun.
_NUMERAL_I = re.compile(r"\b(?:Phase|Tier|Level|Part|Type|Step|Stage|Class|Grade|Chapter|Volume|Section"
                        r"|Appendix|Act|Book|Version|Round|Wave|Category)\s+I(?![\w/.-])")
# A quoted phrase is someone else's words (a TRIGGER clause quotes the user): ``'do our docs
# disagree?'``. An apostrophe followed by a letter (``org's``) stays inside the quote.
_QUOTED = re.compile(r"(?<![\w'])'(?:[^']|'(?=\w))*'(?!\w)|\"[^\"]*\"|“[^”]*”")
_SPAN = re.compile(r"(?<!`)`([^`]+)`(?!`)")
_PATHLIKE = re.compile(r"(?:[A-Za-z]:|[\w.-]+)(?:\\[\w.-]+)+")
_EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]{0,4}$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_EXEMPT_HEADING = re.compile(r"\b(?:old patterns|deprecated)\b", re.IGNORECASE)
_DATE_WORD = re.compile(r"\b(?:before|after|until|as of)\b", re.IGNORECASE)
_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
          r"|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)")
_DATE = re.compile(rf"\b{_MONTH}\.?\s+(?:\d{{1,2}},?\s+)?\d{{4}}\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b")
# A list item or a table row starts its own paragraph, so rows never join into one sentence.
_BLOCK_START = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s|^\s*\|")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


class SkillReference(TypedDict):
    target: str  # the referenced path, relative to the file's folder (POSIX)
    resolved: bool
    depth: int  # 1: named by the file itself; 2: named only by a file it references
    lines: int | None  # None when not resolved
    toc: bool | None  # None at or under REFERENCE_TOC_MIN_LINES, or not resolved


class SkillFile(TypedDict):
    path: str
    kind: str  # skill | agent
    total_lines: int
    body_lines: int
    est_tokens: int
    name_present: bool
    description_present: bool
    description_chars: int | None
    references: list[SkillReference]
    breaks: list[str]


class DisclosureThresholds(TypedDict):
    body_lines: int
    tokens: int
    description_chars: int
    reference_toc_lines: int


class SkillDisclosureBlock(TypedDict):
    """``run-context.json`` ``skill_disclosure`` (see the module doc)."""

    available: bool
    thresholds: DisclosureThresholds
    files: list[SkillFile]
    files_considered: int
    files_breaking: int


# --- frontmatter -----------------------------------------------------------------------


def _frontmatter_end(lines: list[str]) -> int:
    """The index of the first body line: after a closed leading ``---`` block, else 0."""
    if not lines or lines[0].lstrip("﻿").rstrip() != "---":
        return 0
    for i in range(1, len(lines)):
        if lines[i].rstrip() in ("---", "..."):
            return i + 1
    return 0


def description_text(text: str) -> str | None:
    """The frontmatter ``description``, with its continuation lines.

    The parser's whole-scalar reading (``FmEntry.text``, #1544): a block scalar (``>`` folds
    the lines with spaces, ``|`` keeps the line breaks), a plain or quoted value that wraps
    (YAML folds it with spaces) or plain text on the lines below an empty ``description:``.
    Outer quotes and a plain value's trailing ``# comment`` are dropped."""
    fm = parse_frontmatter(text)
    entry = next((e for e in fm.entries if e.key == "description"), None) if fm else None
    return entry.text if entry is not None else None


# --- references ------------------------------------------------------------------------


def _targets(text: str, here: str = ".") -> Iterator[tuple[str, bool]]:
    """The ``references/`` paths ``text`` names outside fenced code, relative to the skill folder.

    A Markdown link resolves against ``here``, the folder of the file that holds it (``.``
    for the skill file itself); a backticked path is written from the skill folder, as
    ``${CLAUDE_SKILL_DIR}`` paths are. Targets outside ``references/`` are not yielded. Each
    comes with ``explicit``: a link or a ``${CLAUDE_SKILL_DIR}/`` path names the file's own
    folder; a bare backticked path may name another skill's (``the fleet skill's
    `references/x.json` ``), so it counts only when it resolves (``find_references``)."""
    lines = text.splitlines()
    for line, fenced in zip(lines, fence_mask(lines)):
        if fenced:
            continue
        for match in _LINK.finditer(line):
            target = match.group(1).split("#", 1)[0]
            if not target or "://" in target or target.startswith(("/", "mailto:", "$")):
                continue
            joined = posixpath.normpath(posixpath.join(here, target))
            if joined.startswith(f"{REFERENCE_DIR}/"):
                yield joined, True
        for match in _TICKED.finditer(line):
            yield posixpath.normpath(match.group(2).split("#", 1)[0]), match.group(1) == "${CLAUDE_SKILL_DIR}/"


def _inside(folder: Path, target: str) -> Path | None:
    path = (folder / target).resolve()
    return path if path.is_relative_to(folder.resolve()) else None


def has_toc(text: str) -> bool:
    """A "Contents" heading anywhere, or ``TOC_MIN_ANCHORS`` in-page links near the top."""
    lines = text.splitlines()
    if any(_TOC_HEADING.match(line) for line in lines):
        return True
    return sum(len(_ANCHOR.findall(line)) for line in lines[:TOC_WINDOW_LINES]) >= TOC_MIN_ANCHORS


def _reference(folder: Path, target: str, depth: int) -> tuple[SkillReference, str | None]:
    path = _inside(folder, target)
    text = None
    if path is not None and path.is_file():
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            text = None
    lines = len(text.splitlines()) if text is not None else None
    toc = has_toc(text) if text is not None and lines is not None and lines > REFERENCE_TOC_MIN_LINES else None
    return SkillReference(target=target, resolved=text is not None, depth=depth, lines=lines, toc=toc), text


def _named(text: str, here: str = ".") -> list[str]:
    """The distinct ``references/`` targets ``text`` names, explicit ones first seen wins."""
    out: dict[str, bool] = {}
    for target, explicit in _targets(text, here):
        out[target] = out.get(target, False) or explicit
    return [t for t in out if out[t]] + [t for t in out if not out[t]]


def find_references(path: Path, text: str) -> list[SkillReference]:
    """The file's references (depth 1) and the further ones its Markdown references name (depth 2).

    A bare backticked path that does not resolve is left out (see ``_targets``)."""
    folder = path.parent
    explicit = {t for t, e in _targets(text) if e}
    out: list[SkillReference] = []
    direct = _named(text)
    seen = set(direct)
    for target in direct:
        ref, body = _reference(folder, target, 1)
        if not ref["resolved"] and target not in explicit:
            continue
        out.append(ref)
        if body is None or not target.endswith(".md"):
            continue
        here = posixpath.dirname(target)
        nested_explicit = {t for t, e in _targets(body, here) if e}
        for nested in _named(body, here):
            if nested in seen:
                continue
            seen.add(nested)
            nested_ref = _reference(folder, nested, 2)[0]
            if nested_ref["resolved"] or nested in nested_explicit:
                out.append(nested_ref)
    out.sort(key=lambda r: (r["depth"], r["target"]))
    return out


# --- the authoring rules (#1894) --------------------------------------------------------


def _frontmatter_value(text: str, key: str) -> str | None:
    fm = parse_frontmatter(text)
    entry = next((e for e in fm.entries if e.key == key), None) if fm else None
    return entry.text if entry is not None else None


def name_breaks_format(name: str) -> bool:
    """Over ``SKILL_NAME_MAX_CHARS``, anything outside ``[a-z0-9-]``, or a reserved word."""
    return (len(name) > SKILL_NAME_MAX_CHARS or not _NAME_FORMAT.fullmatch(name)
            or any(word in name for word in NAME_RESERVED_WORDS))


def description_breaks_person(description: str) -> bool:
    """A first- or second-person pronoun outside code spans and quoted phrases; an imperative
    ("Use when") is fine."""
    text = _NUMERAL_I.sub("numeral", _QUOTED.sub("quote", mask_code_spans(description)))
    return bool(_PERSON.search(text))


def _windows_path(candidate: str) -> bool:
    """A backslash between two path segments: ``scripts\\helper.py``, ``C:\\Users\\x``.

    Precision over recall: a regex escape (``\\d+``, ``config\\.json``) or a string escape
    (``line1\\nline2``, ``foo\\nbar\\nbaz``) is not a path, so a segment after the first is two
    characters or more and does not open with a dot, and the run is a drive path or ends in a
    file extension."""
    for match in _PATHLIKE.finditer(candidate):
        parts = match.group(0).split("\\")
        drive = len(parts[0]) == 2 and parts[0].endswith(":")
        if not (drive or re.search(r"[A-Za-z0-9]", parts[0])):
            continue
        rest = parts[1:]
        if any(len(p) < 2 or p.startswith(".") or not re.search(r"[A-Za-z0-9]", p) for p in rest):
            continue
        if drive or _EXTENSION.search(parts[-1]):
            return True
    return False


def has_windows_path(lines: list[str], fenced: list[bool]) -> bool:
    """A Markdown link target or a backticked span outside fences holds a backslash path.

    ``lines`` is the whole file, frontmatter included: the description loads with the skill."""
    for line, code in zip(lines, fenced):
        if code:
            continue
        targets = [m.group(1) for m in _LINK.finditer(line)] + [m.group(1) for m in _SPAN.finditer(line)]
        if any(_windows_path(t) for t in targets):
            return True
    return False


def _exempt(lines: list[str], fenced: list[bool]) -> list[bool]:
    """True for an "Old patterns" or "Deprecated" heading and every line under it, down to
    the next heading of the same level or higher."""
    out: list[bool] = []
    level: int | None = None
    for line, code in zip(lines, fenced):
        match = None if code else _HEADING.match(line)
        if match is not None:
            depth = len(match.group(1))
            if level is not None and depth <= level:
                level = None
            if level is None and _EXEMPT_HEADING.search(match.group(2)):
                level = depth
        out.append(level is not None)
    return out


def has_dated_instruction(lines: list[str], fenced: list[bool]) -> bool:
    """A sentence outside fences, code spans and an exempt section that pairs ``before``,
    ``after``, ``until`` or ``as of`` with a month and year or an ISO date. ``lines`` is the
    whole file, frontmatter included: the description loads with the skill."""
    exempt = _exempt(lines, fenced)
    paragraphs: list[list[str]] = [[]]
    for line, code, old in zip(lines, fenced, exempt):
        if code or old or not line.strip() or _HEADING.match(line):
            paragraphs.append([])
            continue
        if _BLOCK_START.match(line):
            paragraphs.append([])
        paragraphs[-1].append(line.strip())
    for paragraph in paragraphs:
        for sentence in _SENTENCE_END.split(mask_code_spans(" ".join(paragraph))):
            if _DATE_WORD.search(sentence) and _DATE.search(sentence):
                return True
    return False


def authoring_breaks(kind: str, text: str) -> set[str]:
    """The #1894 rules ``text`` breaks; ``SKILL_ONLY_BREAKS`` only for a skill."""
    lines = text.splitlines()
    fenced = fence_mask(lines)
    out = set()
    if kind == "skill":
        name = _frontmatter_value(text, "name")
        description = description_text(text)
        if name is not None and name.strip() and name_breaks_format(name.strip()):
            out.add("name_format")
        if description is not None and description_breaks_person(description):
            out.add("description_person")
    if has_windows_path(lines, fenced):
        out.add("windows_path")
    if has_dated_instruction(lines, fenced):
        out.add("dated_instruction")
    return out


# --- the scan --------------------------------------------------------------------------


def _breaks(entry: SkillFile, authoring: set[str] | None = None) -> list[str]:
    checks = {
        "body_lines": entry["body_lines"] > SKILL_BODY_MAX_LINES,
        "tokens": entry["est_tokens"] > SKILL_MAX_TOKENS,
        "name_missing": not entry["name_present"],
        "description_missing": not entry["description_present"],
        "description_long": (entry["description_chars"] or 0) > DESCRIPTION_MAX_CHARS,
        "reference_missing": any(not r["resolved"] for r in entry["references"]),
        "reference_deep": any(r["depth"] > 1 for r in entry["references"]),
        **{rule: rule in (authoring or set()) for rule in AUTHORING_BREAKS},
    }
    return [rule for rule in BREAKS if checks[rule]]


def measure(path: Path, rel: str, kind: str, text: str) -> SkillFile:
    """One file's record (see ``SkillFile``)."""
    lines = text.splitlines()
    fm = parse_frontmatter(text)
    keys = {e.key for e in fm.entries} if fm else set()
    description = description_text(text)
    entry = SkillFile(
        path=rel, kind=kind, total_lines=len(lines), body_lines=len(lines) - _frontmatter_end(lines),
        est_tokens=est_tokens(text), name_present="name" in keys,
        description_present=description is not None,
        description_chars=len(description) if description is not None else None,
        references=find_references(path, text), breaks=[])
    entry["breaks"] = _breaks(entry, authoring_breaks(kind, text))
    return entry


def scan_skill_disclosure(
    repo_root: Path, scope: Scope | None = None, excludes: tuple[set[str], list[str]] | None = None,
) -> SkillDisclosureBlock:
    """Build the ``skill_disclosure`` block (see the module doc)."""
    repo = repo_root.resolve()
    files: list[SkillFile] = []
    # The repository's files, then those under the scope: a skill folder holds no plugin
    # manifest or .claude/ of its own, so discovery from the scope would find nothing there.
    for path, kind in skill_and_agent_files(repo, None, excludes):  # excludes already applied
        if scope is not None and not scope.contains(path):
            continue
        rel = path.relative_to(repo)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        files.append(measure(path, rel.as_posix(), kind, text))
    files.sort(key=lambda f: f["path"])
    return SkillDisclosureBlock(
        available=True,
        thresholds=DisclosureThresholds(body_lines=SKILL_BODY_MAX_LINES, tokens=SKILL_MAX_TOKENS,
                                        description_chars=DESCRIPTION_MAX_CHARS,
                                        reference_toc_lines=REFERENCE_TOC_MIN_LINES),
        files=files, files_considered=len(files), files_breaking=sum(bool(f["breaks"]) for f in files))
