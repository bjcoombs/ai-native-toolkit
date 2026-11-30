"""lib/skill_disclosure.py: skill and agent size in tokens, descriptions and references (#1045)."""
from __future__ import annotations

from pathlib import Path

import pytest

import lib.skill_disclosure as sd
from lib.run.run_scope import Scope
from assess_test_support import TOOLKIT_ROOT

REPO_ROOT = TOOLKIT_ROOT


def _skill(root: Path, body: str, *, name: str | None = "demo", description: str | None = "Does a thing.",
           frontmatter: str | None = None, folder: str = "demo") -> Path:
    skill = root / ".claude" / "skills" / folder / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    if frontmatter is None:
        keys = ([f"name: {name}"] if name is not None else []) + (
            [f"description: {description}"] if description is not None else [])
        frontmatter = "\n".join(keys)
    skill.write_text(f"---\n{frontmatter}\n---\n{body}", encoding="utf-8")
    return skill


def _ref(skill: Path, name: str, text: str) -> None:
    path = skill.parent / "references" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _one(root: Path) -> sd.SkillFile:
    (entry,) = sd.scan_skill_disclosure(root)["files"]
    return entry


# --- size ------------------------------------------------------------------------------


def test_a_large_skill_breaks_the_token_rule_and_the_same_skill_split_does_not(tmp_path: Path) -> None:
    # The #1045 fixture: 449 lines and about 82 KB, so about 20k tokens.
    big = tmp_path / "big"
    _skill(big, ("x" * 180 + "\n") * 449)
    entry = _one(big)
    assert entry["body_lines"] == 449 and entry["est_tokens"] > 20_000 and entry["breaks"] == ["tokens"]

    split = tmp_path / "split"
    skill = _skill(split, "Read [the detail](references/detail.md) when needed.\n")
    _ref(skill, "detail.md", "# Contents\n" + ("x" * 180 + "\n") * 449)
    entry = _one(split)
    assert entry["breaks"] == [] and entry["est_tokens"] < sd.SKILL_MAX_TOKENS
    (ref,) = entry["references"]
    assert (ref["target"], ref["resolved"], ref["depth"], ref["lines"], ref["toc"]) == (
        "references/detail.md", True, 1, 450, True)


@pytest.mark.parametrize(("lines", "breaks"), [(500, []), (501, ["body_lines"])])
def test_the_body_line_limit_is_500(tmp_path: Path, lines: int, breaks: list[str]) -> None:
    _skill(tmp_path, "x\n" * lines)
    entry = _one(tmp_path)
    assert entry["body_lines"] == lines and entry["total_lines"] == lines + 4 and entry["breaks"] == breaks


# --- the description -------------------------------------------------------------------


@pytest.mark.parametrize(("chars", "breaks"), [(1024, []), (1025, ["description_long"])])
def test_the_description_limit_is_1024_characters(tmp_path: Path, chars: int, breaks: list[str]) -> None:
    _skill(tmp_path, "body\n", description="d" * chars)
    entry = _one(tmp_path)
    assert entry["description_chars"] == chars and entry["breaks"] == breaks


def test_a_folded_block_scalar_is_unfolded_before_it_is_counted(tmp_path: Path) -> None:
    _skill(tmp_path, "body\n", frontmatter="name: demo\ndescription: >\n  " + "\n  ".join(["word"] * 300))
    entry = _one(tmp_path)
    assert entry["description_chars"] == len(" ".join(["word"] * 300)) == 1499
    assert entry["breaks"] == ["description_long"]


@pytest.mark.parametrize(("frontmatter", "expected"), [
    ("name: demo\ndescription: " + "a" * 600 + "\n  " + "b" * 600, "a" * 600 + " " + "b" * 600),
    ('name: demo\ndescription: "' + "a" * 600 + "\n  " + "b" * 600 + '"', "a" * 600 + " " + "b" * 600),
    ("name: demo\ndescription: 'short'", "short"),
    ("name: demo\ndescription: |\n  one\n  two", "one\ntwo"),
    ("description: plain\nname: demo", "plain"),
    ("name: demo\ndescription: foo # note", "foo"),
    ("name: demo\ndescription: foo # note\n  bar # more", "foo bar"),
    ('name: demo\ndescription: "a\n  b" # note', "a b"),
])
def test_a_wrapped_or_quoted_description_is_read_whole(tmp_path: Path, frontmatter: str, expected: str) -> None:
    _skill(tmp_path, "body\n", frontmatter=frontmatter)
    entry = _one(tmp_path)
    assert entry["description_chars"] == len(expected)
    assert ("description_long" in entry["breaks"]) is (len(expected) > sd.DESCRIPTION_MAX_CHARS)
    assert sd.description_text(f"---\n{frontmatter}\n---\nbody\n") == expected


@pytest.mark.parametrize(("name", "description", "breaks"), [
    (None, "d", ["name_missing"]),
    ("demo", None, ["description_missing"]),
    (None, None, ["name_missing", "description_missing"]),
])
def test_name_and_description_are_required(tmp_path: Path, name: str | None, description: str | None,
                                           breaks: list[str]) -> None:
    _skill(tmp_path, "body\n", name=name, description=description)
    entry = _one(tmp_path)
    assert entry["breaks"] == breaks
    assert entry["description_chars"] == (None if description is None else 1)


# --- references ------------------------------------------------------------------------


def test_a_missing_linked_reference_breaks_and_is_named(tmp_path: Path) -> None:
    _skill(tmp_path, "See [missing](references/missing.md).\n")
    entry = _one(tmp_path)
    assert entry["breaks"] == ["reference_missing"]
    assert entry["references"] == [{"target": "references/missing.md", "resolved": False, "depth": 1,
                                    "lines": None, "toc": None}]


def test_a_skill_dir_path_counts_when_missing_and_a_bare_backtick_only_when_it_resolves(tmp_path: Path) -> None:
    skill = _skill(tmp_path, "Read `${CLAUDE_SKILL_DIR}/references/gone.md`.\n"
                             "The fleet skill's `references/level.schema.json` describes it.\n"
                             "Then `references/here.md`.\n")
    _ref(skill, "here.md", "# Here\n")
    entry = _one(tmp_path)
    assert [(r["target"], r["resolved"]) for r in entry["references"]] == [
        ("references/gone.md", False), ("references/here.md", True)]
    assert entry["breaks"] == ["reference_missing"]


def test_links_out_of_the_folder_in_fences_or_to_urls_are_not_references(tmp_path: Path) -> None:
    _skill(tmp_path, "[docs](../../docs/windows.md) [out](./report.svg) [web](https://example.com/references/x.md)\n"
                     "```\n[fenced](references/nope.md)\n```\n[anchor](#section)\n")
    assert _one(tmp_path)["references"] == []


def test_a_reference_named_only_by_another_reference_is_two_levels_deep(tmp_path: Path) -> None:
    skill = _skill(tmp_path, "See [a](references/a.md) and [c](references/c.md).\n")
    _ref(skill, "a.md", "Also [b](b.md), [c](./c.md) and [up](../SKILL.md).\n")
    _ref(skill, "b.md", "# B\n")
    _ref(skill, "c.md", "# C\n")
    entry = _one(tmp_path)
    assert [(r["target"], r["depth"]) for r in entry["references"]] == [
        ("references/a.md", 1), ("references/c.md", 1), ("references/b.md", 2)]
    assert entry["breaks"] == ["reference_deep"]


@pytest.mark.parametrize(("text", "toc"), [
    ("# Title\n" + "line\n" * 100, False),  # 101 lines: past the limit, no table of contents
    ("# Title\n" + "line\n" * 99, None),  # 100 lines: at the limit, not recorded
    ("# Title\n## Table of contents\n" + "line\n" * 120, True),
    ("# Title\n- [A](#a)\n- [B](#b)\n- [C](#c)\n" + "line\n" * 120, True),
    ("# Title\n" + "line\n" * 120, False),
])
def test_a_long_reference_records_whether_it_has_a_table_of_contents(tmp_path: Path, text: str,
                                                                    toc: bool | None) -> None:
    skill = _skill(tmp_path, "[r](references/r.md)\n")
    _ref(skill, "r.md", text)
    (ref,) = _one(tmp_path)["references"]
    assert ref["toc"] == toc


# --- the block -------------------------------------------------------------------------


def test_no_skill_or_agent_reads_zero_files(tmp_path: Path) -> None:
    block = sd.scan_skill_disclosure(tmp_path)
    assert block["available"] is True and (block["files"], block["files_considered"], block["files_breaking"]) == (
        [], 0, 0)
    assert block["thresholds"] == {"body_lines": 500, "tokens": 5000, "description_chars": 1024,
                                   "reference_toc_lines": 100}


def test_an_agent_definition_is_measured_too(tmp_path: Path) -> None:
    agent = tmp_path / "agents" / "helper.md"
    agent.parent.mkdir()
    agent.write_text("---\nname: helper\n---\nDo things.\n", encoding="utf-8")
    (entry,) = sd.scan_skill_disclosure(tmp_path)["files"]
    assert (entry["path"], entry["kind"], entry["breaks"]) == ("agents/helper.md", "agent", ["description_missing"])


def test_excluded_and_out_of_scope_files_are_left_out(tmp_path: Path) -> None:
    _skill(tmp_path, "body\n", folder="one")
    _skill(tmp_path, "body\n", folder="two")
    assert [f["path"] for f in sd.scan_skill_disclosure(tmp_path, excludes=({"two"}, []))["files"]] == [
        ".claude/skills/one/SKILL.md"]
    assert sd.scan_skill_disclosure(tmp_path, scope=Scope.of(tmp_path, Path("elsewhere")))["files"] == []


def test_a_skill_folder_scope_reads_that_skill(tmp_path: Path) -> None:
    # The unit pass scopes a skill unit to its folder, which holds no .claude/ or plugin manifest.
    _skill(tmp_path, "body\n", folder="one")
    _skill(tmp_path, "body\n", folder="two")
    scoped = sd.scan_skill_disclosure(tmp_path, scope=Scope.of(tmp_path, Path(".claude/skills/two")))
    assert [f["path"] for f in scoped["files"]] == [".claude/skills/two/SKILL.md"]


def test_a_plugin_skill_folder_scope_reads_that_skill() -> None:
    scoped = sd.scan_skill_disclosure(REPO_ROOT, scope=Scope.of(REPO_ROOT, Path("skills/repostate")))
    assert [f["path"] for f in scoped["files"]] == ["skills/repostate/SKILL.md"]


def test_this_repository_has_no_missing_reference_and_every_file_has_a_description() -> None:
    # Invariants only: the size and description rules are pinned with fixtures above, so
    # shortening a description here (the fix the signal recommends) never needs a test edit.
    files = sd.scan_skill_disclosure(REPO_ROOT)["files"]
    assert files and not [f["path"] for f in files if "reference_missing" in f["breaks"]]
    assert not [f["path"] for f in files if f["kind"] == "skill" and not f["description_present"]]


def test_a_description_on_the_line_below_its_key_is_read_whole(tmp_path: Path) -> None:
    """#1544: the text below an empty ``description:`` lost its first character."""
    _skill(tmp_path, "body\n", frontmatter="name: demo\ndescription:\n  hello there")
    assert _one(tmp_path)["description_chars"] == len("hello there")


# --- the authoring rules (#1894) -------------------------------------------------------


@pytest.mark.parametrize(("name", "breaks"), [
    ("a" * 64, []),
    ("pdf-tools-2", []),
    ("a" * 65, ["name_format"]),
    ("My_Skill", ["name_format"]),
    ("claude-helper", ["name_format"]),
    ("anthropic-tools", ["name_format"]),
])
def test_the_name_is_short_lowercase_and_free_of_reserved_words(tmp_path: Path, name: str,
                                                                breaks: list[str]) -> None:
    _skill(tmp_path, "body\n", name=name)
    assert _one(tmp_path)["breaks"] == breaks


@pytest.mark.parametrize(("description", "breaks"), [
    ("I can help you process Excel files.", ["description_person"]),
    ("Helps with spreadsheets; we keep your data local.", ["description_person"]),
    ("I'm a helper for PDFs.", ["description_person"]),
    ("Processes Excel files and generates reports.", []),
    ("Use when the user asks for a spreadsheet summary.", []),
    ("Runs `you-get` and `my_tool` on the input.", []),
    ("Checks docs. TRIGGER when the user asks 'do our docs disagree?' or 'is the org's README true?'.", []),
    ("Checks docs. TRIGGER when the user asks 'is it ok?' and your docs drift.", ["description_person"]),
    ("Reads disk I/O, i.e. throughput.", []),
    ("Runs the Phase I checks.", []),
])
def test_the_description_is_written_in_the_third_person(tmp_path: Path, description: str,
                                                        breaks: list[str]) -> None:
    _skill(tmp_path, "body\n", description=description)
    assert _one(tmp_path)["breaks"] == breaks


def test_an_agent_is_never_given_the_name_or_person_rules(tmp_path: Path) -> None:
    agent = tmp_path / "agents" / "helper.md"
    agent.parent.mkdir()
    agent.write_text("---\nname: Claude_Helper\ndescription: I help you review code.\n---\nDo things.\n",
                     encoding="utf-8")
    (entry,) = sd.scan_skill_disclosure(tmp_path)["files"]
    assert entry["kind"] == "agent" and entry["breaks"] == []


@pytest.mark.parametrize(("body", "breaks"), [
    ("Run `scripts\\helper.py` on the file.\n", ["windows_path"]),
    ("Read [the helper](scripts\\helper.py) first.\n", ["windows_path"]),
    ("Edit `C:\\Users\\name\\notes` by hand.\n", ["windows_path"]),
    ("Run `scripts/helper.py` on the file.\n", []),
    ("Match the version with `\\d+` or `\\d+\\.\\d+`.\n", []),
    ("Escape the dot: `config\\.json`, and split on `\\s+`.\n", []),
    ("```\nscripts\\helper.py\n```\n", []),
    ("A plain backslash scripts\\helper.py outside code is prose.\n", []),
    ("Print `line1\\nline2` to split it.\n", []),
    ("Print `printf 'foo\\nbar\\nbaz'` to split it.\n", []),
])
def test_paths_use_forward_slashes(tmp_path: Path, body: str, breaks: list[str]) -> None:
    _skill(tmp_path, body)
    assert _one(tmp_path)["breaks"] == breaks


@pytest.mark.parametrize(("body", "breaks"), [
    ("Before August 2025, use the old API.\n", ["dated_instruction"]),
    ("Use the v1 endpoint until 2025-08-01. Then switch.\n", ["dated_instruction"]),
    ("As of Jan 2026 the flag is on by default.\n", ["dated_instruction"]),
    ("## Old patterns\n\nBefore August 2025, use the old API.\n", []),
    ("## Deprecated\n\n### v1\n\nBefore August 2025, use the old API.\n", []),
    ("## Old patterns\n\nOld.\n\n## Current\n\nBefore August 2025, use the old API.\n", ["dated_instruction"]),
    ("The v2 API shipped in August 2025.\n", []),
    ("Run the checks before you push.\n", []),
    ("- Run the lint after the build\n- v2 shipped 2025-08-01\n", []),
    ("| Step | Note |\n|---|---|\n| lint | after build |\n| v2 | 2025-08-01 |\n", []),
    ("1. Run the lint after the build\n2. v2 shipped 2025-08-01\n", []),
    ("- Use the v1 API until\n  2025-08-01, then v2.\n", ["dated_instruction"]),
    ("```\nBefore August 2025, use the old API.\n```\n", []),
])
def test_no_dated_instructions_outside_an_old_patterns_section(tmp_path: Path, body: str,
                                                               breaks: list[str]) -> None:
    _skill(tmp_path, body)
    assert _one(tmp_path)["breaks"] == breaks


def test_an_agent_is_checked_for_windows_paths_and_dated_instructions(tmp_path: Path) -> None:
    agent = tmp_path / "agents" / "helper.md"
    agent.parent.mkdir()
    agent.write_text("---\nname: helper\ndescription: Reviews code.\n---\n"
                     "Run `scripts\\lint.py`. Before August 2025, use the old API.\n", encoding="utf-8")
    (entry,) = sd.scan_skill_disclosure(tmp_path)["files"]
    assert entry["breaks"] == ["windows_path", "dated_instruction"]


def test_the_frontmatter_is_read_for_dates_and_paths(tmp_path: Path) -> None:
    _skill(tmp_path, "body\n", description="Use the v1 API until 2026-01-01. Runs `scripts\\lint.py`.")
    assert _one(tmp_path)["breaks"] == ["windows_path", "dated_instruction"]
