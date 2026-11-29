"""The prose in the source of the modules that render the top card and the fleet page (#1735).

The page's sentences live in Python string literals and in the JavaScript those literals hold,
so no table names them all, and a rendered sample of the top card prints only some of its line
forms. ``page_lines()`` reads each ``lib/fleet`` module, and ``card_source_lines()`` each module
of ``CARD_SOURCES`` (the top card, its disclosures and the headline), with ``ast``, never
importing or running them. They return every piece of prose keyed ``fleet.<module>.<line>.<column>.<n>``
and ``source.<module>.<line>.<column>.<n>``:

- each string constant and f-string that is not a docstring; a replaced field of an f-string
  reads as the one word ``N``;
- in a literal that holds a script (``(function``), each run of quoted literals (either quote) joined
  by ``+``, read as one string;
- each split at the end of a block tag (``</p>``, ``</li>``, a heading, a cell), with tags removed;
- with leading marks removed, and kept when it holds ``MIN_WORDS`` or more alphabetic words, so
  ids, keys and patterns drop out; a literal that opens a style sheet is left out whole.

The modules ``NOT_PAGES`` names (JSON schema descriptions and command-line help) render no page or
report text and are left out; a new module is read unless it is added there. A sentence a script
assembles around a value is read up to the value, so the length rules can undercount it. Tests:
``tests/test_plain_language.py``.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

__all__ = ["CARD_SOURCES", "MIN_WORDS", "NOT_PAGES", "card_source_lines", "page_lines", "pieces"]

MIN_WORDS = 2  # a short label ("The rubric") still meets the glossary
# Schema descriptions and command-line help: read by tools and by the person typing the command.
NOT_PAGES = re.compile(r"_schema\.py$|^fleet_cli_args\.py$")
# The modules that word the top card, relative to ``lib/``.
CARD_SOURCES = ("top_card.py", "headline_kinds.py", "card_facts.py", "card_refresh.py", "exec_summary.py",
                "scoring/headline.py", "scoring/step_reading.py",
                "scoring/instruction_gaps.py", "model_change.py", "since_last_run.py")
_LIB = Path(__file__).resolve().parent
_FLEET = _LIB / "fleet"
_TAG = re.compile(r"<[^>]*>")
_BLOCK_END = re.compile(r"</(?:p|li|h\d|caption|th|td|summary|button)>")
_LITERAL = r"""(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
_JOINED = re.compile(rf"{_LITERAL}(?:\s*\+\s*{_LITERAL})*")
# A literal, kept whole, or a comment, dropped: a quote inside a comment opens no literal.
_COMMENT = re.compile(rf"({_LITERAL})|(?<![:\\])//[^\n]*|/\*(?s:.*?)\*/")
_WORD = re.compile(r"[A-Za-z'’]+[.,:;!?]?")
_STYLE_SHEET = re.compile(r"\s*(?:<style|:root\{)")  # a literal that opens a style sheet holds no prose


def _strings(tree: ast.Module) -> list[tuple[str, str]]:
    """Each (line.column, text) of a string literal of ``tree`` that is not a docstring."""
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                skip.add(id(first.value))
        elif isinstance(node, ast.JoinedStr):
            skip.update(id(v) for v in node.values)
    out: list[tuple[str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            text = "".join(str(v.value) if isinstance(v, ast.Constant) else "N" for v in node.values)
            out.append((f"{node.lineno}.{node.col_offset}", text))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in skip:
            out.append((f"{node.lineno}.{node.col_offset}", node.value))
    return out


def pieces(text: str) -> list[str]:
    """The prose pieces of one string literal (see the module docstring)."""
    if _STYLE_SHEET.match(text):
        return []
    texts = [text]
    if "(function" in text:
        script = _COMMENT.sub(lambda m: m.group(1) or "", text)
        texts = ["".join(part[1:-1] for part in re.findall(_LITERAL, m.group(0))) for m in _JOINED.finditer(script)]
    out: list[str] = []
    for t in texts:
        for block in _BLOCK_END.split(t):
            # leading marks join a fragment to the value before it ("; change: N")
            piece = " ".join(_TAG.sub(" ", block).replace('\\"', '"').split()).lstrip(";,:. ")
            if sum(1 for w in piece.split() if _WORD.fullmatch(w.replace("*", "").strip("_"))) >= MIN_WORDS:
                out.append(piece)
    return out


def _lines(prefix: str, paths: list[Path]) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in paths:
        for at, text in _strings(ast.parse(path.read_text(encoding="utf-8"))):
            for n, piece in enumerate(pieces(text)):
                key = f"{prefix}.{path.stem}.{at}.{n}"
                assert key not in out, key  # a reused key would drop a piece unread
                out[key] = piece
    return out


def page_lines(folder: Path = _FLEET) -> dict[str, str]:
    """Every piece of fleet page prose, keyed ``fleet.<module>.<line>.<column>.<n>``."""
    return _lines("fleet", [p for p in sorted(folder.glob("*.py")) if not NOT_PAGES.search(p.name)])


def card_source_lines() -> dict[str, str]:
    """Every piece of prose in the ``CARD_SOURCES`` modules, keyed ``source.<module>.<line>.<column>.<n>``."""
    return _lines("source", [_LIB / name for name in CARD_SOURCES])
