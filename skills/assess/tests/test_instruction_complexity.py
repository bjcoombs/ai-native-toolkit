"""Tests for lib/instructions/instruction_complexity.py: instruction units and the
complexity ratios per section and per file (#1893, part of #1850)."""
from __future__ import annotations

import pytest

from lib.instructions.instruction_complexity import (
    RATIO_FIELDS,
    InstructionUnit,
    file_complexity,
    ratios,
    split_units,
)

FLAT = """\
# Checklist

- Run the tests.
- Update the changelog.
- Tag the release.
- Push the tag.
"""

THREE_OF_FOUR = """\
# Release

- If the build is red, stop.
- When the tag exists, skip tagging.
- Push unless the branch is protected.
- Write the notes.
"""


def _file(text: str) -> dict[str, object]:
    reading = file_complexity(text)
    return dict(reading["ratios"])


def test_flat_checklist_reads_zero_conditional_share() -> None:
    reading = _file(FLAT)
    assert reading["units"] == 4
    assert reading["conditional_units"] == 0
    assert reading["conditional_share"] == 0
    assert reading["nested_conditions"] == 0


def test_three_of_four_conditional_items_read_three_quarters() -> None:
    reading = _file(THREE_OF_FOUR)
    assert reading["units"] == 4
    assert reading["conditional_units"] == 3
    assert reading["conditional_share"] == 0.75
    assert reading["nested_conditions"] == 0


def test_second_condition_in_one_unit_is_one_nested_condition() -> None:
    (unit,) = split_units("If the build is red, then when the tag exists, delete it.\n")
    assert unit.conditions == 2
    reading = _file("If the build is red, then when the tag exists, delete it.\n")
    assert reading["conditional_units"] == 1
    assert reading["nested_conditions"] == 1
    assert reading["nested_per_unit"] == 1.0


def test_conditional_item_under_conditional_parent_is_one_nested_condition() -> None:
    text = "- If the build is red:\n  - when the cache is stale, clear it.\n  - Rerun the job.\n"
    reading = _file(text)
    assert reading["units"] == 3
    assert reading["conditional_units"] == 2
    assert reading["nested_conditions"] == 1


def test_conditional_item_under_plain_parent_is_not_nested() -> None:
    reading = _file("- Release steps:\n  - If the build is red, stop.\n")
    assert reading["nested_conditions"] == 0


def test_if_inside_a_code_span_counts_nothing() -> None:
    reading = _file("- Run `if [ -f x ]; then make; fi` before pushing.\n")
    assert reading["units"] == 1
    assert reading["conditional_units"] == 0


def test_if_inside_a_fence_counts_nothing() -> None:
    text = "Build first.\n\n```sh\nif true; then\n  echo when unless\nfi\n```\n"
    reading = _file(text)
    assert reading["units"] == 1
    assert reading["conditional_units"] == 0


def test_link_reads_as_its_text() -> None:
    (unit,) = split_units("- See [when to release](docs/if-unless.md).\n")
    assert unit.conditions == 1
    (plain,) = split_units("- See [the guide](docs/if-unless.md).\n")
    assert plain.conditions == 0


def test_frontmatter_is_not_an_instruction() -> None:
    text = "---\nname: x\ndescription: Use when you need it, if ever.\n---\n\n- Run it.\n"
    reading = _file(text)
    assert reading["units"] == 1
    assert reading["conditional_units"] == 0


def test_empty_section_reads_null_ratios() -> None:
    reading = file_complexity("# Empty\n\n# Full\n\n- If red, stop.\n")
    empty, full = reading["sections"]
    assert empty["heading"] == "Empty"
    assert empty["start_line"] == 1
    assert empty["ratios"]["units"] == 0
    for field in ("conditional_share", "nested_per_unit", "directive_density"):
        assert empty["ratios"][field] is None  # type: ignore[literal-required]
    assert full["ratios"]["conditional_share"] == 1.0


def test_file_with_no_units_reads_null_ratios() -> None:
    reading = file_complexity("```\nif x\n```\n")
    assert reading["ratios"]["units"] == 0
    assert reading["ratios"]["conditional_share"] is None
    assert reading["ratios"]["nested_per_unit"] is None
    assert reading["ratios"]["directive_density"] is None
    assert file_complexity("")["sections"] == []


def test_directive_density_uses_the_hard_rules_directive() -> None:
    text = "- Never push to main.\n- Always run lint.\n- Write the notes.\n- Do NOT skip review.\n"
    reading = _file(text)
    assert reading["directive_units"] == 3
    assert reading["directive_density"] == 0.75


def test_directive_inside_a_code_span_is_not_a_directive() -> None:
    (unit,) = split_units("- Run `MUST_PASS=1 make`.\n")
    assert not unit.directive


def test_prose_splits_into_sentences_with_their_lines() -> None:
    text = "# Rules\n\nRun the tests. If they fail,\nstop. Never push red.\n"
    units = split_units(text)
    assert [u.line for u in units] == [3, 3, 4]
    assert [u.list_item for u in units] == [False, False, False]
    assert [u.conditions for u in units] == [0, 1, 0]
    assert [u.directive for u in units] == [False, False, True]


def test_list_item_continuation_lines_join_the_item() -> None:
    units = split_units("- If the build\n  is red, stop. Then rerun.\n- Push.\n")
    assert len(units) == 2
    first = units[0]
    assert isinstance(first, InstructionUnit)
    assert (first.line, first.end_line) == (1, 2)
    assert first.text == "If the build is red, stop. Then rerun."
    assert first.parent is None


def test_unit_keeps_backticked_text_and_masks_prose() -> None:
    (unit,) = split_units("- Always run `make check` when [done](x.md).\n")
    assert "`make check`" in unit.text
    assert "make check" not in unit.prose
    assert "done" in unit.prose


def test_sections_carry_heading_lines_and_ratios() -> None:
    text = "# A\n\n- If x, stop.\n\n# B\n\n- Go.\n- Never wait.\n"
    sections = file_complexity(text)["sections"]
    assert [(s["heading"], s["start_line"], s["end_line"]) for s in sections] == [("A", 1, 4), ("B", 5, 8)]
    assert sections[0]["ratios"]["conditional_share"] == 1.0
    assert sections[1]["ratios"]["directive_density"] == 0.5
    assert set(sections[1]["ratios"]) == set(RATIO_FIELDS)


def test_ratios_of_no_units_are_null() -> None:
    assert ratios([]) == {
        "units": 0, "conditional_units": 0, "conditional_share": None, "nested_conditions": 0,
        "nested_per_unit": None, "directive_units": 0, "directive_density": None,
    }


def test_table_rows_are_units_and_header_and_separator_rows_are_not() -> None:
    text = "| When | Do |\n|------|----|\n| red | stop |\n| green | ship |\n"
    units = split_units(text)
    assert [u.text for u in units] == ["| red | stop |", "| green | ship |"]
    assert [u.conditions for u in units] == [0, 0]
    assert file_complexity(text)["ratios"]["conditional_share"] == 0
    (row,) = split_units("| If red | stop |\n")
    assert row.conditions == 1


@pytest.mark.parametrize("body", [FLAT, THREE_OF_FOUR, (
    "# Deploy\n\nDeploy on Fridays. If the build is red, then when the tag exists, delete it.\n\n"
    "- If staging is down:\n  - when the cache is stale, clear it.\n  - Never retry.\n"
    "- Run `if x` first.\n\n```\nif y\n```\n\n# Notes\n\n| When | Do |\n|---|---|\n| a | b |\n"
)])
def test_doubling_a_body_leaves_every_ratio_unchanged(body: str) -> None:
    once = file_complexity(body)["ratios"]
    twice = file_complexity(body + "\n" + body)["ratios"]
    for field in ("conditional_share", "nested_per_unit", "directive_density"):
        assert once[field] == twice[field], field  # type: ignore[literal-required]
    assert twice["units"] == 2 * once["units"]


def test_blockquote_marker_is_dropped_and_ordered_items_are_items() -> None:
    units = split_units("> If red, stop.\n\n1. When green, ship.\n2) Tag it.\n")
    assert [(u.list_item, u.conditions) for u in units] == [(False, 1), (True, 1), (True, 0)]


def test_unclosed_frontmatter_is_prose() -> None:
    units = split_units("---\nIf red, stop.\n")
    assert [u.conditions for u in units] == [1]


def test_paragraph_after_a_list_ends_the_nesting() -> None:
    units = split_units("- If red:\n\nThen stop.\n\n  - when green, ship.\n")
    assert units[-1].parent is None
    assert units[-1].nested == 0


def test_item_with_no_words_is_no_unit_and_no_parent() -> None:
    units = split_units("- `x`\n- ---\n  - If red, stop.\n")
    assert units[-1].parent is None
    assert [u.text for u in units] == ["`x`", "If red, stop."]


def test_conditional_grandparent_still_nests() -> None:
    text = "- When releasing:\n  - Steps:\n    - if red, stop.\n"
    assert split_units(text)[-1].nested == 1


def test_table_row_opening_with_a_directive_is_a_directive() -> None:
    (row,) = split_units("| Never push to main | always |\n")
    assert row.directive
    assert row.text == "| Never push to main | always |"


def test_html_comments_are_no_units_and_end_no_paragraph() -> None:
    text = "# T\n<!-- chat-skip:start -->\nRun it.\n<!-- chat-skip:end -->\n"
    assert [(u.line, u.text) for u in split_units(text)] == [(3, "Run it.")]
    multi = "Run it <!-- an\nif comment\n--> now. <!-- a --> Stop <!-- b -->here.\n"
    assert [u.text for u in split_units(multi)] == ["Run it now.", "Stop here."]
    assert split_units("<!-- unclosed\nif x\n") == []


def test_every_unit_kind_keeps_text_in_plain_form() -> None:
    text = "See [the docs](./a.md) if **needed**.\n\n- See [the docs](./a.md) `x`.\n\n| [a](b) | c |\n"
    assert [u.text for u in split_units(text)] == [
        "See the docs if needed.", "See the docs `x`.", "| a | c |"]


def test_dropped_middle_item_keeps_the_ancestor_chain() -> None:
    units = split_units("- If red:\n  - ---\n    - when x, stop.\n")
    assert len(units) == 2
    assert units[-1].parent == 0
    assert units[-1].nested == 1


def test_comment_opener_inside_a_code_span_opens_no_comment() -> None:
    units = split_units("Comments open with `<!--`.\n\n- If red, stop.\n")
    assert len(units) == 2
    assert file_complexity("Comments open with `<!--`.\n\n- If red, stop.\n")["ratios"]["conditional_share"] == 0.5


def test_symbol_only_row_is_no_separator_and_keeps_the_row_above() -> None:
    text = "| Feature | Ok |\n|:---|---:|\n| Push to main | never |\n| — | — |\n| Tag | yes |\n"
    assert [u.text for u in split_units(text)] == ["| Push to main | never |", "| Tag | yes |"]
