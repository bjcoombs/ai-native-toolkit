"""Tests for lib/instructions/instruction_contradictions.py: opposite rules on one subject in
instruction files that load together (#1895, part of #1850)."""
from __future__ import annotations

from pathlib import Path

import pytest

from lib.instructions.instruction_complexity import split_units
from lib.instructions.instruction_contradictions import (
    BACKSTOP,
    MAX_PAIRS,
    scan_instruction_contradictions,
    tag_rule,
)
from lib.instructions.instruction_files import nested_instruction_surface
from lib.skill_disclosure import scan_skill_disclosure


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _scan(root: Path) -> dict[str, object]:
    instruction_files = {"CLAUDE.md": {"present": (root / "CLAUDE.md").is_file()}}
    block = scan_instruction_contradictions(
        root, instruction_files, nested_instruction_surface(root), scan_skill_disclosure(root))
    return dict(block)


def _tag(sentence: str) -> tuple[str, str] | None:
    (unit,) = split_units(sentence)
    rule = tag_rule(unit)
    return None if rule is None else (rule.modality, rule.subject)


# --- tagging ---------------------------------------------------------------------------


@pytest.mark.parametrize(("sentence", "expected"), [
    ("Always run `make check`.", ("MUST", "run `make check`")),
    ("You must run `make check`.", ("MUST", "run `make check`")),
    ("Never run `make check`.", ("MUST NOT", "run `make check`")),
    ("Do not run `make check`.", ("MUST NOT", "run `make check`")),
    ("Don't run `make check`.", ("MUST NOT", "run `make check`")),
    ("You must not run `make check`.", ("MUST NOT", "run `make check`")),
    ("You may run `make check`.", ("MAY", "run `make check`")),
    ("You are allowed to edit `b.toml`, `a.toml`.", ("MAY", "edit `a.toml` `b.toml`")),
    ("- **Always** Run `make lint`.", ("MUST", "run `make lint`")),
    ("Never push to `main`.", ("MUST NOT", "push `main`")),
    ("Always apply `ruff` fixes.", ("MUST", "apply `ruff`")),
])
def test_a_rule_is_tagged_with_its_modality_and_subject(sentence: str, expected: tuple[str, str]) -> None:
    assert _tag(sentence) == expected


@pytest.mark.parametrize("sentence", [
    "Always run the tests.",  # no code span: no subject key
    "Run `make check` first.",  # no modal word
    "Always `make check`.",  # no verb after the modal word
    "Field `x` is optional, a number.",  # an article is no verb
    "The `name` field must be short.",  # be carries no subject: its predicate does
    "If CI is red, never run `make deploy`.",  # a conditional rule is not paired
    "Always run `make check` and never run `make deploy`.",  # two modalities in one unit
    "It is not always safe to run `make check`.",  # a negated modal word
    "You shouldn't always run `make check`.",  # a contraction negates too
    "It doesn't always run `make check`.",
    "You can't always run `make check`.",
    "You cannot always run `make check`.",
    "Never push to `main` directly.",  # a qualified rule is not bare
    "Always push to `main` via a PR.",
    "Use `--admin` once checks pass; you must use `--admin` then.",
    "You must run `make check` first.",
    "You must run `make check` before pushing.",  # a scope phrase narrows the rule
    "Never run `make check` inside a worktree.",
    "Always run `make check` in the release branch.",
    "Never run `make check` while `make lint` runs.",
    "Should you always run `make check`?",  # a question states no rule
    "Run `never` and `always` as given.",  # modal words inside code spans are code
])
def test_a_unit_that_states_no_clear_rule_is_not_tagged(sentence: str) -> None:
    assert _tag(sentence) is None


def test_a_rule_inside_a_fence_is_not_tagged() -> None:
    text = "Intro.\n\n```\nAlways run `make check`.\n```\n"
    assert [tag_rule(u) for u in split_units(text)] == [None]


# --- pairing ---------------------------------------------------------------------------


def test_opposites_in_claude_md_and_an_imported_file_pair_once(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "# Rules\n\n@docs/extra.md\n\n- Always run `make check`.\n")
    _write(tmp_path, "docs/extra.md", "# Extra\n\nNever run `make check`.\n")
    block = _scan(tmp_path)
    assert block["available"] is True
    assert block["backstop"] == BACKSTOP == "doc-contradictions"
    assert block["rules_tagged"] == 2
    assert block["files_considered"] == 2
    (pair,) = block["pairs"]  # type: ignore[misc]
    assert pair["subject"] == "run `make check`"
    assert (pair["a"]["path"], pair["a"]["line"], pair["a"]["modality"]) == ("CLAUDE.md", 5, "MUST")
    assert (pair["b"]["path"], pair["b"]["line"], pair["b"]["modality"]) == ("docs/extra.md", 3, "MUST NOT")
    assert pair["a"]["text"] == "Always run `make check`."
    assert block["pairs_total"] == 1


def test_opposites_in_one_file_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- Always run `make check`.\n- Never run `make check`.\n")
    (pair,) = _scan(tmp_path)["pairs"]  # type: ignore[misc]
    assert (pair["a"]["line"], pair["b"]["line"]) == (1, 2)


def test_may_pairs_with_must_not(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- You may edit `x.lock`.\n- Never edit `x.lock`.\n")
    (pair,) = _scan(tmp_path)["pairs"]  # type: ignore[misc]
    assert {pair["a"]["modality"], pair["b"]["modality"]} == {"MAY", "MUST NOT"}


def test_must_with_may_on_one_subject_does_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- Always run `make check`.\n- You may run `make check`.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 2 and block["pairs"] == []


def test_be_rules_with_different_predicates_do_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- The `name` field must be kebab-case.\n"
           "- The `name` field must not be empty.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 0 and block["pairs"] == []


def test_a_rule_under_a_conditional_item_is_not_tagged(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- When releasing:\n  - Notes:\n    - Always run `make check`.\n"
           "- Never run `make check`.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 1 and block["pairs"] == []


def test_scoped_rules_do_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- You must run `make check` before pushing.\n"
           "- Never run `make check` inside a worktree.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 0 and block["pairs"] == []


@pytest.mark.parametrize(("one", "two"), [
    ("Never push to `main` directly.", "Always push to `main` via a PR."),
    ("You must use `--admin` once checks pass.", "Never use `--admin`."),
    ("You cannot always run `make check`.", "Never run `make check`."),
])
def test_compatible_rules_do_not_pair(tmp_path: Path, one: str, two: str) -> None:
    _write(tmp_path, "CLAUDE.md", f"- {one}\n- {two}\n")
    assert _scan(tmp_path)["pairs"] == []


def test_a_contraction_negated_rule_does_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- You shouldn't always run `make check`.\n- Never run `make check`.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 1 and block["pairs"] == []


def test_rules_with_no_code_span_never_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- Always run the tests.\n- Never run the tests.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 0 and block["pairs"] == []


def test_different_verbs_or_spans_do_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- Always run `make check`.\n- Never edit `make check`.\n"
           "- Never run `make check` `make lint`.\n")
    assert _scan(tmp_path)["pairs"] == []


def _skill(root: Path, name: str, body: str) -> None:
    _write(root, f".claude/skills/{name}/SKILL.md", f"---\nname: {name}\ndescription: Does {name}.\n---\n{body}")


def test_the_same_pair_split_across_two_unrelated_skills_does_not_pair(tmp_path: Path) -> None:
    _skill(tmp_path, "one", "Always run `make check`.\n")
    _skill(tmp_path, "two", "Never run `make check`.\n")
    block = _scan(tmp_path)
    assert block["rules_tagged"] == 2 and block["pairs"] == []


def test_a_skill_and_its_reference_pair(tmp_path: Path) -> None:
    _skill(tmp_path, "one", "Always run `make check`. Read [the detail](references/detail.md).\n")
    _write(tmp_path, ".claude/skills/one/references/detail.md", "# Detail\n\nNever run `make check`.\n")
    (pair,) = _scan(tmp_path)["pairs"]  # type: ignore[misc]
    assert (pair["a"]["path"], pair["b"]["path"]) == (
        ".claude/skills/one/SKILL.md", ".claude/skills/one/references/detail.md")


def test_a_skill_and_the_always_loaded_set_do_not_pair(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "Always run `make check`.\n")
    _skill(tmp_path, "one", "Never run `make check`.\n")
    assert _scan(tmp_path)["pairs"] == []


def test_pairs_are_capped_and_counted(tmp_path: Path) -> None:
    lines = ["- Always run `make check`."] * (MAX_PAIRS + 1) + ["- Never run `make check`."]
    _write(tmp_path, "CLAUDE.md", "\n".join(lines) + "\n")
    block = _scan(tmp_path)
    assert block["pairs_total"] == MAX_PAIRS + 1
    assert len(block["pairs"]) == MAX_PAIRS  # type: ignore[arg-type]


def test_no_instruction_files_reads_zero_not_unavailable(tmp_path: Path) -> None:
    block = _scan(tmp_path)
    assert (block["available"], block["files_considered"], block["rules_tagged"], block["pairs"]) == (
        True, 0, 0, [])


def test_unavailable_input_blocks_still_read_the_root_files(tmp_path: Path) -> None:
    _write(tmp_path, "CLAUDE.md", "- Always run `make check`.\n- Never run `make check`.\n")
    block = scan_instruction_contradictions(
        tmp_path, {"CLAUDE.md": {"present": True}}, {"available": False}, {"available": False})
    assert block["files_considered"] == 1 and len(block["pairs"]) == 1
