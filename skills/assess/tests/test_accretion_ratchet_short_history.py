"""The accretion ratchet reads ``reliable: False`` on a short history (#1758).

A handful of snapshot commits over a few days passes the degenerate-history
check (each snapshot touches the same files), yet every file only extended
between snapshots reads as only ever growing. Below both minimums - a time span
of ``MIN_HISTORY_DAYS`` and ``MIN_HISTORY_COMMITS`` non-merge commits - the scan
keeps its files but reads unreliable with a ``short_history`` reason, and the
finding adds no attention rows or Top 3 actions. Both thresholds are uncalibrated.

Fixtures are invented: commits carry pinned author and committer times so the
span is exact.
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

import lib.keyhole.keyhole_signals as ks
from lib.keyhole.accretion_ratchet import (
    MIN_HISTORY_COMMITS,
    MIN_HISTORY_DAYS,
    history_caveat,
    scan_accretion_ratchet,
)
from lib.report.wiki_writer import _growth_profile_line
from lib.run.context_blocks import accretion_lookup

_BASE = 1_700_000_000
_DAY = 86_400
_SOURCES = ("app/core.py", "app/views.py", "app/store.py")


class _Repo:
    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.root.mkdir()
        self._git("init", "-q")
        self._git("config", "user.email", "dev@example.com")
        self._git("config", "user.name", "Dev Human")

    def _git(self, *args: str, when: int | None = None) -> None:
        env = dict(os.environ)
        if when is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = f"{when} +0000"
        subprocess.run(
            ["git", "-C", str(self.root), *args], check=True, capture_output=True,
            text=True, encoding="utf-8", errors="replace", env=env,
        )

    def append(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(text)

    def commit(self, when: int) -> None:
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "change", when=when)


def _snapshot(repo: _Repo, step: int, when: int) -> None:
    """One snapshot commit: append ten new lines to each of the three sources."""
    for rel in _SOURCES:
        repo.append(rel, "".join(f"{rel}-{step}-{i}\n" for i in range(10)))
    repo.commit(when)


def test_few_snapshots_over_a_few_days_read_unreliable(tmp_path: Path) -> None:
    """8 commits over 6 days: files still listed, reliable False, reason short_history."""
    repo = _Repo(tmp_path)
    for step in range(8):
        _snapshot(repo, step, _BASE + step * 6 * _DAY // 7)

    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert sorted(f.path for f in scan.files) == sorted(_SOURCES)
    assert scan.reliable is False
    assert scan.reason == (
        "short_history: 8 commits over 6 days, under the 30 commits and 30 days "
        "a reliable reading needs; both minimums are uncalibrated"
    )


def test_same_snapshots_over_a_year_read_as_today(tmp_path: Path) -> None:
    """The same 8 commits spread over a year, with small commits between, stay reliable."""
    repo = _Repo(tmp_path)
    when = _BASE
    for step in range(8):
        _snapshot(repo, step, when)
        for small in range(4):
            when += 13 * _DAY
            repo.append("docs/notes.md", f"note {step}-{small}\n")
            repo.commit(when)

    scan = scan_accretion_ratchet(repo.root)
    assert scan.available
    assert (scan.reliable, scan.reason) == (True, "")
    assert sorted(f.path for f in scan.files) == sorted(_SOURCES)


def _single_file_history(tmp_path: Path, commits: int, span_days: float) -> _Repo:
    repo = _Repo(tmp_path)
    step = span_days * _DAY / (commits - 1)
    for n in range(commits):
        repo.append("app/core.py", f"line {n}\n")
        repo.commit(_BASE + round(n * step))
    return repo


def test_enough_commits_over_too_short_a_span_read_unreliable(tmp_path: Path) -> None:
    repo = _single_file_history(tmp_path, MIN_HISTORY_COMMITS, MIN_HISTORY_DAYS - 1)
    scan = scan_accretion_ratchet(repo.root)
    assert scan.reliable is False
    assert scan.reason.startswith("short_history: 30 commits over 29 days,")


def test_too_few_commits_over_a_long_span_read_unreliable(tmp_path: Path) -> None:
    repo = _single_file_history(tmp_path, MIN_HISTORY_COMMITS - 1, 365)
    scan = scan_accretion_ratchet(repo.root)
    assert scan.reliable is False
    assert scan.reason.startswith("short_history: 29 commits over 365 days,")


def test_both_minimums_met_reads_reliable(tmp_path: Path) -> None:
    repo = _single_file_history(tmp_path, MIN_HISTORY_COMMITS, MIN_HISTORY_DAYS)
    scan = scan_accretion_ratchet(repo.root)
    assert (scan.reliable, scan.reason) == (True, "")
    assert [f.path for f in scan.files] == ["app/core.py"]


def test_unreliable_block_adds_no_finding_paths() -> None:
    """A reliable-false block yields no attention rows and so no Top 3 action."""
    block = {
        "available": True,
        "reliable": False,
        "reason": "short_history: 8 commits over 6 days",
        "files": [{"path": "app/core.py", "net_additions": 80, "commit_count": 8,
                   "deletion_fraction": 0.0, "time_span_months": 0.2}],
    }
    assert ks._accretion_ratchet_finding({"accretion_ratchet": block}) == []
    block["reliable"] = True
    assert ks._accretion_ratchet_finding({"accretion_ratchet": block}) == ["app/core.py"]


def test_hotspot_line_names_the_short_history(tmp_path: Path) -> None:
    """The hotspot growth line says the history is too short, not incomplete."""
    repo = _Repo(tmp_path)
    for step in range(8):
        _snapshot(repo, step, _BASE + step * 6 * _DAY // 7)
    entry = accretion_lookup(scan_accretion_ratchet(repo.root))["app/core.py"]
    line = _growth_profile_line(entry)
    assert line.endswith(
        " (history too short to judge - 8 commits over 6 days, under the 30 commits "
        "and 30 days a reliable reading needs; both minimums are uncalibrated)"
    )
    assert "may be incomplete" not in line


def test_degenerate_history_keeps_its_empty_reason(tmp_path: Path) -> None:
    """One commit touching many files keeps the degenerate reading, not short history."""
    repo = _Repo(tmp_path)
    for n in range(20):
        repo.append(f"app/mod{n}.py", "x = 1\n")
    repo.commit(_BASE)
    scan = scan_accretion_ratchet(repo.root)
    assert (scan.reliable, scan.reason) == (False, "")
    assert history_caveat(scan.reason) == "history may be incomplete - shallow/squashed repo"
