"""Calibration of the ``lying_map`` finding (#1754).

A ``parallel-docs-tree`` doc matched to a directory by name alone is a coarse
association, so its staleness row reads confidence ``low`` and the join's
low-confidence guard keeps it out of ``lying_map``. A match to a module file
keeps ``high``. A doc in an older version directory of a versioned docs tree is
a frozen snapshot: it carries ``old_version: true``, leaves ``lying_map`` and
stays in the ``stale_pct`` counts. Fixtures are invented.
"""
from __future__ import annotations

from pathlib import Path

from lib.docs.doc_complexity_join import analyze_doc_complexity_join
from lib.docs.doc_staleness import analyze_doc_staleness
from lib.docs.doc_versions import old_version_docs


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _rows(block: dict) -> dict[str, dict]:
    return {d["path"]: d for d in block["docs"]}


# --- versioned docs trees: which docs are old snapshots ---------------------

def test_every_version_dir_is_old_beside_unversioned_pages() -> None:
    docs = ["docs/server.md", "docs/v1/server.md", "docs/v2/guide/start.md"]
    assert old_version_docs(docs) == {"docs/v1/server.md", "docs/v2/guide/start.md"}


def test_any_unversioned_page_beside_makes_every_version_old() -> None:
    """Intended: a non-index page beside the version directories reads as the
    current docs, so even the highest version is a snapshot. This errs toward a
    missed lying_map, never a false one."""
    docs = ["docs/contributing.md", "docs/v1/api.md", "docs/v2/api.md"]
    assert old_version_docs(docs) == {"docs/v1/api.md", "docs/v2/api.md"}


def test_without_unversioned_pages_the_highest_version_is_current() -> None:
    docs = ["docs/v1/a.md", "docs/v2/a.md", "docs/v10/a.md", "docs/v9/b.md"]
    assert old_version_docs(docs) == {"docs/v1/a.md", "docs/v2/a.md", "docs/v9/b.md"}


def test_an_index_page_alone_does_not_make_the_highest_version_old() -> None:
    docs = ["docs/README.md", "docs/v1/a.md", "docs/v2/a.md"]
    assert old_version_docs(docs) == {"docs/v1/a.md"}


def test_docusaurus_versioned_docs_are_old() -> None:
    docs = ["website/docs/intro.md", "website/versioned_docs/version-1.4/intro.md"]
    assert old_version_docs(docs) == {"website/versioned_docs/version-1.4/intro.md"}


def test_version_dirs_outside_a_docs_tree_are_not_old() -> None:
    docs = ["api/v1/README.md", "api/v2/README.md", "api/README.md"]
    assert old_version_docs(docs) == set()


def test_a_lone_version_dir_is_current() -> None:
    assert old_version_docs(["docs/v3/a.md", "docs/v3/b.md"]) == set()


# --- confidence by match kind -----------------------------------------------

def test_directory_name_match_reads_low_and_file_match_reads_high(tmp_path: Path) -> None:
    _write(tmp_path, "docs/auth.md", "auth")                 # stem -> directory
    _write(tmp_path, "src/auth/a.py", "x")
    _write(tmp_path, "docs/payments/index.md", "payments")   # parent name -> directory
    _write(tmp_path, "src/payments/p.py", "x")
    _write(tmp_path, "docs/models/cohere.md", "cohere")      # stem -> module file
    _write(tmp_path, "pkg/models/cohere.py", "x")
    rows = _rows(analyze_doc_staleness(tmp_path))
    for path in ("docs/auth.md", "docs/payments/index.md", "docs/models/cohere.md"):
        assert rows[path]["subject_method"] == "parallel-docs-tree"
    assert rows["docs/auth.md"]["confidence"] == "low"
    assert rows["docs/payments/index.md"]["confidence"] == "low"
    assert rows["docs/models/cohere.md"]["confidence"] == "high"


def test_old_version_row_is_marked_and_others_are_not(tmp_path: Path) -> None:
    _write(tmp_path, "docs/handler.md", "current")
    _write(tmp_path, "docs/v1/handler.md", "old")
    _write(tmp_path, "server/handler.py", "x")
    rows = _rows(analyze_doc_staleness(tmp_path))
    assert rows["docs/v1/handler.md"]["old_version"] is True
    assert "old_version" not in rows["docs/handler.md"]


# --- the join ---------------------------------------------------------------

def _stale_row(path: str, **extra: object) -> dict:
    return {
        "path": path, "ratio": 8.0, "last_commit_days": 400, "doc_churn_in_window": 0,
        "code_churn_in_window": 8, "subject_code_count": 1,
        "subject_method": "parallel-docs-tree", "subject_roots": ["server/handler.py"],
        "confidence": "high", **extra,
    }


def test_join_leaves_an_old_version_doc_out_of_lying_map() -> None:
    stats = {"ccn": {"p95": 10.0}, "top_complex": [{"path": "server/handler.py", "ccn": 30.0}]}
    staleness = {"available": True, "docs": [
        _stale_row("docs/handler.md"), _stale_row("docs/v1/handler.md", old_version=True)]}
    joined = analyze_doc_complexity_join(stats, staleness, Path("."))
    assert [u["path"] for u in joined["findings"]["lying_maps"]] == ["docs/handler.md"]
    old = next(u for u in joined["docs"] if u["path"] == "docs/v1/handler.md")
    assert old["finding"] is None and old["freshness"] < 0


# --- the issue's fixture, end to end ----------------------------------------

def _issue_repo(repo: Path, commit) -> None:
    """``docs/server.md`` edited five days ago and often, matched to a
    ``server/`` package of 100 files with three commits since; beside it
    ``docs/v1/server.md`` untouched for more than a year. ``docs/handler.md``
    (and its ``v1`` copy) is untouched for more than a year while its single
    subject file ``server/handler.py`` changed many times."""
    for i in range(100):
        _write(repo, f"server/s{i}.py", "v = 0")
    _write(repo, "server/handler.py", "h = 0")
    for rel in ("docs/server.md", "docs/v1/server.md", "docs/handler.md", "docs/v1/handler.md"):
        _write(repo, rel, "map")
    commit("initial", days_ago=500)
    for i in range(30):
        target = "server/handler.py" if i % 2 else f"server/s{i % 5}.py"
        _write(repo, target, f"v = {i + 1}")
        commit(f"server change {i}", days_ago=150 - i * 4)
        if i % 4 == 0:
            _write(repo, "docs/server.md", f"map {i}")
            commit(f"docs: server {i}", days_ago=149 - i * 4)
    _write(repo, "docs/server.md", "map, current")
    commit("docs: server current", days_ago=5)
    for day in (4, 3, 2):
        _write(repo, "server/s1.py", f"v = {100 + day}")
        commit(f"late server change {day}", days_ago=day)


def test_issue_fixture_only_the_frozen_single_file_doc_reads_fix_or_delete(git_repo) -> None:
    repo, commit = git_repo
    _issue_repo(repo, commit)
    staleness = analyze_doc_staleness(repo)
    assert staleness["churn_degenerate"] is False
    rows = _rows(staleness)

    server = rows["docs/server.md"]
    assert server["code_churn_since_doc_change"] == 3
    assert server["ratio"] > 2  # stale by the ratio: confidence alone keeps it out
    assert server["confidence"] == "low"
    assert rows["docs/v1/server.md"]["old_version"] is True
    assert rows["docs/v1/handler.md"]["old_version"] is True
    assert rows["docs/handler.md"]["confidence"] == "high"

    stats = {"ccn": {"p95": 10.0}, "top_complex": [
        {"path": "server/handler.py", "ccn": 30.0}, {"path": "server/s1.py", "ccn": 30.0}]}
    joined = analyze_doc_complexity_join(stats, staleness, repo)
    assert [u["path"] for u in joined["findings"]["lying_maps"]] == ["docs/handler.md"]

    # Old versions leave lying_map only: they still count in stale_pct.
    assert staleness["summary"]["measured_docs"] == 4
    assert staleness["summary"]["stale_docs"] == 4
