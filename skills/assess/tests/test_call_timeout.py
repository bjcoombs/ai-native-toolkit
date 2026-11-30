"""The per-call cap on a git, gh or glab subprocess, and the switch that lifts it (#1729).

Two fleet platform tests failed under heavy load: a ``git remote`` or ``gh`` call in the
platform child overran its cap and read as ``no_remote``, ``gh_timeout`` or "not on GitHub".
``ASSESS_NO_CALL_TIMEOUT=1`` lifts those caps, so a test can drive the child without a
wall clock deciding its result. Each test spies on ``subprocess.run`` and reads the
``timeout`` it was given: no process is started and nothing waits.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from lib import secrets_guard
from lib.call_timeout import NO_CALL_TIMEOUT_ENV, call_timeout
from lib.fleet.runner import _read_only_env
from lib.hosting import gh_cli, platform_cli


def _spy(monkeypatch: pytest.MonkeyPatch, stdout: str = "") -> list[Any]:
    seen: list[Any] = []

    def fake(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        seen.append(kwargs.get("timeout", "missing"))
        return subprocess.CompletedProcess(cmd, 0, stdout, "")

    monkeypatch.setattr(subprocess, "run", fake)
    return seen


def test_the_cap_holds_unless_the_switch_is_on(monkeypatch):
    monkeypatch.delenv(NO_CALL_TIMEOUT_ENV, raising=False)
    assert call_timeout(20) == 20
    for value in ("0", "", "yes"):
        monkeypatch.setenv(NO_CALL_TIMEOUT_ENV, value)
        assert call_timeout(20) == 20, value
    monkeypatch.setenv(NO_CALL_TIMEOUT_ENV, "1")
    assert call_timeout(20) is None


@pytest.mark.parametrize(("switch", "gh_cap", "git_cap"), [
    (False, gh_cli.GH_TIMEOUT_SECONDS, secrets_guard.GIT_REMOTE_TIMEOUT_SECONDS),
    (True, None, None),
])
def test_each_call_in_the_platform_child_takes_the_cap_from_the_switch(
        monkeypatch, tmp_path: Path, switch, gh_cap, git_cap):
    if switch:
        monkeypatch.setenv(NO_CALL_TIMEOUT_ENV, "1")
    else:
        monkeypatch.delenv(NO_CALL_TIMEOUT_ENV, raising=False)
    monkeypatch.delenv(platform_cli.CACHE_ENV, raising=False)
    seen = _spy(monkeypatch, "https://github.com/grp/svc.git")
    assert gh_cli.git_remote_url(tmp_path) == "https://github.com/grp/svc.git"
    assert platform_cli.run_cli(["gh", "auth", "status"], gh_cli.GH_TIMEOUT_SECONDS).returncode == 0
    assert secrets_guard._on_github(tmp_path) is True
    assert seen == [gh_cap, gh_cap, git_cap]


def test_the_switch_reaches_the_fleet_child(monkeypatch):
    monkeypatch.setenv(NO_CALL_TIMEOUT_ENV, "1")
    assert _read_only_env()[NO_CALL_TIMEOUT_ENV] == "1"
