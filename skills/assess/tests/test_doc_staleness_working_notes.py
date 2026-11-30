"""The doc drift map sets apart the working notes the doc graph sets apart (#1780).

A tree of release-note fragments is a working-notes tree to the doc graph
(``doc_graph.excluded_working_notes_trees``). The staleness scan reads that set,
drops its docs from ``doc_staleness.docs`` and counts them in
``doc_staleness.association.working_notes_set_apart``, so the graph and the
drift section agree on one doc count. Fixtures are invented.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from assess_diagrams_review_fixture import DOC_STALENESS
from lib import assess_diagrams_review as rd
from lib.assess_config import WorkingNotesConfig
from lib.counts_only.content_free import counts_only
from lib.docs.doc_staleness import analyze_doc_staleness
from lib.run import core_scans, headless_static
from lib.run.context_blocks import working_notes_trees

FRAGMENTS = [f"changes/{n}.notes.md" for n in (101, 102, 103)]


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fixture(root: Path) -> None:
    _write(root, "README.md", "# Widget\n\nSee [the guide](docs/guide.md).\n")
    _write(root, "docs/guide.md", "# Guide\n\nThe `src/widget/core.py` module.\n")
    _write(root, "src/widget/README.md", "# Widget core\n")
    _write(root, "src/widget/core.py", "def run():\n    return 1\n")
    for rel in FRAGMENTS:
        _write(root, rel, "- An invented release note.\n")


def _git(root: Path, *args: str) -> None:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                   encoding="utf-8", errors="replace", env=env)


def _paths(block: dict) -> set[str]:
    return {d["path"] for d in block["docs"]}


def test_set_apart_trees_leave_the_rows_and_are_counted(tmp_path: Path) -> None:
    _fixture(tmp_path)
    whole = analyze_doc_staleness(tmp_path)
    assert set(FRAGMENTS) <= _paths(whole)
    assert whole["association"]["working_notes_set_apart"] == 0

    block = analyze_doc_staleness(tmp_path, working_notes_trees=["changes"])
    assert not set(FRAGMENTS) & _paths(block)
    assert block["association"]["working_notes_set_apart"] == len(FRAGMENTS)
    assert block["association"]["doc_count"] == whole["association"]["doc_count"] - len(FRAGMENTS)


def test_a_tree_name_matches_whole_segments_only(tmp_path: Path) -> None:
    _fixture(tmp_path)
    _write(tmp_path, "changeset/notes.md", "# Not a fragment\n")
    block = analyze_doc_staleness(tmp_path, working_notes_trees=["changes"])
    assert "changeset/notes.md" in _paths(block)


def test_working_notes_trees_reads_the_doc_graph_block() -> None:
    graph = {"available": True, "excluded_working_notes_trees": [
        {"path": "changes", "file_count": 3}, {"path": "notes/log", "file_count": 9}]}
    assert working_notes_trees(graph) == ["changes", "notes/log"]
    assert working_notes_trees({"available": False}) == []
    assert working_notes_trees({"available": True}) == []


def test_graph_and_staleness_agree_on_one_doc_count(tmp_path: Path) -> None:
    """The success criterion: one doc count across the graph and the drift section, and
    no fragment in ``doc_staleness.docs``, through both run paths."""
    _fixture(tmp_path)
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-q", "-m", "init")
    notes = WorkingNotesConfig(dirs=["changes"], ignore=[])
    graph = core_scans.doc_graph(tmp_path, (set(), []), None, notes)
    assert graph["working_notes_doc_count"] == len(FRAGMENTS)

    core = core_scans.doc_staleness(tmp_path, graph, (set(), []), None)
    assert not set(FRAGMENTS) & _paths(core)
    assert core["association"]["doc_count"] == graph["doc_count"]
    assert core["association"]["working_notes_set_apart"] == len(FRAGMENTS)

    _write(tmp_path, ".assess/config.toml", 'working_notes_dirs = ["changes"]\n')
    headless_graph = headless_static.doc_graph(tmp_path, (set(), []))
    headless = headless_static.doc_staleness(tmp_path, headless_graph, (set(), []))
    assert not set(FRAGMENTS) & _paths(headless)
    assert headless["association"]["working_notes_set_apart"] == len(FRAGMENTS)


def test_drift_caption_names_the_notes_set_apart() -> None:
    assert "working notes" not in rd.drift_caption(2)
    caption = rd.drift_caption(2, set_apart=238)
    assert "238 working notes the doc graph sets apart are left out" in caption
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
