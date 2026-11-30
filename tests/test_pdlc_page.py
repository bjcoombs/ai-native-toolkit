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


def test_who_does_what_has_one_row_per_responsibility_with_one_toggle() -> None:
    page = _page()
    # you on the left, what is handed over on the right; a row's text opens its details and its toggle moves it across
    assert '<div class="col" id="col-you"><h2>You</h2>' in page
    assert '<div class="col" id="col-tools"><h2>Automated checks and AI</h2>' in page
    assert '<button type="button" class="open" data-k="${k}"' in page
    assert '<button type="button" class="toggle" data-k="${k}"' in page
    # "Is it the right change?" stays on your side and never moves
    you = page.split('id="col-you"', 1)[1].split('id="col-tools"', 1)[0]
    assert '<button type="button" id="judge"></button>' in you
    for gone in ("'- Remove'", "'+ Add'", "class=\"duty\"", "Take this gate out"):
        assert gone not in page


def test_ai_is_marked_apart_from_plain_automation() -> None:
    page = _page()
    assert "const AI = ['refine','instr','read'];" in page
    assert '<span class="tag ai">AI</span>' in page
    assert '<span class="tag auto">automated</span>' in page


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


def test_the_home_page_offers_the_toy_by_its_main_question() -> None:
    page = (DOCS / "index.html").read_text(encoding="utf-8")
    header = page.split("<header", 1)[1].split("</header>", 1)[0]
    assert "<h1>" in header
    assert re.search(r'<a [^>]*href="\./pdlc\.html"[^>]*>Feel the problem: play the PDLC toy</a>', header)
    assert "play with the PDLC toy</a>" in page.split("</header>", 1)[1]  # the line lower down stays
    assert "outline:none" not in page.replace(" ", "")


def test_the_work_stacks_at_the_person_and_gates_read_on_or_off() -> None:
    page = _page()
    assert "Everything before you got faster. You didn\\'t" in page
    assert "function station(a, on, held, colour)" in page
    assert "'on' : 'off'" in page


def test_your_face_is_drawn_once_per_state_and_named_for_screen_readers() -> None:
    page = _page()
    assert '<svg id="face" viewBox="0 0 40 40" role="img"' in page
    faces = re.search(r"const FACES = \[(.*?)\n\];", page, re.DOTALL)
    assert faces and len(re.findall(r"name:'", faces.group(1))) == 3
    assert not [c for c in page if ord(c) >= 0x1F000], "the page draws its faces; it holds no emoji"


def test_the_dial_reads_a_month_and_a_live_count_runs_beside_it() -> None:
    page = _page()
    assert "good features shipped a month" in page
    assert "a minute" not in page and "a week</span>" not in page
    assert "const perMonth = s => speedo(s).good / 7 * 4.3;" in page
    assert '<b id="c-shipped">0</b>good shipped' in page


def test_the_pile_at_the_person_changes_only_by_arrivals_and_checks() -> None:
    page = _page()
    # nothing empties the pile at once: adding a gate raises the person's check rate and the pile drains by it
    for gone in ("function shorten", "queue.pop()", "target()"):
        assert gone not in page
    assert "if (queue.length >= Line.HOLD) wave(it);" in page
    assert "while (queue.length && serveT >= f.checkTime){ serveT -= f.checkTime; serve(f); }" in page
    assert "const checked = Math.min(arrive, serve);" in page


def test_checked_work_leaves_at_half_the_line_pace() -> None:
    page = _page()
    assert "const DOWN = .5;" in page
    assert "it.a += (it.waved ? v : v*DOWN)*dt;" in page


def test_only_checked_work_counts_as_good_shipped() -> None:
    page = _page()
    # waved-through work never raises the dial or the live tally; past the speed the person can keep they check
    # no more than at that speed, so turning the speed up cannot raise the dial
    assert "if (it.c.kind === 'ok' && !waved){ got.good++;" in page
    assert "return {good: per * e.checkedGood, escaped: per * e.escaped};" in page
    # a duplicate or finished request built by mistake is closed when it comes back, never shipped as a feature
    assert "if (it.c.kind === 'wrong' && (it.c.req === 'dup' || it.c.req === 'done')){ it.state = 'drop';" in page
    assert "serve = arrive * (total > 1 ? FULL : 1) / total;" in page


def test_wide_screens_open_details_in_place_of_who_does_what_not_over_the_line() -> None:
    page = _page()
    assert ".reading #who{display:none}" in page
    between = page.split('<p id="coach"', 1)[1].split('<section id="who"', 1)[0]
    assert '<div id="sheet" role="dialog" aria-labelledby="sheet-title" hidden></div>' in between


def test_wide_screens_scale_to_fit_the_window_and_redraw_sharp() -> None:
    page = _page()
    assert "Math.min(2.5, Math.max(1, Math.min(innerWidth / 1280, innerHeight / 700)))" in page
    assert "transform:scale(var(--k,1));transform-origin:0 0" in page
    # the drawing is redrawn at the pixel density times the scale, so it never stretches a smaller bitmap
    assert "ctx.setTransform(dpr*zoom,0,0,dpr*zoom,0,0);" in page


def test_speed_and_what_it_ships_sit_in_one_control_block() -> None:
    page = _page()
    block = page.split('<div id="controls">', 1)[1].split('<p id="coach"', 1)[0]
    for part in ('id="dial"', '<b id="c-shipped">0</b>good shipped', 'id="speed" type="range"'):
        assert part in block
    assert page.count('id="speedbox"') == 1


def test_the_line_reads_as_a_sequence_of_actors_with_customers_beside_you() -> None:
    page = _page()
    actors = page.split('<div id="actors">', 1)[1].split('<div id="band"', 1)[0]
    assert '<section id="you" aria-label="You, a gate in the PDLC">' in actors
    assert '<section id="customers" aria-label="Customers, who get what passes you">' in actors
    assert "function lifelines()" in page
    for message in ("'1 request'", "'2 change'", "'3 checks'", "'4 to you'", "'5 shipped'"):
        assert message in page


def test_the_dashboard_holds_every_measure_once_in_three_groups() -> None:
    page = _page()
    block = page.split('<div id="controls">', 1)[1].split('<p id="coach"', 1)[0]
    groups = {"g-flow": ('id="rate"', 'id="c-shipped"', 'id="w-time"'), "g-quality": ('id="c-escaped"', 'id="c-caught"'),
              "g-you": ('id="loadword"', 'id="meter"', 'id="w-count"', 'id="l-you"', 'id="l-without"')}
    for group, ids in groups.items():
        part = block.split(f'id="{group}"', 1)[1].split("</section>", 1)[0]
        for i in ids:
            assert i in part
            assert page.count(i) == 1, f"{i} appears more than once"
    assert "<small>illustration</small>" in block


def test_reset_sits_in_the_dashboard_not_the_page_header() -> None:
    page = _page()
    header = page.split("<header>", 1)[1].split("</header>", 1)[0]
    assert 'id="reset"' not in header
    block = page.split('<div id="controls">', 1)[1].split('<p id="coach"', 1)[0]
    assert '<button type="button" id="reset" class="close">Reset</button>' in block
    assert "min-height:32px;min-width:58px" in page  # big enough to tap
