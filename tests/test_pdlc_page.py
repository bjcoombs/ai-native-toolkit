"""Keep the PDLC toy on the project site reachable and honest about what it is.

`docs/pdlc.html` is a public, made-up illustration that sits beside pages about
real measurements. Two statements keep it from reading as one: the note that
every number is invented, and the mark on the gates `/assess` does not check.
"""

import re
from pathlib import Path

DOCS = Path(__file__).resolve().parent.parent / "docs"
PAGE = DOCS / "pdlc.html"


def _page() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_the_page_stands_alone() -> None:
    page = _page()
    assert page.startswith("<!doctype html>\n")
    for needed in ('<meta charset="utf-8">', '<meta name="viewport"', '<meta name="description"', "<title>"):
        assert needed in page


def test_the_site_links_the_page_and_the_page_links_back() -> None:
    assert 'href="./pdlc.html"' in (DOCS / "index.html").read_text(encoding="utf-8")
    assert "](./pdlc.html)" in (DOCS / "index.md").read_text(encoding="utf-8")
    assert '<a href="./">' in _page()


def test_the_page_says_it_is_an_illustration() -> None:
    assert "Illustration: every number is made up" in _page()


def test_the_gates_assess_does_not_check_are_marked() -> None:
    page = _page()
    assert "const UNCHECKED = ['refine','asked'];" in page
    assert '<span class="unchecked">not checked by /assess</span>' in page
    # the mark is drawn on the gate and again on the card that explains it
    assert len(re.findall(r"UNCHECKED\.includes\(k\)", page)) == 2
