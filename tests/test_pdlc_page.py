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


def test_each_gate_card_has_a_details_button_beside_its_toggle() -> None:
    page = _page()
    assert '<button type="button" class="open"></button><button type="button" class="toggle"></button>' in page
    assert "on ? '- Remove' : '+ Add'" in page
    assert "Take this gate out" not in page


def test_the_pace_is_never_called_slow() -> None:
    assert re.search(r"\bslow", _page(), re.IGNORECASE) is None


def test_there_is_one_more_speed_than_there_are_tools() -> None:
    page = _page()
    kinds = re.search(r"const KINDS = \[([^\]]*)\]", page)
    assert kinds
    tools = len(kinds.group(1).split(",")) + 1  # the code gates and backlog refinement
    assert f'id="speed" type="range" min="1" max="{tools + 1}"' in page


def test_nothing_pops_up_by_itself_and_the_closing_words_stay_on_the_page() -> None:
    page = _page()
    for gone in ("showEnd", "Keep running", ">Again<", "setTimeout"):
        assert gone not in page
    assert 'id="reset" class="close">Reset</button>' in page
    note = page.split('<p class="note">', 1)[1].split("</p>", 1)[0]
    assert "Speed is only as safe as what checks it." in note
    assert "A gate shows that a check exists, not that it is good." in note


def test_an_addition_raises_the_speed_and_a_removal_is_flagged() -> None:
    page = _page()
    assert "s.speed = Math.max(s.speed, sustainable(s));" in page
    assert "You kept the pace but removed " in page
    assert "Put it back, or turn the speed down." in page


def test_early_overload_is_observed_without_a_statistic() -> None:
    page = _page()
    line = re.search(r"const MANY = '([^']*)';", page)
    assert line and line.group(1).startswith("Many teams are here now:")
    assert not re.search(r"\d|%|\bmost\b|research|stud(y|ies)", line.group(1), re.IGNORECASE)
