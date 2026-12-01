"""lib/instructions/instruction_map.py: one record per instruction file, joining tokens, ratios,
commits, load mode and disclosure breaks for the instruction-file map (#1896, part of #1850)."""
from __future__ import annotations

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import lib.instructions.token_counter as tc
import lib.skill_disclosure as sd
from lib.instructions.instruction_complexity import file_complexity
from lib.instructions.instruction_map import MAP_RATIO_FIELDS, MIXED_FAMILY, scan_instruction_map
from lib.instructions.token_counter import ESTIMATE_FAMILY, count_tokens
from lib.counts_only.content_free import counts_only_scans
from lib.run.run_scope import Scope
from assess_test_support import TOOLKIT_ROOT, quiet_git_maintenance, skip_without_symlinks

SKILL = """---
name: demo
description: Builds the demo report. Use when asked for a demo report.
---
# Demo

Read [the detail](references/detail.md) when the report has charts.

## Steps

- If the input is empty, stop.
  - When a chart is wanted, never draw it by hand.
- Always run the checks.
"""

AGENT = """---
name: helper
description: Checks the demo output.
---
You check the demo output. If a check fails, say which.
"""

ROOT = "# Project\n\n@docs/rules.md\n\nRun the tests before every push.\n"
RULES = "# Rules\n\nNever commit to main. If CI is red, stop.\n"
ALWAYS_RULE = "---\nalwaysApply: true\n---\nUse tabs.\n"
SCOPED_RULE = "---\nglobs: src/**\nalwaysApply: false\n---\nWhen editing src, run lint.\n"

FILES = {
    "CLAUDE.md": ROOT,
    "docs/rules.md": RULES,
    ".claude/skills/demo/SKILL.md": SKILL,
    ".claude/skills/demo/references/detail.md": "# Detail\n\nDraw charts with the plotting script.\n",
    ".claude/agents/helper.md": AGENT,
    ".cursor/rules/always.mdc": ALWAYS_RULE,
    ".cursor/rules/scoped.mdc": SCOPED_RULE,
    "src/app.py": "print('hi')\n",
}

EXPECTED = {
    ".claude/agents/helper.md": ("agent", "on_demand"),
    ".claude/skills/demo/SKILL.md": ("skill", "on_demand"),
    ".claude/skills/demo/references/detail.md": ("reference", "on_demand"),
    ".cursor/rules/always.mdc": ("rule", "always"),
    ".cursor/rules/scoped.mdc": ("rule", "on_demand"),
    "CLAUDE.md": ("instruction", "always"),
    "docs/rules.md": ("instruction", "always"),
}


@pytest.fixture(autouse=True)
def _fresh_ctok_lookup() -> Iterator[None]:
    tc._load_ctok.cache_clear()
    yield
    tc._load_ctok.cache_clear()


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   text=True, encoding="utf-8", errors="replace")


def _write(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    quiet_git_maintenance(root)
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    _write(root, FILES)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    (root / "CLAUDE.md").write_text(ROOT + "Keep the changelog.\n", encoding="utf-8")
    _git(root, "commit", "-q", "-am", "edit")
    return root


def test_each_file_appears_once_with_its_kind_and_load(repo: Path) -> None:
    block = scan_instruction_map(repo)
    paths = [f["path"] for f in block["files"]]
    assert paths == sorted(EXPECTED) and len(paths) == len(set(paths))
    assert {f["path"]: (f["kind"], f["load"]) for f in block["files"]} == EXPECTED
    assert block["available"] is True and block["proxy"] is True


def test_the_skill_and_agent_breaks_match_skill_disclosure(repo: Path) -> None:
    disclosure = {f["path"]: f["breaks"] for f in sd.scan_skill_disclosure(repo)["files"]}
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert set(disclosure) == {".claude/skills/demo/SKILL.md", ".claude/agents/helper.md"}
    for path, breaks in disclosure.items():
        assert files[path]["disclosure_breaks"] == breaks
    assert all(f["disclosure_breaks"] == [] for p, f in files.items() if p not in disclosure)


def test_a_skill_that_breaks_a_rule_carries_the_break(repo: Path) -> None:
    (repo / ".claude/skills/demo/SKILL.md").write_text(
        SKILL.replace("name: demo", "name: Demo_Skill"), encoding="utf-8")
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert files[".claude/skills/demo/SKILL.md"]["disclosure_breaks"] == ["name_format"]


def test_the_ratios_match_the_ratios_module_on_the_same_text(repo: Path) -> None:
    for entry in scan_instruction_map(repo)["files"]:
        expected = file_complexity((repo / entry["path"]).read_text(encoding="utf-8"))
        assert entry["ratios"] == {k: expected["ratios"][k] for k in MAP_RATIO_FIELDS}  # type: ignore[literal-required]
        assert [(s["heading"], s["start_line"]) for s in entry["sections"]] == [
            (s["heading"], s["start_line"]) for s in expected["sections"]]
        for got, want in zip(entry["sections"], expected["sections"]):
            assert got["ratios"] == {k: want["ratios"][k] for k in MAP_RATIO_FIELDS}  # type: ignore[literal-required]
    skill = next(f for f in scan_instruction_map(repo)["files"] if f["kind"] == "skill")
    assert skill["ratios"]["conditional_share"] is not None and skill["ratios"]["nested_conditions"] >= 1


def test_tokens_name_their_counter_and_a_missing_ctok_degrades_only_the_family(
        repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "ctok", None)
    block = scan_instruction_map(repo)
    assert block["available"] is True and block["token_family"] == ESTIMATE_FAMILY
    for entry in block["files"]:
        text = (repo / entry["path"]).read_text(encoding="utf-8")
        assert entry["token_family"] == ESTIMATE_FAMILY
        assert entry["tokens"] == count_tokens(text)["tokens"]


def test_commits_count_the_churn_window(repo: Path) -> None:
    block = scan_instruction_map(repo)
    files = {f["path"]: f for f in block["files"]}
    assert block["churn_window"] is not None
    assert files["CLAUDE.md"]["commits"] == 2 and files["docs/rules.md"]["commits"] == 1


def test_no_git_reads_null_commits_and_no_window(tmp_path: Path) -> None:
    _write(tmp_path, FILES)
    block = scan_instruction_map(tmp_path)
    assert block["churn_window"] is None
    skill = next(f for f in block["files"] if f["kind"] == "skill")
    assert skill["commits"] is None


def test_scope_keeps_the_files_under_it(repo: Path) -> None:
    block = scan_instruction_map(repo, scope=Scope.of(repo, Path(".claude/skills/demo")))
    assert [f["path"] for f in block["files"]] == [
        ".claude/skills/demo/SKILL.md", ".claude/skills/demo/references/detail.md"]


def test_the_configured_excludes_drop_files(repo: Path) -> None:
    block = scan_instruction_map(repo, excludes=({".cursor"}, []))
    assert not [f for f in block["files"] if f["path"].startswith(".cursor/")]
    block = scan_instruction_map(repo, excludes=(set(), ["*.mdc", "detail.md"]))
    paths = [f["path"] for f in block["files"]]
    assert not [p for p in paths if p.endswith(".mdc") or p.endswith("/detail.md")]
    assert ".claude/skills/demo/SKILL.md" in paths


def test_block_family_reads_mixed_when_ctok_fails_on_some_files(
        repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # #1910: the block total must not carry ctok's family when some files were estimated.
    import types
    fake = types.ModuleType("ctok")

    def token_count(text: str, family: str) -> int:
        if "Never commit" in text:
            raise ValueError("unsupported text")
        return len(text.split())

    fake.token_count = token_count  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctok", fake)
    block = scan_instruction_map(repo)
    families = {f["token_family"] for f in block["files"]}
    assert f"{ESTIMATE_FAMILY}:ctok_count_error" in families and len(families) == 2
    assert block["token_family"] == MIXED_FAMILY


def test_block_family_is_the_one_family_when_every_file_agrees(
        repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import types
    fake = types.ModuleType("ctok")
    fake.token_count = lambda text, family: len(text.split())  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctok", fake)
    block = scan_instruction_map(repo)
    assert {f["token_family"] for f in block["files"]} == {block["token_family"]}
    assert block["token_family"].startswith(f"ctok_v{tc.CTOK_FAMILY}:")


def test_no_instruction_file_reads_available_with_an_empty_list(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Readme\n", encoding="utf-8")
    block = scan_instruction_map(tmp_path)
    assert block["available"] is True and block["files"] == []
    assert block["token_family"] == count_tokens("")["family"]


def test_this_repository_lists_every_skill_md_under_skills() -> None:
    files = {f["path"]: f for f in scan_instruction_map(TOOLKIT_ROOT)["files"]}
    skill_mds = sorted(p.relative_to(TOOLKIT_ROOT).as_posix()
                       for p in (TOOLKIT_ROOT / "skills").glob("*/SKILL.md"))
    assert skill_mds and all(files[p]["kind"] == "skill" for p in skill_mds)


def test_counts_only_keeps_every_reading_and_drops_section_headings(repo: Path) -> None:
    block = scan_instruction_map(repo)
    reduced = counts_only_scans({"instruction_map": block})["instruction_map"]
    assert set(reduced) == set(block)
    for got, want in zip(reduced["files"], block["files"]):
        assert set(got) == set(want)
        assert {k: v for k, v in got.items() if k != "sections"} == {
            k: v for k, v in want.items() if k != "sections"}
        assert [set(s) for s in got["sections"]] == [{"start_line", "ratios"} for _ in want["sections"]]
        assert [s["ratios"] for s in got["sections"]] == [s["ratios"] for s in want["sections"]]


def test_a_symlinked_skill_keeps_the_path_skill_disclosure_names(repo: Path) -> None:
    skip_without_symlinks()
    real = repo / "shared" / "linked"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_text(SKILL.replace("name: demo", "name: linked"), encoding="utf-8")
    (real / "references").mkdir()
    (real / "references" / "detail.md").write_text("# Detail\n", encoding="utf-8")
    (repo / ".claude/skills/linked").symlink_to(real, target_is_directory=True)
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "linked skill")
    disclosure = {f["path"] for f in sd.scan_skill_disclosure(repo)["files"]}
    files = {f["path"]: f["kind"] for f in scan_instruction_map(repo)["files"]}
    assert ".claude/skills/linked/SKILL.md" in disclosure
    assert files[".claude/skills/linked/SKILL.md"] == "skill"
    assert files[".claude/skills/linked/references/detail.md"] == "reference"


@pytest.mark.parametrize("folder", [".claude", "shared"])
def test_a_scoped_run_keeps_a_symlinked_skill_where_skill_disclosure_does(repo: Path, folder: str) -> None:
    skip_without_symlinks()
    real = repo / "shared" / "linked"
    real.mkdir(parents=True)
    (real / "SKILL.md").write_text(SKILL.replace("name: demo", "name: linked"), encoding="utf-8")
    (repo / ".claude/skills/linked").symlink_to(real, target_is_directory=True)
    scope = Scope.of(repo, Path(folder))
    disclosure = sorted(f["path"] for f in sd.scan_skill_disclosure(repo, scope=scope)["files"])
    mapped = sorted(f["path"] for f in scan_instruction_map(repo, scope=scope)["files"]
                    if f["kind"] in ("skill", "agent"))
    assert mapped == disclosure


def test_an_untracked_reference_is_left_out(repo: Path) -> None:
    (repo / ".gitignore").write_text("scratch.md\n", encoding="utf-8")
    skill = repo / ".claude/skills/demo/SKILL.md"
    skill.write_text(SKILL + "\nSee [scratch](references/scratch.md).\n", encoding="utf-8")
    (skill.parent / "references" / "scratch.md").write_text("# Scratch\n", encoding="utf-8")
    paths = [f["path"] for f in scan_instruction_map(repo)["files"]]
    assert ".claude/skills/demo/references/scratch.md" not in paths
    assert ".claude/skills/demo/references/detail.md" in paths


def test_only_prose_formats_are_listed(repo: Path) -> None:
    """A schema or data file a skill names under references/ is not an instruction file (#1907)."""
    skill = repo / ".claude/skills/demo/SKILL.md"
    skill.write_text(SKILL + "\nValidate with [the schema](references/out.schema.json) and "
                     "[the terms](references/terms.yaml).\n", encoding="utf-8")
    refs = skill.parent / "references"
    (refs / "out.schema.json").write_text('{"type": "object"}\n', encoding="utf-8")
    (refs / "terms.yaml").write_text("terms: [a, b]\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "schema")
    paths = [f["path"] for f in scan_instruction_map(repo)["files"]]
    assert ".claude/skills/demo/references/out.schema.json" not in paths
    assert ".claude/skills/demo/references/terms.yaml" not in paths
    assert ".claude/skills/demo/references/detail.md" in paths
    assert ".cursor/rules/always.mdc" in paths


def test_a_known_rules_file_without_a_markdown_suffix_stays(repo: Path) -> None:
    (repo / ".cursorrules").write_text("Use tabs.\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "rules")
    assert ".cursorrules" in [f["path"] for f in scan_instruction_map(repo)["files"]]


def _mirror_repo(repo: Path, claude: str, agents: str) -> None:
    (repo / "pkg").mkdir()
    (repo / "pkg" / "AGENTS.md").write_text(agents, encoding="utf-8")
    (repo / "pkg" / "CLAUDE.md").write_text(claude, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "pkg")


def test_a_mirrored_claude_md_is_listed_once_with_the_mirror_noted(repo: Path) -> None:
    body = "# Pkg\n\nRun the pkg tests. If they fail, stop.\n"
    _mirror_repo(repo, "<!-- read by Claude Code -->\n" + body, "<!-- read by Codex -->\n" + body)
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert "pkg/CLAUDE.md" not in files
    assert files["pkg/AGENTS.md"]["mirrors"] == ["pkg/CLAUDE.md"]
    assert all(f["mirrors"] == [] for p, f in files.items() if p != "pkg/AGENTS.md")


def test_a_symlinked_claude_md_is_listed_once_with_the_mirror_noted(repo: Path) -> None:
    skip_without_symlinks()
    (repo / "AGENTS.md").write_text("# Project\n\nRun the tests.\n", encoding="utf-8")
    (repo / "CLAUDE.md").unlink()
    (repo / "CLAUDE.md").symlink_to("AGENTS.md")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "link")
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert "CLAUDE.md" not in files
    assert files["AGENTS.md"]["mirrors"] == ["CLAUDE.md"]
    assert files["AGENTS.md"]["load"] == "always"


def test_a_claude_md_that_differs_from_agents_md_is_listed_apart(repo: Path) -> None:
    _mirror_repo(repo, "# Pkg\n\nRun the pkg tests.\n", "# Pkg\n\nRun the pkg linter.\n")
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert files["pkg/CLAUDE.md"]["mirrors"] == [] and files["pkg/AGENTS.md"]["mirrors"] == []


def test_an_import_without_a_markdown_suffix_stays(repo: Path) -> None:
    """The prose filter is for references; Claude Code loads any file the root imports."""
    (repo / "CLAUDE.md").write_text(ROOT + "@docs/conventions.txt\n", encoding="utf-8")
    (repo / "docs" / "conventions.txt").write_text("Use tabs.\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "import")
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert files["docs/conventions.txt"]["load"] == "always"


def test_a_mirror_entry_loads_always_when_only_the_claude_md_does(
        repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A root AGENTS.md always loads, so the case needs a nested pair whose CLAUDE.md alone
    is in the launch set (stood in here)."""
    import lib.instructions.instruction_map as im
    real = im.claude_code_budget
    monkeypatch.setattr(im, "claude_code_budget", lambda *a, **k: {
        **real(*a, **k), "files": [*real(*a, **k)["files"], "pkg/CLAUDE.md"]})
    body = "# Pkg\n\nRun the pkg tests. If they fail, stop.\n"
    _mirror_repo(repo, body, body)
    files = {f["path"]: f for f in scan_instruction_map(repo)["files"]}
    assert files["pkg/AGENTS.md"]["mirrors"] == ["pkg/CLAUDE.md"]
    assert files["pkg/AGENTS.md"]["load"] == "always"
