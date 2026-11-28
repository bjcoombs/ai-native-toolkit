"""``assess_core --offline`` makes no network call (#1488).

Each ``network`` collector runs its offline form, or reads not measured with the ``offline``
reason; ``gh`` and ``glab`` refuse to run while the flag is on, so a collector the manifest
does not mark ``network`` cannot reach GitHub or GitLab either. The end-to-end test runs the
core with every socket blocked and recording ``gh`` and ``glab`` stand-ins first on PATH.
"""
from __future__ import annotations

import json
import os
import socket
import stat
import subprocess
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

import assess_core
import assess_fix
from assess_core_helpers import _seed_assess
from lib.counts_only.reason_codes import reason_code
from lib.hosting import gh_cli, gitlab_cli, platform_cli
from lib.hosting.gh_cli import NETWORK_REASON
from lib.report.catalog import build_catalog
from lib.report.catalog_md import render_markdown
from lib.run.offline import OFFLINE_REASON, offline_table, offline_summary
from lib.run.scan_registry import SCANS

NETWORK = [spec for spec in SCANS if spec.network]


def test_offline_table_swaps_every_network_collector() -> None:
    table = offline_table(SCANS)
    assert [s.key for s in table] == [s.key for s in SCANS]
    for before, after in zip(SCANS, table):
        if not before.network:
            assert after is before
        elif before.offline_fn is not None:
            assert after.fn.__wrapped__ is before.offline_fn
        else:
            marker = after.fn(*([None] * len(before.reads)))
            assert marker == {"available": False, "reason": OFFLINE_REASON}
            assert reason_code(marker["reason"]) == "offline"


def test_an_offline_form_network_reason_reads_offline() -> None:
    """The headless ``network`` reason advises --platform, which assess_core lacks."""
    spec = next(s for s in SCANS if s.key == "merged_sample")
    calls = iter([{"available": False, "reason": NETWORK_REASON}, {"available": False, "reason": "no_remote: x"},
                  {"available": True, "count": 3}])
    swapped = next(s for s in offline_table([replace(spec, offline_fn=lambda *_: next(calls))]))
    assert swapped.fn(None, None, None) == {"available": False, "reason": OFFLINE_REASON}
    assert swapped.fn(None, None, None) == {"available": False, "reason": "no_remote: x"}
    assert swapped.fn(None, None, None) == {"available": True, "count": 3}


def test_the_collectors_added_since_triage_are_network_collectors() -> None:
    """deploy_controls reads GitHub or GitLab; the approval-integrity counts ride on
    review_reality, whose offline form reads the offline merged sample."""
    keys = {spec.key for spec in NETWORK}
    assert {"deploy_controls", "review_reality", "merged_sample"} <= keys


def test_offline_summary_names_each_network_collector() -> None:
    line = offline_summary(SCANS)
    assert line.startswith("offline: ")
    for spec in NETWORK:
        assert spec.key in line


@pytest.mark.parametrize("runner", [gh_cli._run_gh, gitlab_cli._run_glab])
def test_platform_cli_refuses_while_offline(runner: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    log = _stand_ins(tmp_path, monkeypatch)
    with platform_cli.offline():
        with pytest.raises(gh_cli.GhUnavailable) as caught:
            runner(["api", "user"])
    assert reason_code(caught.value.reason) == "offline"
    assert not log.exists()
    assert platform_cli.OFFLINE_ENV not in os.environ


def test_catalog_says_what_each_network_collector_does_offline() -> None:
    catalog = build_catalog()
    by_name = {c["name"]: c for c in catalog["collectors"]}
    for spec in SCANS:
        expected = ("unchanged" if not spec.network
                    else "offline_form" if spec.offline_fn is not None else "not_measured")
        assert by_name[spec.key]["offline"] == expected, spec.key
    skipped = {b for c in catalog["collectors"] if c["offline"] == "not_measured" for b in c["publishes"]}
    for scan in catalog["scans"]:
        codes = [r["code"] for r in scan["unknown_reasons"]]
        assert ("offline" in codes) == (scan["name"] in skipped or "network" in codes), scan["name"]
    reasons = {s["name"]: [r["code"] for r in s["unknown_reasons"]] for s in catalog["scans"]}
    assert "offline" in reasons["review_reality"]
    assert "offline" not in reasons["agent_environment"]
    page = render_markdown(catalog)
    section = page.split("## Network use", 1)[1].split("\n## ", 1)[0]
    assert "--offline" in section
    for spec in NETWORK:
        assert f"| `{spec.key}` |" in section


def _stand_ins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """``gh`` and ``glab`` first on PATH, each appending its argv to a log when run."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    log = tmp_path / "platform-calls.log"
    for name in ("gh", "glab"):
        tool = bin_dir / name
        tool.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 1\n', encoding="utf-8")
        tool.chmod(tool.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return log


def _block_sockets(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    attempts: list[str] = []

    def refuse(*args: Any, **_: Any) -> Any:
        attempts.append(repr(args[:2]))
        raise OSError("network blocked by test_offline")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return attempts


@pytest.mark.skipif(os.name == "nt", reason="the gh and glab stand-ins are POSIX shell scripts")
def test_offline_run_makes_no_network_call(git_repo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                           capsys: pytest.CaptureFixture[str]) -> None:
    repo, commit = git_repo
    _seed_assess(repo)
    (repo / "README.md").write_text("# Example\n", encoding="utf-8")
    commit("init")
    subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "https://github.com/example-org/example-repo.git"],
                   check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
    log = _stand_ins(tmp_path, monkeypatch)
    attempts = _block_sockets(monkeypatch)

    assert assess_core.main([str(repo), "--offline", "--non-interactive", "--jobs", "1"]) == 0

    assert not log.exists(), log.read_text(encoding="utf-8")
    assert attempts == []
    assert platform_cli.OFFLINE_ENV not in os.environ
    err = capsys.readouterr().err
    assert "offline: " in err
    ctx = json.loads((repo / ".assess" / "run-context.json").read_text(encoding="utf-8"))
    for key in ("deploy_controls", "org_security_policy", "github_secret_scanning", "config_drift"):
        assert ctx[key]["available"] is False, key
        assert reason_code(ctx[key]["reason"]) == "offline", key
    assert ctx["review_reality"]["available"] is False
    assert reason_code(ctx["review_reality"]["reason"]) == "offline"
    _skipped_blocks_read_not_measured(ctx)


def _skipped_blocks_read_not_measured(ctx: dict[str, Any]) -> None:
    """Every condition that reads a network collector's unavailable block is not measured,
    never unmet."""
    catalog = build_catalog()
    network_blocks = {b for c in catalog["collectors"] if c["network"] for b in c["publishes"]}
    missing = {b for b in network_blocks if isinstance(ctx.get(b), dict) and ctx[b].get("available") is False}
    assert missing
    reads = {lv["id"]: {c["signal"].split(".", 1)[0] for c in lv["criteria"]}
             for row in catalog["rows"] for lv in row["levels"]}
    states = {c["id"]: c["state"] for c in ctx["level"]["conditions"]}
    affected = [cid for cid, blocks in reads.items() if blocks & missing and cid in states]
    assert affected
    assert [cid for cid in affected if states[cid] == "unmet"] == []


@pytest.mark.parametrize("argv, words", [
    (["--offline", "--opt-in-mutation"], "--offline and --opt-in-mutation"),
    (["--fix", "--offline", "--pr"], "--offline and --pr"),
    (["--starter", "--offline", "--pr"], "--offline and --pr"),
])
def test_offline_refuses_a_flag_that_reaches_the_network(
        argv: list[str], words: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    """--pr pushes and opens a pull request, and the mutation pass runs uv, which may download;
    neither runs under the offline guard, so the parser refuses the pair (#1704)."""
    repo = tmp_path / "repo"
    repo.mkdir()
    log = _stand_ins(tmp_path, monkeypatch)
    attempts = _block_sockets(monkeypatch)
    entry = assess_core.main if "--opt-in-mutation" in argv else assess_fix.main

    with pytest.raises(SystemExit) as caught:
        entry([str(repo), *argv])

    assert caught.value.code == 2
    assert words in capsys.readouterr().err
    assert not log.exists()
    assert attempts == []
    assert list(repo.iterdir()) == []
