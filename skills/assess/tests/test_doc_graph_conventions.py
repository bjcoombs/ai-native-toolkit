"""Convention-loaded docs are doc-graph entry points, never orphan or unreachable (#1745)."""
from __future__ import annotations

from pathlib import Path

import pytest

from lib.docs.doc_conventions import CONVENTION_LOADED_GLOBS, is_convention_loaded
from lib.docs.doc_graph import build_doc_graph
from lib.report.gap_actions import _reachability_gap


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fixture(root: Path) -> None:
    _write(root, "README.md", "# Widget service\nNo links.")
    _write(root, ".agents/skills/deploy/SKILL.md", "# Deploy\nSee [steps](steps.md).")
    _write(root, ".agents/skills/deploy/steps.md", "1. Build\n2. Ship")
    _write(root, ".github/pull_request_template.md", "## Summary\n")
    _write(root, ".github/old-notes.md", "Notes nobody links.")


def test_convention_loaded_docs_are_not_orphan_or_unreachable(tmp_path: Path) -> None:
    _fixture(tmp_path)
    r = build_doc_graph(tmp_path)
    for path in (".agents/skills/deploy/SKILL.md", ".agents/skills/deploy/steps.md",
                 ".github/pull_request_template.md"):
        assert path not in r.orphans
        assert path not in r.unreachable
    assert ".github/old-notes.md" in r.orphans
    assert ".github/old-notes.md" in r.unreachable
    assert ".agents/skills/deploy/SKILL.md" in r.entry_points
    assert ".github/pull_request_template.md" in r.entry_points


def test_reachability_action_names_no_convention_loaded_doc(tmp_path: Path) -> None:
    # Enough unlinked docs to drop reachability below the action's floor.
    _fixture(tmp_path)
    for name in ("draft-a", "draft-b", "draft-c", "draft-d"):
        _write(tmp_path, f"notes/{name}.md", "Unlinked.")
    block = build_doc_graph(tmp_path).as_dict()
    action = _reachability_gap(block)
    assert action is not None
    assert action["paths"] == [".github/old-notes.md"] + [
        f"notes/draft-{x}.md" for x in "abcd"]


def test_convention_doc_does_not_displace_the_fallback_entry(tmp_path: Path) -> None:
    # No root README: the top-PageRank doc stays an entry beside the template.
    _write(tmp_path, "docs/hub.md", "[a](a.md) [b](b.md) [c](c.md)")
    for name in "abc":
        _write(tmp_path, f"docs/{name}.md", "[hub](hub.md)")
    _write(tmp_path, ".github/pull_request_template.md", "## Summary\n")
    r = build_doc_graph(tmp_path)
    assert set(r.entry_points) == {"docs/hub.md", ".github/pull_request_template.md"}
    assert r.unreachable == []


@pytest.mark.parametrize("rel", [
    ".agents/skills/deploy/SKILL.md",
    ".github/skills/review/SKILL.md",
    "pull_request_template.md",
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
    "PULL_REQUEST_TEMPLATE/bugfix.md",
    ".github/PULL_REQUEST_TEMPLATE/feature.md",
    "docs/PULL_REQUEST_TEMPLATE/chore.md",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/copilot-instructions.md",
])
def test_listed_conventions_match(tmp_path: Path, rel: str) -> None:
    assert is_convention_loaded(tmp_path / rel, tmp_path)


@pytest.mark.parametrize("rel", [
    ".github/old-notes.md",
    ".agents/notes.md",
    ".agents/skills/deploy/steps.md",
    ".agents/skills/deploy/nested/SKILL.md",
    "skills/deploy/SKILL.md",
    "src/pull_request_template.md",
    ".github/ISSUE_TEMPLATE/config.yml",
    ".github/ISSUE_TEMPLATE/nested/bug.md",
    "docs/copilot-instructions.md",
])
def test_other_paths_do_not_match(tmp_path: Path, rel: str) -> None:
    assert not is_convention_loaded(tmp_path / rel, tmp_path)


def test_patterns_are_unique_and_lowercase() -> None:
    # is_convention_loaded lowercases only the path, so a pattern with a capital never matches.
    assert len(CONVENTION_LOADED_GLOBS) == len(set(CONVENTION_LOADED_GLOBS))
    assert all(g == g.lower() for g in CONVENTION_LOADED_GLOBS)
