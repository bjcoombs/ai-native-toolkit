"""Why a hotspot left the top list (#1774).

A previous hotspot whose path git no longer tracks is retired (moved or
deleted), one the run did not score reads "not measured", and only a scored file
that fell out of the ranking graduates. Each test is a run sequence on the real
core in a real git repository, so the index row, the hotspot page and the log
entry are read as written.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from assess_core import build_and_publish_run
from assess_report import render_diff_section
from lib.counts_only.content_free import counts_only, unclassified_strings
from lib.history.git_churn import tracked_files
from lib.report.wiki_writer import hotspot_page_status, slug_for_path

_FIRST, _SECOND, _THIRD = "2026-06-01", "2026-06-08", "2026-06-15"
_MOVED, _NEW_HOME = "src/moved.py", "src/sub/moved.py"
_DELETED, _UNREAD, _FELL, _KEPT = "src/deleted.py", "src/unread.sh", "src/fell.py", "src/kept.py"
_ALL = [_MOVED, _DELETED, _UNREAD, _FELL, _KEPT]


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@example.com", "-c", "user.name=T", *args],
        check=True, capture_output=True, text=True, encoding="utf-8", errors="surrogateescape",
        env=os.environ,
    )


def _commit(repo: Path, message: str) -> None:
    _git(repo, "add", "-A", "--", "src")
    _git(repo, "commit", "-q", "-m", message)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    _git(root, "init", "-q")
    for rel in _ALL:
        name = Path(rel).stem
        (root / rel).write_text(f"def {name}(a):\n    return a  # {name}\n" * 5, encoding="utf-8")
    _commit(root, "seed")
    (root / ".assess").mkdir()
    return root


def _run(repo: Path, day: str, top: list[str], scored: list[str]) -> dict[str, Any]:
    """Rotate the stats sidecar as the treemap does, then run the core."""
    assess = repo / ".assess"
    current = assess / "complexity-stats.json"
    if current.exists():
        (assess / "complexity-stats.prior.json").write_text(
            current.read_text(encoding="utf-8"), encoding="utf-8")
    current.write_text(json.dumps({
        "files_scored": len(scored), "loc": {}, "ccn": {},
        "top_hotspots": [{"path": p, "loc": 10, "ccn": 5, "commits": 1} for p in top],
        "top_complex": [], "top_large": [],
        "files": [{"path": p, "ccn": 5} for p in sorted(scored)],
    }), encoding="utf-8")
    return build_and_publish_run(repo_root=repo, run_date=day)


def _reorganise(repo: Path) -> dict[str, Any]:
    """Rank every file, then move one, delete one, leave one unread and drop one."""
    _run(repo, _FIRST, _ALL, _ALL)
    (repo / "src" / "sub").mkdir()
    _git(repo, "mv", _MOVED, _NEW_HOME)
    _git(repo, "rm", "-q", _DELETED)
    _commit(repo, "reorganise")
    return _run(repo, _SECOND, [_KEPT], [_KEPT, _FELL, _NEW_HOME])


def _row(repo: Path, path: str) -> tuple[str, str]:
    """``(last seen, status)`` of the path's index row."""
    index = (repo / ".assess" / "index.md").read_text(encoding="utf-8")
    cells = next(r for r in index.splitlines() if r.startswith(f"| `{path}` |")).split(" | ")
    return cells[2], cells[3]


def _page(repo: Path, path: str) -> str:
    return (repo / ".assess" / "hotspots" / f"{slug_for_path(path)}.md").read_text(encoding="utf-8")


def _page_meta(repo: Path, path: str) -> tuple[str, str]:
    content = _page(repo, path)
    last = content.split("Last seen: ", 1)[1].split(".", 1)[0]
    return last, hotspot_page_status(content) or ""


def _paths(ctx: dict[str, Any], key: str) -> list[str]:
    return sorted(t["path"] for t in ctx["diff_detail"][key])


_EXPECTED = {
    _MOVED: (_FIRST, f"retired - moved to `{_NEW_HOME}`"),
    _DELETED: (_FIRST, "retired - file deleted"),
    _UNREAD: (_FIRST, "not measured"),
    _FELL: (_SECOND, "graduated"),
}


def test_only_the_scored_file_graduates(repo: Path) -> None:
    ctx = _reorganise(repo)
    assert _paths(ctx, "graduated") == [_FELL]
    assert _paths(ctx, "retired") == [_DELETED, _MOVED]
    assert _paths(ctx, "not_measured") == [_UNREAD]
    assert ctx["diff"]["graduated"] == 1
    assert ctx["diff"]["retired"] == 2
    assert ctx["diff"]["not_measured"] == 1
    moved = {t["path"]: t["moved_to"] for t in ctx["diff_detail"]["retired"]}
    assert moved == {_MOVED: _NEW_HOME, _DELETED: None}
    log = (repo / ".assess" / "log.md").read_text(encoding="utf-8")
    entry = log.split(f"## {_SECOND}", 1)[1]
    assert "**Hotspot transitions:** 1 graduated," in entry
    assert "2 retired, 1 not measured" in entry


@pytest.mark.parametrize("path", sorted(_EXPECTED))
def test_index_row_and_page_agree(repo: Path, path: str) -> None:
    _reorganise(repo)
    assert _row(repo, path) == _EXPECTED[path]
    assert _page_meta(repo, path) == _EXPECTED[path]
    # A later run that no longer diffs the path carries the same row.
    _run(repo, _THIRD, [_KEPT], [_KEPT, _FELL, _NEW_HOME])
    assert _row(repo, path) == _EXPECTED[path]
    assert _page_meta(repo, path) == _EXPECTED[path]


def test_moved_page_names_the_new_path(repo: Path) -> None:
    ctx = _reorganise(repo)
    assert f"`{_NEW_HOME}`" in _page(repo, _MOVED).split("**Retired:**", 1)[1].splitlines()[0]
    assert sorted(ctx["pruned_hotspots"]) == [_DELETED, _MOVED]


def test_not_measured_file_graduates_once_scored(repo: Path) -> None:
    _reorganise(repo)
    ctx = _run(repo, _THIRD, [_KEPT], [_KEPT, _UNREAD])
    assert _paths(ctx, "graduated") == [_UNREAD]
    assert _row(repo, _UNREAD) == (_THIRD, "graduated")
    assert _page_meta(repo, _UNREAD) == (_THIRD, "graduated")
    assert "**Not measured:**" not in _page(repo, _UNREAD)


def test_not_measured_file_ranked_again_reads_new(repo: Path) -> None:
    """Deliberate: it re-enters as `new`, keeping its first-flagged date."""
    _reorganise(repo)
    ctx = _run(repo, _THIRD, [_UNREAD, _KEPT], [_UNREAD, _KEPT])
    assert _paths(ctx, "new") == [_UNREAD]
    assert _paths(ctx, "not_measured") == []
    assert _row(repo, _UNREAD) == (_THIRD, "new")
    index = (repo / ".assess" / "index.md").read_text(encoding="utf-8")
    assert f"| `{_UNREAD}` | {_FIRST} |" in index


def test_not_measured_file_graduates_without_a_prior_sidecar(repo: Path) -> None:
    _reorganise(repo)
    (repo / ".assess" / "complexity-stats.json").unlink()
    (repo / ".assess" / "complexity-stats.prior.json").unlink()
    ctx = _run(repo, _THIRD, [_KEPT], [_KEPT, _UNREAD])
    assert _paths(ctx, "graduated") == [_UNREAD]


@pytest.mark.parametrize("path", [_DELETED, _MOVED, _UNREAD])
def test_unscored_departure_keeps_the_last_ranked_metrics(repo: Path, path: str) -> None:
    _reorganise(repo)
    index = (repo / ".assess" / "index.md").read_text(encoding="utf-8")
    row = next(r for r in index.splitlines() if r.startswith(f"| `{path}` |"))
    assert row.endswith("| 5 | 10 |")


def test_not_measured_file_retires_once_deleted(repo: Path) -> None:
    _reorganise(repo)
    _git(repo, "rm", "-q", _UNREAD)
    _commit(repo, "drop")
    ctx = _run(repo, _THIRD, [_KEPT], [_KEPT])
    assert _paths(ctx, "retired") == [_UNREAD]
    assert _row(repo, _UNREAD) == (_FIRST, "retired - file deleted")
    assert "**Not measured:**" not in _page(repo, _UNREAD)


def test_untracked_unscored_file_left_on_disk_is_retired(repo: Path) -> None:
    _run(repo, _FIRST, [_UNREAD, _KEPT], [_UNREAD, _KEPT])
    _git(repo, "rm", "-q", "--cached", _UNREAD)
    _git(repo, "commit", "-q", "-m", "untrack")
    tracked_files.cache_clear()  # cached per process; a real run is one process
    ctx = _run(repo, _SECOND, [_KEPT], [_KEPT])
    assert _paths(ctx, "retired") == [_UNREAD]
    assert ctx["diff"]["graduated"] == 0


def test_unavailable_stats_graduate_nothing(repo: Path) -> None:
    _run(repo, _FIRST, [_FELL, _KEPT], [_FELL, _KEPT])
    assess = repo / ".assess"
    (assess / "complexity-stats.prior.json").write_text(
        (assess / "complexity-stats.json").read_text(encoding="utf-8"), encoding="utf-8")
    (assess / "complexity-stats.json").unlink()
    ctx = build_and_publish_run(repo_root=repo, run_date=_SECOND)
    assert ctx["diff"]["graduated"] == 0
    assert _paths(ctx, "not_measured") == [_FELL, _KEPT]


def test_stale_graduated_row_takes_its_retired_page(repo: Path) -> None:
    """A row an earlier version wrote as graduated, dated after the page's last
    ranked run, heals to the page's retired status and date."""
    _reorganise(repo)
    index = repo / ".assess" / "index.md"
    text = index.read_text(encoding="utf-8")
    good = f"| `{_DELETED}` | {_FIRST} | {_FIRST} | retired - file deleted |"
    assert good in text
    index.write_text(text.replace(good, f"| `{_DELETED}` | {_FIRST} | {_SECOND} | graduated |"),
                     encoding="utf-8")
    _run(repo, _THIRD, [_KEPT], [_KEPT])
    assert _row(repo, _DELETED) == (_FIRST, "retired - file deleted")


def test_report_lists_retired_and_not_measured_apart(repo: Path) -> None:
    ctx = _reorganise(repo)
    ctx["diff_reliable"] = True
    section = render_diff_section(ctx)
    assert "- **Graduated** (left the hotspot list): 1" in section
    assert "**Retired**" in section and f"`{_MOVED}` (moved to `{_NEW_HOME}`)" in section
    assert "**Not measured**" in section and f"`{_UNREAD}`" in section


def test_counts_only_keeps_the_departed_hotspots(repo: Path) -> None:
    ctx = _reorganise(repo)
    kept = counts_only(ctx)
    for key in ("retired", "not_measured"):
        assert kept["diff"][key] == ctx["diff"][key]
        assert _paths(kept, key) == _paths(ctx, key)
    assert {t["moved_to"] for t in kept["diff_detail"]["retired"]} == {_NEW_HOME, None}
    assert not [f for f in unclassified_strings(ctx) if f.startswith("diff")]
    hashed = counts_only(ctx, hash_paths=True, salt="s")
    assert _NEW_HOME not in json.dumps(hashed["diff_detail"])
