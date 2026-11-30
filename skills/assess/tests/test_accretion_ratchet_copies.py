"""Accretion-ratchet history follows copy-and-stub moves (#1870).

A module moved by copying it to its new path and rewriting the old path into a
short stub (deleted later, or kept) is a copy, not a rename: ``-M`` reads the
new path as one all-additions commit. The accretion walk reads with ``-B`` so
git pairs the rewritten old content with the new path, and the new path keeps
the history it had under the old name. The shared ``build_rename_map`` does not
follow copies, so churn, hotspots and the cross-run diff are unchanged.
Fixtures are invented and built with pinned author times.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import lib.history.change_coupling as cc
from lib.keyhole.accretion_ratchet import _accumulate_history, scan_accretion_ratchet

_BASE_EPOCH = 1_700_000_000
_DAY = 86_400
_STUB = "from pkg.mod import *  # noqa: F401,F403\n"


class _Repo:
    """A throwaway repository whose commits land one day apart."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.root.mkdir()
        self._n = 0
        self.git("init", "-q")
        self.git("config", "user.email", "dev@example.com")
        self.git("config", "user.name", "Dev Human")

    def git(self, *args: str) -> None:
        stamp = f"{_BASE_EPOCH + self._n * _DAY} +0000"
        env = {**os.environ, "GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp}
        subprocess.run(["git", "-C", str(self.root), *args], check=True,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="surrogateescape", env=env)

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def remove(self, rel: str) -> None:
        (self.root / rel).unlink()

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        self._n += 1


def _lines(n: int, *, start: int = 0) -> str:
    return "".join(f"L{i + start:012d}\n" for i in range(n))


def _copy_and_stub(repo: _Repo, body: str) -> None:
    """Copy ``old/mod.py`` to ``pkg/mod.py`` and rewrite the old path into a stub."""
    repo.write("pkg/mod.py", body)
    repo.write("old/mod.py", _STUB)
    repo.commit("move mod to pkg, leave a stub")


def _append(repo: _Repo, body: str, steps: int) -> str:
    for step in range(steps):
        body += _lines(5, start=8000 + step * 10)
        repo.write("pkg/mod.py", body)
        repo.commit("append")
    return body


def test_copy_and_stub_move_with_real_deletions_is_not_flagged(tmp_path: Path) -> None:
    """Deletions made before a copy-and-stub move still count after it.

    Under ``old/mod.py``: +200, then 60 lines rewritten (+60 -60), then 40 cut
    (+0 -40). Copied to ``pkg/mod.py`` with the old path rewritten into a stub,
    three appends of 5 lines, then the stub is deleted. Folded, ``pkg/mod.py``
    reads +275 -100 over seven commits, a deletion share of 0.267, and is not
    flagged. Without the fold it read as one 160-line addition and three
    appends: four commits, no deletions, flagged.
    """
    repo = _Repo(tmp_path)
    repo.write("old/mod.py", _lines(200))
    repo.commit("create")
    repo.write("old/mod.py", _lines(140) + _lines(60, start=5000))
    repo.commit("rewrite")
    body = _lines(100) + _lines(60, start=5000)
    repo.write("old/mod.py", body)
    repo.commit("cut")
    _copy_and_stub(repo, body)
    _append(repo, body, 3)
    repo.remove("old/mod.py")
    repo.commit("drop stub")

    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert [f.path for f in scan.files] == []

    hist = _accumulate_history(str(repo.root), {})
    mod = hist["pkg/mod.py"]
    assert mod.commit_count == 7
    assert (mod.additions, mod.deletions) == (275, 100)
    assert mod.net_sequence == [200, 200, 160, 160, 165, 170, 175]
    assert hist["old/mod.py"].additions - hist["old/mod.py"].deletions == 0


def test_copy_and_stub_move_that_only_grows_folds_into_the_new_path(tmp_path: Path) -> None:
    """A file that only grows keeps its pre-move commits under its new path.

    ``old/mod.py`` gets +100, +50, +50; it is copied to ``pkg/mod.py`` with a
    stub left behind, then +15 in three appends and the stub is deleted. One
    flagged entry, ``pkg/mod.py``, net 215 over seven commits; the stub, cut
    from 200 lines to one, is not flagged.
    """
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)
    _append(repo, body, 3)
    repo.remove("old/mod.py")
    repo.commit("drop stub")

    scan = scan_accretion_ratchet(repo.root)
    assert [(f.path, f.net_additions, f.commit_count) for f in scan.files] == [
        ("pkg/mod.py", 215, 7),
    ]


def test_copy_with_the_stub_still_in_the_tree_folds(tmp_path: Path) -> None:
    """The stub need not be deleted yet: the new path still reads its pre-move history.

    The stub keeps its own history (200 lines cut to one), which is not a ratchet.
    """
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)
    _append(repo, body, 2)

    hist = _accumulate_history(str(repo.root), {})
    assert (hist["pkg/mod.py"].commit_count, hist["pkg/mod.py"].net_sequence) == (
        6, [100, 150, 200, 200, 205, 210],
    )
    assert hist["old/mod.py"].net_sequence == [100, 150, 200, 1]
    assert [f.path for f in scan_accretion_ratchet(repo.root).files] == ["pkg/mod.py"]


def test_copy_into_a_renamed_path_folds_through_the_shared_map(tmp_path: Path) -> None:
    """A copy-and-stub move followed by a plain rename lands on the final path.

    ``old/mod.py`` grows three times, is copied to ``pkg/mod.py`` with a stub,
    the stub is deleted, then ``pkg/mod.py`` is renamed to ``pkg/core.py`` and
    appended to. The shared map carries only the rename, and the copy folds
    through it: one entry, ``pkg/core.py``, over six commits.
    """
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)
    repo.remove("old/mod.py")
    repo.commit("drop stub")
    repo.git("mv", "pkg/mod.py", "pkg/core.py")
    repo.commit("rename")
    body += _lines(5, start=9000)
    repo.write("pkg/core.py", body)
    repo.commit("append")

    assert cc.build_rename_map(repo.root).paths == {"pkg/mod.py": "pkg/core.py"}
    scan = scan_accretion_ratchet(repo.root)
    assert [(f.path, f.net_additions, f.commit_count) for f in scan.files] == [
        ("pkg/core.py", 205, 6),
    ]


def test_shared_rename_map_does_not_follow_copies(tmp_path: Path) -> None:
    """``build_rename_map`` keeps renames only: churn and hotspots see no change."""
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)
    repo.remove("old/mod.py")
    repo.commit("drop stub")

    renames = cc.build_rename_map(repo.root)
    assert (renames.paths, renames.complete) == ({}, True)


def test_without_rename_history_a_copy_is_not_followed(tmp_path: Path) -> None:
    """Under ``--no-renames`` (no readable map) the new path starts at the move."""
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)

    hist = _accumulate_history(str(repo.root))
    assert (hist["pkg/mod.py"].additions, hist["pkg/mod.py"].commit_count) == (200, 1)


def test_copy_onto_a_name_used_before_starts_from_the_copied_content(tmp_path: Path) -> None:
    """A copy onto a path that had an earlier life does not merge the two histories.

    ``pkg/mod.py`` is created with 10 lines and deleted. ``old/mod.py`` then
    grows to 200 lines and is copied onto ``pkg/mod.py`` with a stub left
    behind. The new path reads its earlier life, then the copied 200 lines as
    one step: ``[10, 0, 200]``, not the old path's three commits.
    """
    repo = _Repo(tmp_path)
    repo.write("pkg/mod.py", _lines(10, start=7000))
    repo.commit("first life")
    repo.remove("pkg/mod.py")
    repo.commit("drop")
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("old/mod.py", body)
        repo.commit("grow")
    _copy_and_stub(repo, body)

    hist = _accumulate_history(str(repo.root), {})
    assert hist["pkg/mod.py"].net_sequence == [10, 0, 200]
    assert (hist["pkg/mod.py"].additions, hist["pkg/mod.py"].deletions) == (210, 10)


def test_move_onto_a_live_path_removes_the_lines_it_held(tmp_path: Path) -> None:
    """A delete-and-overwrite move does not keep the overwritten file's lines.

    ``x.py`` (100 lines) is deleted and ``y.py`` (80 unrelated lines) is
    overwritten with its content. ``-B -M`` reads one ``x.py => y.py`` row with
    no plain row for ``y.py``; ``y.py`` holds 100 lines after it, not 180.
    """
    repo = _Repo(tmp_path)
    repo.write("x.py", _lines(100))
    repo.write("y.py", _lines(80, start=6000))
    repo.commit("create")
    repo.remove("x.py")
    repo.write("y.py", _lines(100))
    repo.commit("overwrite")

    hist = _accumulate_history(str(repo.root), {})
    assert hist["y.py"].net_sequence == [80, 100]
    assert hist["x.py"].net_sequence == [100, 0]


def test_swapped_files_each_hold_the_other_s_lines(tmp_path: Path) -> None:
    """Two files that trade contents end with the right sizes and no double debit."""
    repo = _Repo(tmp_path)
    repo.write("x.py", _lines(100))
    repo.write("y.py", _lines(60, start=6000))
    repo.commit("create")
    repo.write("x.py", _lines(60, start=6000))
    repo.write("y.py", _lines(100))
    repo.commit("swap")

    hist = _accumulate_history(str(repo.root), {})
    assert (hist["x.py"].net_sequence, hist["y.py"].net_sequence) == ([100, 60], [60, 100])
    assert (hist["x.py"].deletions, hist["y.py"].deletions) == (100, 60)


def test_copy_that_folds_back_onto_its_old_path_keeps_its_lines(tmp_path: Path) -> None:
    """A copy whose new path later moves back onto the old one keeps the copied lines.

    ``a.py`` (200 lines) is copied to ``b.py`` and stubbed, the stub is deleted,
    then ``b.py`` is renamed back to ``a.py``. The shared map folds ``b.py``
    onto ``a.py``, so the copy row reads ``a.py`` onto itself; the folded path
    holds the stub plus the copy (201), then 200, not 1 and 0.
    """
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("a.py", body)
        repo.commit("grow")
    repo.write("b.py", body)
    repo.write("a.py", _STUB)
    repo.commit("copy and stub")
    repo.remove("a.py")
    repo.commit("drop stub")
    repo.git("mv", "b.py", "a.py")
    repo.commit("move back")

    renames = cc.build_rename_map(repo.root)
    assert renames.paths == {"b.py": "a.py"}
    hist = _accumulate_history(str(repo.root), renames.paths)
    assert hist["a.py"].net_sequence == [100, 150, 200, 201, 200, 200]
