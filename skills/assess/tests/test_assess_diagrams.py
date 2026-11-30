"""Tests for the /assess diagrams (issue #942): lib/assess_diagrams.py.

The goldens under ``tests/fixtures/assess_diagrams/`` lock the whole render; the semantic
tests below read the squares back out of the SVG and hold them to the level result.
Regenerate the goldens with ``uv run --locked python tests/assess_diagrams_fixture.py``
from ``skills/assess``.
"""
from __future__ import annotations

import copy
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from assess_core import build_and_publish_run
from assess_diagrams_fixture import FIXTURES, LEVEL, MODEL_ROWS, goldens
from assess_report import render_report
from lib import assess_diagrams as ad
from lib.scoring.level_result_types import LevelResult
from lib.run_context_types_diagrams import AssessDiagram
from lib.scoring.level_tally import run_context_level
from lib.vocabulary import IN_PLACE, banned_hits
from svg_cascade import overridden_text_attributes
from test_decomposition_parity import _build_parity_fixture

SVG_NS = "{http://www.w3.org/2000/svg}"
_TEXT = re.compile(r"<(text|title|desc)\b[^>]*>(.*?)</\1>", re.S)


def _waffle(level: LevelResult = LEVEL) -> str:
    return ad.render_waffle(level, ad._titles(MODEL_ROWS))


def _squares(content: str) -> list[ET.Element]:
    root = ET.fromstring(content.encode("utf-8"))
    return [r for r in root.iter(f"{SVG_NS}rect") if "data-category" in r.attrib]


def _by_file(diagrams: list[AssessDiagram]) -> dict[str, AssessDiagram]:
    return {d["file"]: d for d in diagrams}


def _prose(content: str) -> str:
    return "\n".join(re.sub(r"<[^>]+>", " ", body) for _, body in _TEXT.findall(content))


# --- goldens and determinism ----------------------------------------------------


@pytest.mark.parametrize("name", sorted(goldens()))
def test_render_matches_golden(name: str) -> None:
    assert goldens()[name] == (FIXTURES / name).read_text(encoding="utf-8")


def test_two_renders_are_byte_identical() -> None:
    assert ad.build_diagrams({"level": copy.deepcopy(LEVEL)}, MODEL_ROWS) == \
        ad.build_diagrams({"level": copy.deepcopy(LEVEL)}, MODEL_ROWS)


def test_stylesheet_never_overrides_a_text_attribute() -> None:
    assert overridden_text_attributes(_waffle()) == []


# --- the squares equal the level result -----------------------------------------


def _assert_matches(level: LevelResult, content: str) -> None:
    drawn = [s.attrib["data-category"] for s in _squares(content)]
    assert len(drawn) == len(level["conditions"])
    assert drawn == [ad.category(c) for c in level["conditions"]]
    assert sum(category in ad.COUNTED for category in drawn) == level["tally"]["met"]
    assert drawn.count("not_measured") == level["tally"]["not_measured"]


def test_fixture_squares_match_the_conditions_and_the_tally() -> None:
    _assert_matches(LEVEL, _waffle())


def test_real_level_result_squares_match(tmp_path: Path) -> None:
    ctx = build_and_publish_run(repo_root=_build_parity_fixture(tmp_path / "repo"), run_date="2026-01-01")
    level = run_context_level(ctx)
    written = (tmp_path / "repo" / ".assess" / ad.WAFFLE_FILE).read_text(encoding="utf-8")
    _assert_matches(level, written)
    assert written == _by_file(ad.build_diagrams(ctx))[ad.WAFFLE_FILE]["svg"]


def test_category_reads_state_grade_and_counted() -> None:
    by_id = {c["id"]: ad.category(c) for c in LEVEL["conditions"]}
    assert by_id["layer-5-ci.1"] == "verified"
    assert by_id["layer-0-instructions.2"] == "measured"
    assert by_id["layer-0-instructions.1"] == "listed"  # declared
    assert by_id["layer-5-ci.2"] == "listed"  # config_only
    assert by_id["guardrails.3"] == "listed"  # no producer grade
    assert by_id["review.3"] == "unmet"


def test_declined_has_its_own_colour_and_not_applicable_is_an_outline() -> None:
    squares = {s.attrib["data-category"]: s for s in _squares(_waffle())}
    assert squares["declined"].attrib["class"].split()[0] == "f-ev-declined"
    assert ad.ROLES["ev-declined"] == ad.DECLINED_COLOURS
    assert len(set(ad.ROLES.values())) == len(ad.ROLES)
    outline = squares["not_applicable"]
    assert outline.attrib["class"] == "f-bg s-muted" and "fill" not in outline.attrib


def test_not_measured_is_hatched_with_its_reason_in_the_tooltip_and_key() -> None:
    content = _waffle()
    hatched = [s for s in _squares(content) if s.attrib["data-category"] == "not_measured"]
    assert hatched and all(s.attrib["fill"] == "url(#assess-evidence-waffle-fleet-hatch)" for s in hatched)
    tips = [s.find(f"{SVG_NS}title").text for s in hatched]  # type: ignore[union-attr]
    assert tips[0].endswith("(needs GitHub or GitLab access)")  # type: ignore[union-attr]
    assert "(waits on CI and the agent's local check level 3)" in tips[1]  # type: ignore[operator]
    assert "needs GitHub or GitLab access: 2" in content
    assert "waits on CI and the agent's local check level 3: 1" in content


def test_a_cut_row_label_carries_the_full_title() -> None:
    assert "Guardrails stated in the instructio…<title>Guardrails stated in the instruction files" in _waffle()


# --- captions -------------------------------------------------------------------


def test_text_names_no_layer_number_and_no_banned_word(tmp_path: Path) -> None:
    ctx = build_and_publish_run(repo_root=_build_parity_fixture(tmp_path / "repo"), run_date="2026-01-01")
    real = ad.build_diagrams(ctx)
    texts = {"fixture svg": _prose(_waffle()), "fixture section": goldens()["expected-section.md"],
             "real svg": _prose(_by_file(real)[ad.WAFFLE_FILE]["svg"] or ""),
             "real ladder": _prose(_by_file(real)[ad.LADDER_FILE]["svg"] or ""),
             "fixture ladder": _prose(goldens()["expected-step-ladder.svg"]),
             "real section": ad.diagrams_section(real)}
    for name, content in texts.items():
        assert not re.search(r"\blayer[- ]\d", content, re.I), name
        assert not banned_hits(content), (name, banned_hits(content))


def test_section_opens_with_in_place_and_links_the_file() -> None:
    section = goldens()["expected-section.md"]
    lines = section.split("## Evidence behind the Step")[1].splitlines()
    assert lines[2] == f"{IN_PLACE} 3 counted conditions met (2 verified, 1 measured) and 3 listed from config or a declaration."
    assert "[![Evidence behind the Step](./evidence-waffle.svg)](./evidence-waffle.svg)" in section
    assert ad.waffle_caption() in section


def test_row_label_drops_the_layer_prefix() -> None:
    assert ad.row_label("Layer 0: agent instructions") == "Agent instructions"
    assert ad.row_label("Documentation freshness") == "Documentation freshness"
    assert ad.row_label("Layer 3:") == "Layer 3:"


def test_wrap_keeps_a_long_word_on_its_own_line() -> None:
    assert ad.wrap("a bb ccccc d", 4) == ["a bb", "ccccc", "d"]


# --- not drawn ------------------------------------------------------------------


@pytest.mark.parametrize("ctx, reason", [
    ({}, "the run has no level result"),
    ({"level": {"available": False}}, "the run has no level result"),
    ({"level": {**LEVEL, "conditions": []}}, "the maturity model has no conditions."),
    ({"level": {**LEVEL, "conditions": [{**LEVEL["conditions"][0], "state": "odd"}]}},
     "the renderer raised ValueError."),
])
def test_without_conditions_nothing_is_drawn_and_the_reason_is_said(ctx: dict[str, object], reason: str) -> None:
    diagram = _by_file(ad.build_diagrams(ctx, MODEL_ROWS))[ad.WAFFLE_FILE]
    assert diagram["svg"] is None and reason in (diagram["skipped"] or "")
    section = ad.diagrams_section([diagram])
    assert f"Not drawn: {diagram['skipped']}" in section and "](./" not in section
    assert section.splitlines()[2].startswith(IN_PLACE)


def test_unknown_category_raises() -> None:
    with pytest.raises(ValueError):
        ad.cell(0, 0, "odd")


def test_write_removes_a_stale_file_and_a_symlink(tmp_path: Path) -> None:
    drawn = ad.build_diagrams({"level": LEVEL}, MODEL_ROWS)
    assert ad.write_diagrams(tmp_path, drawn) == [tmp_path / ad.LADDER_FILE, tmp_path / ad.WAFFLE_FILE]
    assert (tmp_path / ad.WAFFLE_FILE).read_bytes() == goldens()["expected-evidence-waffle.svg"].encode("utf-8")
    assert ad.write_diagrams(tmp_path, ad.build_diagrams({}, MODEL_ROWS)) == []
    assert not (tmp_path / ad.WAFFLE_FILE).exists() and not (tmp_path / ad.LADDER_FILE).exists()


@pytest.mark.needs_symlink
def test_write_never_writes_through_a_symlink(tmp_path: Path) -> None:
    target = tmp_path / "elsewhere.svg"
    target.write_text("keep", encoding="utf-8")
    (tmp_path / ad.WAFFLE_FILE).symlink_to(target)
    ad.write_diagrams(tmp_path, ad.build_diagrams({"level": LEVEL}, MODEL_ROWS))
    assert target.read_text(encoding="utf-8") == "keep"
    assert not (tmp_path / ad.WAFFLE_FILE).is_symlink()


def test_report_links_the_waffle_the_run_wrote(tmp_path: Path) -> None:
    repo = _build_parity_fixture(tmp_path / "repo")
    report = render_report(build_and_publish_run(repo_root=repo, run_date="2026-01-01"), "r")
    assert "[![Evidence behind the Step](./evidence-waffle.svg)](./evidence-waffle.svg)" in report
    assert (repo / ".assess" / ad.WAFFLE_FILE).is_file()
    ladder = "[![Where you are on the Steps](./step-ladder.svg)](./step-ladder.svg)"
    assert ladder in report and report.index(ladder) < report.index("./evidence-waffle.svg")
    assert (repo / ".assess" / ad.LADDER_FILE).is_file()


def test_a_path_that_cannot_be_written_is_skipped_not_raised(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / ad.WAFFLE_FILE).mkdir()
    written = ad.write_diagrams(tmp_path, ad.build_diagrams({"level": LEVEL}, MODEL_ROWS))
    assert written == [tmp_path / ad.LADDER_FILE]
    assert f"{ad.WAFFLE_FILE} not written" in capsys.readouterr().err


# --- hazards (#843) and the report's view of the disk ---------------------------


def test_a_hazard_is_never_listed_and_its_key_shows_only_when_used() -> None:
    met = {**LEVEL["conditions"][2], "state": "met", "counted": False, "polarity": "hazard"}
    unmet = {**LEVEL["conditions"][2], "state": "unmet", "counted": False, "polarity": "hazard"}
    assert ad.category(met) == "hazard" and ad.category(unmet) == "hazard_absent"  # type: ignore[arg-type]
    assert "Hazard" not in _waffle()
    level: LevelResult = {**LEVEL, "conditions": [met, unmet, *LEVEL["conditions"][3:]]}  # type: ignore[list-item]
    drawn = _waffle(level)
    assert [s.attrib["data-category"] for s in _squares(drawn)][:2] == ["hazard", "hazard_absent"]
    assert "Hazard present, never counted (1)" in drawn and "Hazard absent, never counted (1)" in drawn
    assert sum(c in ad.COUNTED for c in (ad.category(c) for c in level["conditions"])) == \
        sum(c["state"] == "met" and c["counted"] for c in level["conditions"])


def test_a_drawn_diagram_whose_file_is_not_on_disk_reads_not_drawn(tmp_path: Path) -> None:
    drawn = ad.build_diagrams({"level": LEVEL}, MODEL_ROWS)
    section = ad.diagrams_section(drawn, tmp_path)
    assert f"Not drawn: {ad.NOT_ON_DISK}" in section and "](./" not in section
    assert section.splitlines()[2].startswith(IN_PLACE)
    assert not banned_hits(section)
    ad.write_diagrams(tmp_path, drawn)
    assert ad.diagrams_section(drawn, tmp_path) == ad.diagrams_section(drawn)


def test_the_report_cli_checks_the_artifact_directory(tmp_path: Path) -> None:
    import assess_report
    repo = _build_parity_fixture(tmp_path / "repo")
    build_and_publish_run(repo_root=repo, run_date="2026-01-01")
    (repo / ".assess" / ad.WAFFLE_FILE).unlink()
    assert assess_report.main([str(repo)]) == 0
    report = (repo / ".assess" / "deterministic-report.md").read_text(encoding="utf-8")
    assert f"Not drawn: {ad.NOT_ON_DISK}" in report and "./evidence-waffle.svg" not in report


def test_every_diagram_build_all_draws_gets_the_disk_check(tmp_path: Path) -> None:
    """#943's doc-drift map and review strip, and #940's tag profile strip, go through the same
    ``assess_dir`` check."""
    from assess_diagrams_packages_fixture import SMALL
    from assess_diagrams_review_fixture import CTX
    from assess_diagrams_tags_fixture import TAGS
    from lib.assess_diagrams_review import ALL_FILES, build_all, write_all
    diagrams = build_all({**CTX, "level": {**LEVEL, "tags": TAGS}, "structure": SMALL}, MODEL_ROWS)
    assert {d["file"] for d in diagrams if d["svg"] is not None} == set(ALL_FILES)
    assert ad.diagrams_section(diagrams, tmp_path).count(f"Not drawn: {ad.NOT_ON_DISK}") == len(ALL_FILES)
    write_all(tmp_path, diagrams)
    assert ad.diagrams_section(diagrams, tmp_path) == ad.diagrams_section(diagrams)


# --- level headers and outlined Step gates (#1102) -------------------------------


def test_columns_carry_level_headers_and_the_subtitle_explains_a_square() -> None:
    content = _waffle()
    assert all(f">Level {n}</text>" in content for n in (1, 2, 3, 4))
    assert ">Level 5</text>" not in content
    assert "13 conditions: each row is a practice, each square one of its levels" in content
    assert "<title>Evidence behind the Step</title>" in content


def test_the_step_gate_squares_are_outlined_with_a_key_entry() -> None:
    gates = ["layer-0-instructions.1", "layer-5-ci.1", "layer-6-coverage.1"]
    content = ad.render_waffle(LEVEL, ad._titles(MODEL_ROWS), gates)
    root = ET.fromstring(content.encode("utf-8"))
    outlined = [r.attrib["data-gate"] for r in root.iter(f"{SVG_NS}rect") if "data-gate" in r.attrib]
    assert outlined == ["layer-0-instructions.1", "layer-5-ci.1"]  # the fixture has no coverage row
    assert ad.GATE_KEY in content
    plain = _waffle()
    assert "data-gate=" not in plain and ad.GATE_KEY not in plain


# --- what the border means (#1766) -------------------------------------------------

_GATES = ["layer-0-instructions.2", "layer-5-ci.1"]


def _untagged_fills(content: str) -> int:
    """Legend swatches drawn as a fill state: untagged squares with a paint other than none."""
    root = ET.fromstring(content.encode("utf-8"))
    return sum(1 for r in root.iter(f"{SVG_NS}rect")
               if "data-category" not in r.attrib and r.attrib.get("fill") != "none"
               and "f-" in r.attrib.get("class", "") + r.attrib.get("fill", "f-"))


def test_the_border_is_explained_near_the_top_on_its_own_line() -> None:
    content = ad.render_waffle(LEVEL, ad._titles(MODEL_ROWS), _GATES)
    prose = _prose(content)
    assert "Bordered squares decide your Step." in prose
    words = " ".join(prose.split())
    assert ("A gate holds when its square and every square to its left are met, at any grade, "
            "listed ones too, unless a met hazard blocks it.") in words
    texts = [t for t in ET.fromstring(content.encode("utf-8")).iter(f"{SVG_NS}text")]
    headline = next(t for t in texts if t.text == "Bordered squares decide your Step.")
    first_square = min(float(r.attrib["y"]) for r in _squares(content))
    assert float(headline.attrib["y"]) < first_square  # above the grid, not in the fill key
    plain = _prose(_waffle())
    assert "Bordered" not in plain and "to its left" not in plain


def test_the_border_key_swatch_has_no_fill_state() -> None:
    with_gates = ad.render_waffle(LEVEL, ad._titles(MODEL_ROWS), _GATES)
    assert _untagged_fills(with_gates) == _untagged_fills(_waffle())  # no extra fill swatch
    root = ET.fromstring(with_gates.encode("utf-8"))
    keys = [r for r in root.iter(f"{SVG_NS}rect") if r.attrib.get("data-key") == "gate"]
    assert len(keys) == 1 and keys[0].attrib["fill"] == "none"


def _blocked_level() -> LevelResult:
    level = copy.deepcopy(LEVEL)
    level["next_step"] = {"step": 3, "blockers": [
        {"kind": "gate", "gate": "ci_runs_tests", "condition": "review.3", "state": "met", "polarity": "hazard"},
        {"kind": "gate", "gate": "review", "condition": "layer-7-review.1", "state": "unmet"}]}
    return level


def test_the_bordered_squares_still_blocking_the_next_step_are_marked() -> None:
    from lib.assess_diagrams_ladder import blocking_gate_conditions
    from lib.scoring.level_tally import default_model
    steps = default_model()["steps"]
    level = _blocked_level()
    assert list(blocking_gate_conditions(level, steps)) == ["layer-5-ci.1", "layer-7-review.1"]
    waffle = _by_file(ad.build_diagrams({"level": level}, MODEL_ROWS))[ad.WAFFLE_FILE]["svg"] or ""
    root = ET.fromstring(waffle.encode("utf-8"))
    marks = {r.attrib["data-gate"]: r.attrib.get("data-blocking") for r in root.iter(f"{SVG_NS}rect")
             if "data-gate" in r.attrib}
    assert marks == {"layer-0-instructions.2": None, "layer-5-ci.1": "3"}  # the fixture has no review row
    prose = _prose(waffle)
    assert "Dashed warn border: still blocks Step 3 (1)" in prose
    assert ("Still blocking Step 3: CI and the agent's local check level 1 (a hazard holds it: "
            "Review on merged changes level 3)." in " ".join(prose.split()))
    report = _by_file(ad.build_diagrams({"level": level}, MODEL_ROWS))[ad.WAFFLE_FILE]["caption"]
    assert report in " ".join(prose.split())  # the report caption is the SVG's


def test_the_blocking_border_differs_by_dash_as_well_as_colour() -> None:
    """#1868: a reader who cannot tell the colours apart still sees which squares block; the
    blocking border and its key swatch carry a dash pattern the plain gate border lacks."""
    waffle = _by_file(ad.build_diagrams({"level": _blocked_level()}, MODEL_ROWS))[ad.WAFFLE_FILE]["svg"] or ""
    root = ET.fromstring(waffle.encode("utf-8"))
    borders = [r for r in root.iter(f"{SVG_NS}rect") if "data-gate" in r.attrib or "data-key" in r.attrib]
    blocking = [r for r in borders if "data-blocking" in r.attrib]
    plain = [r for r in borders if "data-blocking" not in r.attrib]
    assert {r.attrib.get("data-gate") for r in blocking} == {"layer-5-ci.1", None}  # the square and its swatch
    assert [r.attrib.get("data-key") for r in blocking if "data-key" in r.attrib] == ["blocking"]
    assert all(r.attrib.get("stroke-dasharray") == ad.BLOCKING_DASH for r in blocking) and ad.BLOCKING_DASH
    assert plain and all("stroke-dasharray" not in r.attrib for r in plain)
    assert "Dashed warn border: still blocks Step 3 (1)" in _prose(waffle)


def test_a_gate_held_left_of_its_square_names_the_level() -> None:
    from lib.assess_diagrams_ladder import blocking_gate_conditions
    from lib.scoring.level_tally import default_model
    level = copy.deepcopy(LEVEL)
    level["next_step"] = {"step": 2, "blockers": [
        {"kind": "gate", "gate": "instructions", "condition": "layer-0-instructions.1", "state": "unmet"}]}
    blocking = blocking_gate_conditions(level, default_model()["steps"])
    caption = ad._caption(level, ad._titles(MODEL_ROWS), ["layer-0-instructions.2"], blocking)
    assert caption.endswith("Still blocking Step 2: Agent instructions level 2 (held at level 1).")


def test_no_blocking_mark_when_no_gate_square_blocks() -> None:
    from lib.assess_diagrams_ladder import blocking_gate_conditions
    level = copy.deepcopy(LEVEL)
    level["next_step"] = None
    assert blocking_gate_conditions(level, []) == {}
    waffle = _by_file(ad.build_diagrams({"level": level}, MODEL_ROWS))[ad.WAFFLE_FILE]["svg"] or ""
    assert "data-blocking" not in waffle and "Dashed warn border" not in waffle and "stroke-dasharray" not in waffle \
        and "Still blocking" not in waffle


def test_the_shipped_model_gates_are_outlined_in_the_report_waffle() -> None:
    from lib.assess_diagrams_ladder import gate_conditions
    from lib.scoring.level_tally import default_model
    steps = default_model()["steps"]
    assert gate_conditions(steps) == ["layer-0-instructions.2", "layer-5-ci.1", "layer-7-review.1", "layer-3-linters.1",
                                      "secrets-guard.1", "layer-6-coverage.1", "layer-7-review.2",
                                      "layer-8-agent-ops.1", "layer-4-architecture.1"]
    waffle = _by_file(ad.build_diagrams({"level": LEVEL}, MODEL_ROWS))[ad.WAFFLE_FILE]["svg"] or ""
    assert waffle.count("data-gate=") == 2


# --- practice pack rows (#1315) -----------------------------------------------------


GLOSSARY_PACK = '''[pack]
name = "company"
version = "2026.11"

[[checks]]
id = "glossary"
title = "glossary"
why = "A practice of the company."
exists = "docs/glossary.md"

[[rows]]
id = "glossary"
title = "Domain glossary"
scope = "team"
aggregation = "min"

  [[rows.levels]]
  level = 1
  truth = ["docs"]
  criteria = [{ signal = "pack.company.glossary", op = "eq", value = true }]
'''


def test_waffle_titles_pack_rows(tmp_path: Path) -> None:
    """A ``--pack`` run labels each pack practice by its title from the layered model, as every
    default practice is, never by its row id (#1315)."""
    import assess_core
    repo = _build_parity_fixture(tmp_path / "repo")
    pack = tmp_path / "company.pack.toml"
    pack.write_text(GLOSSARY_PACK, encoding="utf-8")
    assert assess_core.main([str(repo), "--non-interactive", "--jobs", "1", "--pack", str(pack)]) == 0
    waffle = (repo / ".assess" / ad.WAFFLE_FILE).read_text(encoding="utf-8")
    labels = [text for tag, text in _TEXT.findall(waffle) if tag == "text"]
    assert "Domain glossary" in labels
    assert "glossary" not in labels
