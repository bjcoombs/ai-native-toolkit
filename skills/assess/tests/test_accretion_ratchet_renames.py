"""Accretion-ratchet history follows renames (#1776).

A moved file keeps the history it had under its old name, and the rename commit
credits only the lines it really changed. Fixtures are invented and built with
pinned author times, as in ``test_accretion_ratchet.py``.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import lib.history.change_coupling as cc
from lib.keyhole.accretion_ratchet import (
    DELETION_FRACTION_THRESHOLD,
    _accumulate_history,
    scan_accretion_ratchet,
)

_BASE_EPOCH = 1_700_000_000
_DAY = 86_400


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

    def mv(self, src: str, dst: str) -> None:
        (self.root / dst).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", src, dst)

    def write(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def commit(self, message: str = "change") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        self._n += 1


def _lines(n: int, *, start: int = 0) -> str:
    return "".join(f"L{i + start:012d}\n" for i in range(n))


def test_renamed_file_with_real_deletions_is_not_flagged(tmp_path: Path) -> None:
    """Deletions above the threshold, a rename, then three appends: not flagged.

    Under ``old/engine.py``: +200, then 60 lines rewritten (+60 -60), then 40
    lines cut (+0 -40). Renamed to ``new/engine.py`` with one line added (+1 -0),
    then three appends of 5 lines each (+15 -0). Totals across the rename:
    +276 -100, a deletion share of 100 / 376 = 0.266, above 0.15, and the net
    falls at the cut. Read under ``--no-renames``, the new path has four commits
    that open with the whole file as one addition, which reads as pure growth.
    """
    repo = _Repo(tmp_path)
    repo.write("old/engine.py", _lines(200))
    repo.commit("create")
    repo.write("old/engine.py", _lines(140) + _lines(60, start=5000))
    repo.commit("rewrite")
    repo.write("old/engine.py", _lines(100) + _lines(60, start=5000))
    repo.commit("cut")
    repo.mv("old/engine.py", "new/engine.py")
    repo.write("new/engine.py", _lines(100) + _lines(60, start=5000) + _lines(1, start=7000))
    repo.commit("move")
    body = _lines(100) + _lines(60, start=5000) + _lines(1, start=7000)
    for step in range(3):
        body += _lines(5, start=8000 + step * 10)
        repo.write("new/engine.py", body)
        repo.commit("append")

    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert [f.path for f in scan.files] == []

    hist = _accumulate_history(str(repo.root), {"old/engine.py": "new/engine.py"})
    assert "old/engine.py" not in hist
    engine = hist["new/engine.py"]
    assert engine.commit_count == 7
    assert (engine.additions, engine.deletions) == (276, 100)
    assert engine.additions - engine.deletions == 176
    assert engine.deletions / (engine.additions + engine.deletions) > DELETION_FRACTION_THRESHOLD


def test_renamed_file_that_only_grows_is_still_flagged(tmp_path: Path) -> None:
    """A file that only ever grows stays flagged under its current name.

    ``grow.py`` gets +100, +50, +50, moves to ``pkg/grow.py`` unchanged, then
    +25. History folds to five commits, +225 -0, net 225: one flagged entry
    under the current path, and the move adds nothing.
    """
    repo = _Repo(tmp_path)
    body = ""
    for n, start in ((100, 0), (50, 100), (50, 200)):
        body += _lines(n, start=start)
        repo.write("grow.py", body)
        repo.commit("grow")
    repo.mv("grow.py", "pkg/grow.py")
    repo.commit("move")
    body += _lines(25, start=300)
    repo.write("pkg/grow.py", body)
    repo.commit("grow")

    scan = scan_accretion_ratchet(repo.root)
    assert [(f.path, f.net_additions, f.commit_count) for f in scan.files] == [
        ("pkg/grow.py", 225, 5),
    ]


def test_rename_detection_ignores_repository_rename_settings(tmp_path: Path) -> None:
    """``diff.renameLimit`` and ``diff.renames`` in git config do not move the result.

    Two files move to new basenames with an edit, in one commit (a shared
    basename would pair them before the limit applies). A rename limit of 1 makes git
    skip inexact rename detection, so without the pinned limit the moved files
    would read as a full delete plus a full add, and their history would split.
    """
    repo = _Repo(tmp_path)
    for name in ("a.py", "b.py"):
        body = ""
        for step in range(3):
            body += _lines(40, start=1000 * (ord(name[0]) - 96) + 100 * step)
            repo.write(name, body)
            repo.commit("grow")
    plain = [(f.path, f.net_additions, f.commit_count)
             for f in scan_accretion_ratchet(repo.root).files]

    repo.git("config", "diff.renameLimit", "1")
    repo.git("config", "diff.renames", "false")
    repo.mv("a.py", "x/alpha.py")
    repo.mv("b.py", "x/beta.py")
    for name in ("x/alpha.py", "x/beta.py"):
        path = repo.root / name
        path.write_text(path.read_text(encoding="utf-8") + "tail\n", encoding="utf-8")
    repo.commit("move")

    moved = [(f.path, f.net_additions, f.commit_count)
             for f in scan_accretion_ratchet(repo.root).files]
    assert plain == [("a.py", 120, 3), ("b.py", 120, 3)]
    assert moved == [("x/alpha.py", 121, 4), ("x/beta.py", 121, 4)]
    assert cc.build_rename_map(repo.root).paths == {"a.py": "x/alpha.py", "b.py": "x/beta.py"}


def test_non_ascii_rename_paths_fold(tmp_path: Path) -> None:
    """A moved file with a non-ASCII name keeps its history under the literal name."""
    repo = _Repo(tmp_path)
    body = ""
    for step in range(3):
        body += _lines(30, start=100 * step)
        repo.write("café.py", body)
        repo.commit("grow")
    repo.mv("café.py", "müde.py")
    repo.commit("move")

    scan = scan_accretion_ratchet(repo.root)
    assert [(f.path, f.commit_count) for f in scan.files] == [("müde.py", 4)]


def test_unreadable_rename_map_reads_each_name_on_its_own(tmp_path: Path, monkeypatch) -> None:
    """When rename history cannot be read, the walk reads renames as delete plus add.

    Without the map an old name's commits cannot reach the current name, so the
    walk keeps ``--no-renames``: the old name nets to zero at the move and the
    new name holds a single all-additions commit, under the multi-commit gate.
    Neither is flagged, no path that is gone from the tree is reported, and the
    scan says its reading is unreliable and why.
    """
    repo = _Repo(tmp_path)
    body = ""
    for step in range(3):
        body += _lines(30, start=100 * step)
        repo.write("grow.py", body)
        repo.commit("grow")
    repo.mv("grow.py", "moved.py")
    repo.commit("move")

    monkeypatch.setattr(
        "lib.keyhole.accretion_ratchet.build_rename_map",
        lambda *a, **k: cc.RenameMap({}, complete=False),
    )
    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert scan.files == []
    assert (scan.reliable, scan.reason) == (False, "rename history unreadable")
    hist = _accumulate_history(str(repo.root))
    assert (hist["moved.py"].additions, hist["moved.py"].commit_count) == (90, 1)
    assert hist["grow.py"].additions - hist["grow.py"].deletions == 0


def test_run_collector_reuses_the_shared_rename_map(tmp_path: Path, monkeypatch) -> None:
    """``core_scans.accretion_scan`` folds through the run's map, not a second walk."""
    from lib.run.core_scans import accretion_scan

    repo = _Repo(tmp_path)
    body = ""
    for step in range(3):
        body += _lines(30, start=100 * step)
        repo.write("grow.py", body)
        repo.commit("grow")
    repo.mv("grow.py", "kept.py")
    repo.commit("move")

    def no_walk(*_a: object, **_k: object) -> cc.RenameMap:
        raise AssertionError("rename map built twice")

    monkeypatch.setattr("lib.keyhole.accretion_ratchet.build_rename_map", no_walk)
    shared = cc.RenameMap({"grow.py": "kept.py"}, complete=True)
    scan = accretion_scan(repo.root, shared)
    assert [(f.path, f.commit_count) for f in scan.files] == [("kept.py", 4)]


def test_rename_walk_timeout_reads_again_without_renames(tmp_path: Path, monkeypatch) -> None:
    """A numstat walk with rename detection that keeps timing out falls back to ``--no-renames``.

    The scan stays available, reads as it did before renames were followed, and
    names why: ``reliable`` False, and a reason carrying the git failure.
    """
    import lib.keyhole.accretion_ratchet as ar

    repo = _Repo(tmp_path)
    body = ""
    for step in range(3):
        body += _lines(30, start=100 * step)
        repo.write("grow.py", body)
        repo.commit("grow")
    real = subprocess.run

    def run(cmd, *a, **k):
        if cmd[3] == "log" and "-M" in cmd:
            raise subprocess.TimeoutExpired(cmd, ar.GIT_TIMEOUT_SECONDS)
        return real(cmd, *a, **k)

    monkeypatch.setattr(ar.subprocess, "run", run)
    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert scan.reliable is False
    assert scan.reason == (
        f"rename detection unavailable: git log timed out after {ar.GIT_TIMEOUT_SECONDS}s "
        f"on {ar.GIT_ATTEMPTS} attempts"
    )
    assert [f.path for f in scan.files] == ["grow.py"]


def test_reused_old_name_does_not_keep_the_moved_file_lines(tmp_path: Path) -> None:
    """A name reused after a rename starts again; the moved lines leave it.

    ``a.py`` grows to 310 lines and moves to ``b.py``; a new ``a.py`` then grows
    11 -> 21 -> 31. ``build_rename_map`` leaves ``a.py -> b.py`` out because
    ``a.py`` exists again, so the move splits as ``--no-renames`` reads it:
    ``a.py`` gives up its 310 lines at the move (net 31 at the end, not 341) and
    ``b.py`` starts with the whole file in one commit.
    """
    repo = _Repo(tmp_path)
    repo.write("a.py", _lines(300))
    repo.commit("create")
    repo.write("a.py", _lines(310))
    repo.commit("grow")
    repo.mv("a.py", "b.py")
    repo.commit("move")
    for n in (11, 21, 31):
        repo.write("a.py", _lines(n, start=9000))
        repo.commit("new a")

    renames = cc.build_rename_map(repo.root)
    assert renames.paths == {}
    hist = _accumulate_history(str(repo.root), renames.paths)
    assert hist["a.py"].additions - hist["a.py"].deletions == 31
    assert hist["a.py"].net_sequence == [300, 310, 0, 11, 21, 31]
    assert (hist["b.py"].additions, hist["b.py"].deletions, hist["b.py"].commit_count) == (310, 0, 1)
    assert scan_accretion_ratchet(repo.root).files == []


def test_hotspot_lookup_carries_the_unreliable_reason() -> None:
    """``accretion_lookup`` hands each hotspot page the scan's reason (#1871)."""
    from lib.keyhole.accretion_ratchet import AccretionFile, AccretionScan
    from lib.run.context_blocks import accretion_lookup

    f = AccretionFile(path="grow.py", net_additions=90, commit_count=3,
                      deletion_fraction=0.0, time_span_months=1.0)
    for reliable, reason in ((False, "rename history unreadable"), (False, ""), (True, "")):
        scan = AccretionScan(available=True, reason=reason, reliable=reliable, files=[f])
        entry = accretion_lookup(scan)["grow.py"]
        assert (entry["reliable"], entry["unreliable_reason"]) == (reliable, reason)
