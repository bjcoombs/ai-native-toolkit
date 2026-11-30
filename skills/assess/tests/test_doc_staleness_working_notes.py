"""The doc drift map sets apart the working notes the doc graph sets apart (#1780).

A directory of release-note fragments is a working-notes tree to the doc graph, which lists
the docs it removes from its headline in ``doc_graph.working_notes_docs``. The staleness scan
drops exactly those docs from ``doc_staleness.docs`` and counts them in
``doc_staleness.association.working_notes_set_apart``, so the graph and the drift section
agree on one doc count. A tree's README, a linked fragment and an ignored subdirectory stay in
both. Fixtures are invented.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from assess_diagrams_review_fixture import DOC_STALENESS
from lib import assess_diagrams_review as rd
from lib.assess_config import WorkingNotesConfig
from lib.counts_only.content_free import counts_only
from lib.docs.doc_staleness import analyze_doc_staleness
from lib.run import core_scans, headless_static
from lib.run.context_blocks import working_notes_docs

FRAGMENTS = [f"changes/{n}.notes.md" for n in (101, 102, 103)]
NO_EXCLUDES: tuple[set[str], list[str]] = (set(), [])


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fixture(root: Path) -> None:
    """A fragment tree the doc graph finds by itself: a README and unlinked fragments."""
    _write(root, "README.md", "# Widget\n\nSee [the guide](docs/guide.md) and "
                              "[the change notes](changes/README.md).\n")
    _write(root, "docs/guide.md", "# Guide\n\nThe `src/widget/core.py` module.\n")
    _write(root, "src/widget/README.md", "# Widget core\n")
    _write(root, "src/widget/core.py", "def run():\n    return 1\n")
    _write(root, "changes/README.md", "# Change notes\n\nOne file per change.\n")
    for rel in FRAGMENTS:
        _write(root, rel, "- An invented release note.\n")


def _git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   encoding="utf-8", errors="replace", env=env)


def _commit(root: Path) -> None:
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")


def _paths(block: dict) -> set[str]:
    return {d["path"] for d in block["docs"]}


def test_set_apart_docs_leave_the_rows_and_are_counted(tmp_path: Path) -> None:
    _fixture(tmp_path)
    whole = analyze_doc_staleness(tmp_path)
    assert set(FRAGMENTS) <= _paths(whole)
    assert whole["association"]["working_notes_set_apart"] == 0

    block = analyze_doc_staleness(tmp_path, working_notes_docs=FRAGMENTS)
    assert not set(FRAGMENTS) & _paths(block)
    assert "changes/README.md" in _paths(block)  # only the listed docs leave
    assert block["association"]["working_notes_set_apart"] == len(FRAGMENTS)
    assert block["association"]["doc_count"] == whole["association"]["doc_count"] - len(FRAGMENTS)


def test_working_notes_docs_reads_the_doc_graph_block() -> None:
    graph = {"available": True, "working_notes_docs": ["changes/1.a.md", "notes/log.md"]}
    assert working_notes_docs(graph) == ["changes/1.a.md", "notes/log.md"]
    assert working_notes_docs({**graph, "available": False}) == []
    assert working_notes_docs({"available": True}) == []  # a block written before the list


def _assert_one_doc_set(graph: dict, staleness: dict) -> None:
    assert graph["working_notes_doc_count"] > 0
    assert not set(graph["working_notes_docs"]) & _paths(staleness)
    assert staleness["association"]["working_notes_set_apart"] == graph["working_notes_doc_count"]
    assert staleness["association"]["doc_count"] == graph["doc_count"]


def test_an_auto_detected_fragment_tree_gives_one_doc_count(tmp_path: Path) -> None:
    """The success criterion, on the tree the doc graph finds with no config: its README and a
    linked fragment stay in both counts, the unlinked fragments leave both."""
    _fixture(tmp_path)
    _write(tmp_path, "docs/guide.md", "# Guide\n\nThe `src/widget/core.py` module; "
                                      "[a linked note](../changes/104.notes.md).\n")
    _write(tmp_path, "changes/104.notes.md", "- A linked invented note.\n")
    _commit(tmp_path)
    graph = core_scans.doc_graph(tmp_path, NO_EXCLUDES, None, WorkingNotesConfig([], []))
    assert sorted(graph["working_notes_docs"]) == FRAGMENTS
    core = core_scans.doc_staleness(tmp_path, graph, NO_EXCLUDES, None)
    _assert_one_doc_set(graph, core)
    assert {"changes/README.md", "changes/104.notes.md"} <= _paths(core)

    headless_graph = headless_static.doc_graph(tmp_path, NO_EXCLUDES)
    _assert_one_doc_set(headless_graph, headless_static.doc_staleness(tmp_path, headless_graph, NO_EXCLUDES))


@pytest.mark.parametrize("config", [
    'working_notes_dirs = ["journal"]\n',
    'working_notes_dirs = ["journal"]\nworking_notes_ignore = ["journal/keep"]\n',
])
def test_a_forced_tree_gives_one_doc_count(tmp_path: Path, config: str) -> None:
    _fixture(tmp_path)
    for rel in ("journal/day-one.md", "journal/day-two.md", "journal/keep/plan.md"):
        _write(tmp_path, rel, "# An invented note\n")
    _write(tmp_path, ".assess/config.toml", config)
    _commit(tmp_path)
    graph = headless_static.doc_graph(tmp_path, NO_EXCLUDES)
    staleness = headless_static.doc_staleness(tmp_path, graph, NO_EXCLUDES)
    _assert_one_doc_set(graph, staleness)
    assert ("journal/keep/plan.md" in _paths(staleness)) == ("ignore" in config)


def test_drift_caption_names_the_notes_set_apart() -> None:
    assert "working note" not in rd.drift_caption(2)
    assert "238 working notes the doc graph sets apart are left out" in rd.drift_caption(2, set_apart=238)
    assert "1 working note the doc graph sets apart is left out" in rd.drift_caption(0, set_apart=1)


def test_the_drift_entry_reads_the_count_and_counts_only_keeps_it() -> None:
    block = {**DOC_STALENESS, "association": {**DOC_STALENESS.get("association", {}),
                                              "working_notes_set_apart": 238}}
    [drift] = [d for d in rd.review_diagrams({"doc_staleness": block}) if d["file"] == rd.DRIFT_FILE]
    assert "238 working notes the doc graph sets apart are left out" in (drift["caption"] or "")
    assert "238 working notes" in (drift["svg"] or "")
    kept = counts_only({"doc_staleness": block})
    assert kept["doc_staleness"]["association"]["working_notes_set_apart"] == 238
    [old] = [d for d in rd.review_diagrams({"doc_staleness": DOC_STALENESS}) if d["file"] == rd.DRIFT_FILE]
    assert "working note" not in (old["caption"] or "")
