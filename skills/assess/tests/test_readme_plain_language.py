"""The README carries no breach of the plain-language rules (#1736).

The linter of ``lib.plain_language`` (#1735) applies the rules file to every piece of prose in
``README.md``: paragraphs, headings, list items, table cells and the ``alt`` and ``title`` text of
its images. Fenced code blocks hold commands, not prose, and are left out.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from lib.plain_language import breaches, rules_path

README = Path(__file__).resolve().parents[3] / "README.md"

_FENCE = re.compile(r"^[ \t]*```.*?^[ \t]*```[ \t]*$", re.M | re.S)
_ATTR = re.compile(r'\b(?:alt|title)="([^"]*)"')
_HTML_BLOCK = re.compile(r"</?(?:table|tr|th|td)\b[^>]*>")
_TAG = re.compile(r"</?[a-z][a-z0-9]*\b[^<>]*>")
_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_CODE_SPAN = re.compile(r"(`[^`]*`)")
_ITEM = re.compile(r"^\s*(?:[-*]|\d+\.|#{1,6})\s+")
_EMPHASIS = re.compile(r"(?<![\w*])[*_](?=\S)|(?<=\S)[*_](?![\w*])")


def _clean(text: str) -> str:
    """``text`` with HTML tags and italic marks removed, outside its code spans."""
    parts = _CODE_SPAN.split(text.replace("**", ""))
    for i in range(0, len(parts), 2):
        parts[i] = _EMPHASIS.sub("", _TAG.sub(" ", parts[i]))
    return " ".join("".join(parts).split())


def prose_blocks(markdown: str) -> list[str]:
    """The pieces of prose in ``markdown``, each read on its own."""
    text = _FENCE.sub("\n", markdown)
    blocks = _ATTR.findall(text)
    text = _HTML_BLOCK.sub("\n\n", _IMAGE.sub(r"\1", text))
    current: list[str] = []
    for line in [*text.splitlines(), ""]:
        line = re.sub(r"^\s*>\s?", "", line)
        table = line.lstrip().startswith("|")
        if not line.strip() or table or _ITEM.match(line):
            blocks.append(" ".join(current))
            current = []
        if table:
            blocks.extend(c for c in re.split(r"(?<!\\)\|", line) if not re.fullmatch(r"[\s:-]*", c))
        elif line.strip():
            current.append(_ITEM.sub("", line).strip())
    blocks.append(" ".join(current))
    return [b for b in (_clean(b) for b in blocks) if b]


def test_the_reader_finds_prose_in_each_form_and_skips_code() -> None:
    page = (
        "# A heading\n\nOne line\nand the next.\n\n> A quote.\n\n- An item\n| A cell | `a|b` |\n|---|---|\n"
        '<td><img alt="An alt text" title="A title"></td>\n\n```bash\nnot prose\n```\n'
    )
    blocks = prose_blocks(page)
    for piece in ("A heading", "One line and the next.", "A quote.", "An item", "A cell",
                  "An alt text", "A title"):
        assert piece in blocks
    assert not any("not prose" in b for b in blocks)


@pytest.mark.toolkit_repo
def test_the_readme_has_no_plain_language_breach() -> None:
    rules: dict[str, Any] = yaml.safe_load(rules_path().read_text(encoding="utf-8"))
    found = [(f["rule"], f["sentence"]) for block in prose_blocks(README.read_text(encoding="utf-8"))
             for f in breaches(block, rules)]
    assert found == []
