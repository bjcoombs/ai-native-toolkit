"""The configurable mutation budget and the stage named when it runs out (#1762).

``[mutation] budget_seconds`` in ``.assess/config.toml`` replaces the fixed
``MUTATION_TIMEOUT`` for ``--opt-in-mutation``, and a run that spends it names
the stage it was in and the setting that extends it.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import lib.test_pressure as tp
from lib.test_pressure import budget, mutation, mutmut3, run_bounded_mutation
from lib.test_pressure.aggregate import scan_test_pressure


_CALC_TEST = "from pkg import calc\n\n\ndef test_add():\n    assert calc.add(1, 2) == 3\n"


def _write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _as_mutmut3(monkeypatch, runner: str = "path") -> None:
    monkeypatch.setattr(tp.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(mutation, "_mutmut_major", lambda _exe: 3)
    monkeypatch.setattr(mutmut3, "_resolve_runner", lambda *_a: (runner, ("mutmut",)))


def _config(root: Path, text: str) -> None:
    _write(root, ".assess/config.toml", text)


# ── the setting ──────────────────────────────────────────────────────────────

def test_budget_defaults_to_mutation_timeout(tmp_path: Path) -> None:
    assert budget.load_mutation_budget(tmp_path) == tp.MUTATION_TIMEOUT == 300


@pytest.mark.parametrize("value, expected", [
    ("900", 900.0),
    ("45.5", 45.5),
    ("0", 300.0),
    ("-10", 300.0),
    ("true", 300.0),
    ('"900"', 300.0),
    ("inf", 300.0),
    ("nan", 300.0),
    ("86400", 86400.0),
    ("1e10", 86400.0),
])
def test_budget_reads_a_positive_finite_number(tmp_path: Path, value: str,
                                               expected: float) -> None:
    _config(tmp_path, f"[mutation]\nbudget_seconds = {value}\n")
    assert budget.load_mutation_budget(tmp_path) == expected


def test_budget_ignores_a_malformed_section(tmp_path: Path) -> None:
    _config(tmp_path, "mutation = 5\n")
    assert budget.load_mutation_budget(tmp_path) == 300


# ── the stage read from mutmut's partial output ──────────────────────────────

@pytest.mark.parametrize("output, runner, stage", [
    (None, "uv", "environment build"),
    (b"", "uv", "environment build"),
    (None, "path", "mutmut start-up"),
    (None, None, "mutmut start-up"),
    ("⠋ Generating mutants", "path", "mutant generation"),
    ("⠋ Generating mutants\n    done in 4ms\n⠋ Filtering mutations with type checker",
     "path", "type-check filter"),
    ("⠋ Generating mutants\n    done\n⠋ Running stats".encode(), "uv",
     "baseline stats"),
    ("⠋ Listing all tests", "venv", "baseline stats"),
    ("⠋ Running stats\n    done\n⠋ Running clean tests", "path",
     "baseline test run"),
    ("⠋ Running clean tests\n    done\n⠋ Running forced fail test", "path",
     "baseline test run"),
    ("⠋ Running forced fail test\n    done\nRunning mutation testing\n⠋ 3/10",
     "path", "mutant runs"),
])
def test_run_stage_is_the_last_phase_mutmut_announced(output, runner, stage) -> None:
    assert budget.run_stage(output, runner) == stage


def test_budget_reason_names_stage_and_setting() -> None:
    reason = budget.budget_reason(30, "baseline stats")
    assert reason == (
        "ran out of the 30s mutation budget during the baseline stats; "
        "set [mutation] budget_seconds in .assess/config.toml to give it longer")
    assert "45.5s" in budget.budget_reason(45.5, "mutant runs")


# ── the pass, end to end ─────────────────────────────────────────────────────

def test_run_outlasting_a_short_budget_during_stats_names_the_stage(
        tmp_path: Path, monkeypatch) -> None:
    """The synthetic fixture the issue asks for: a stubbed mutmut run that
    outlasts a short budget while it collects stats."""
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    _as_mutmut3(monkeypatch)
    # A clock reading at which (now + 30) - now rounds to 30.000000000000057,
    # the value a Windows shard once handed the subprocess timeout (#1890).
    _clocked(monkeypatch)["now"] = 497.2
    timeouts: list[float] = []

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        timeouts.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(
            cmd, kwargs["timeout"],
            output="⠋ Generating mutants\n    done in 3ms\n⠋ Running stats".encode())

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    r = run_bounded_mutation(tmp_path, hot_files=["pkg/calc.py"], opt_in=True,
                             budget_seconds=30)
    assert r["mutation_run"] is False
    assert timeouts == [pytest.approx(30)]
    assert r["groups"][0]["reason"] == budget.budget_reason(30, "baseline stats")
    assert r["reason"] == r["groups"][0]["reason"]


def test_uv_run_silent_at_the_budget_was_building_its_environment(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    _as_mutmut3(monkeypatch, runner="uv")

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    r = run_bounded_mutation(tmp_path, hot_files=["pkg/calc.py"], opt_in=True)
    assert r["groups"][0]["reason"] == budget.budget_reason(300, "environment build")


def test_partial_stop_names_the_stage_and_setting(tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    _as_mutmut3(monkeypatch)

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        _write(Path(kwargs["cwd"]), "mutants/pkg/calc.py.meta",
               json.dumps({"exit_code_by_key": {"k1": 1, "s1": 0, "u1": None}}))
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"],
                                        output=b"Running mutation testing\n")

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    r = run_bounded_mutation(tmp_path, hot_files=["pkg/calc.py"], opt_in=True,
                             budget_seconds=120)
    group = r["groups"][0]
    assert group["partial"] is True
    assert group["reason"] == (
        "stopped at the 120s mutation budget during the mutant runs; the figures "
        "cover only the mutants tested before it; set [mutation] budget_seconds "
        "in .assess/config.toml to give it longer")


def _clocked(monkeypatch) -> dict[str, float]:
    clock = {"now": 1000.0}
    monkeypatch.setattr(mutmut3.time, "monotonic", lambda: clock["now"])
    return clock


def test_copy_that_spends_the_budget_names_the_repository_copy(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    clock = _clocked(monkeypatch)
    ran: list = []
    monkeypatch.setattr(tp.subprocess, "run", lambda cmd, **k: ran.append(cmd))

    def slow_copy(src, dest):
        shutil.copytree(src, dest, dirs_exist_ok=True)
        clock["now"] += 61
        return False

    monkeypatch.setattr(mutmut3, "_copy_repo", slow_copy)
    r = mutmut3._run_mutmut3(tmp_path, ["pkg/calc.py"], budget_seconds=60)
    assert ran == []
    assert r["groups"][0]["reason"] == budget.budget_reason(60, "repository copy")


def test_snapshot_that_spends_the_budget_names_the_git_snapshot(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    clock = _clocked(monkeypatch)
    ran: list = []
    monkeypatch.setattr(tp.subprocess, "run", lambda cmd, **k: ran.append(cmd))
    monkeypatch.setattr(mutmut3, "_copy_repo",
                        lambda s, d: bool(shutil.copytree(s, d, dirs_exist_ok=True)))

    def slow_snapshot(_work, _deadline):
        clock["now"] += 61

    monkeypatch.setattr(mutmut3, "_snapshot_git", slow_snapshot)
    r = mutmut3._run_mutmut3(tmp_path, ["pkg/calc.py"], budget_seconds=60)
    assert ran == []
    assert r["groups"][0]["reason"] == budget.budget_reason(60, "git snapshot")


def test_group_after_a_spent_budget_says_an_earlier_package_used_it(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "a/pyproject.toml", "[project]\nname = 'a'\n")
    _write(tmp_path, "a/alpha.py", "x = 1\n")
    _write(tmp_path, "b/pyproject.toml", "[project]\nname = 'b'\n")
    _write(tmp_path, "b/beta.py", "y = 2\n")
    _as_mutmut3(monkeypatch)
    clock = _clocked(monkeypatch)

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        clock["now"] += 100
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"],
                                        output=b"Running mutation testing\n")

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    r = mutmut3._run_mutmut3(tmp_path, ["a/alpha.py", "b/beta.py"], budget_seconds=90)
    assert r["groups"][0]["reason"] == budget.budget_reason(90, "mutant runs")
    assert r["groups"][1]["reason"] == (
        "ran out of the 90s mutation budget before this package started: an earlier "
        "package used it; set [mutation] budget_seconds in .assess/config.toml to give "
        "it longer")


def test_legacy_path_spends_the_configured_budget(tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "app.py", "x = 1")
    monkeypatch.setattr(tp.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(mutation, "_mutmut_major", lambda _exe: 2)
    timeouts: list[float] = []

    def fake_run(cmd, **kwargs):
        timeouts.append(kwargs["timeout"])
        raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    r = run_bounded_mutation(tmp_path, hot_files=["app.py"], opt_in=True,
                             budget_seconds=45)
    assert timeouts == [45]
    assert r["reason"] == budget.budget_reason(45, "mutation run")


def test_scan_test_pressure_passes_the_budget_down(tmp_path: Path, monkeypatch) -> None:
    import lib.test_pressure.aggregate as aggregate
    seen: dict = {}

    def fake(repo_root, hot_files, opt_in=False, budget_seconds=None):
        seen["budget"] = budget_seconds
        return {"mutation_run": False, "available": False, "reason": "x"}

    monkeypatch.setattr(aggregate, "run_bounded_mutation", fake)
    scan_test_pressure(tmp_path, hot_files=[], opt_in=True, budget_seconds=77)
    assert seen["budget"] == 77


def test_mirror_that_spends_the_budget_names_the_repository_copy(
        tmp_path: Path, monkeypatch) -> None:
    """Mirroring the ancestors is copy work too, checked after it ends."""
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    clock = _clocked(monkeypatch)
    snapshots: list = []
    monkeypatch.setattr(mutmut3, "_copy_repo",
                        lambda s, d: bool(shutil.copytree(s, d, dirs_exist_ok=True)))
    monkeypatch.setattr(mutmut3, "_snapshot_git", lambda *a: snapshots.append(a))

    def slow_prepare(*_a):
        clock["now"] += 61

    monkeypatch.setattr(mutmut3, "_prepare_group", slow_prepare)
    r = mutmut3._run_mutmut3(tmp_path, ["pkg/calc.py"], budget_seconds=60)
    assert snapshots == []
    assert r["groups"][0]["reason"] == budget.budget_reason(60, "repository copy")


def test_no_time_left_once_a_path_runner_is_chosen_reads_start_up(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    _as_mutmut3(monkeypatch)
    clock = _clocked(monkeypatch)
    monkeypatch.setattr(tp.subprocess, "run", lambda cmd, **k: subprocess.CompletedProcess(
        cmd, 128, stdout="", stderr=""))

    def slow_resolve(*_a):
        clock["now"] += 61
        return "path", ("mutmut",)

    monkeypatch.setattr(mutmut3, "_resolve_runner", slow_resolve)
    r = mutmut3._run_mutmut3(tmp_path, ["pkg/calc.py"], budget_seconds=60)
    assert r["groups"][0]["reason"] == budget.budget_reason(60, "mutmut start-up")


def test_interpreter_search_that_spends_the_budget_names_the_environment_build(
        tmp_path: Path, monkeypatch) -> None:
    """uv lacked the pinned interpreter and the search for an installed one
    used what was left: the reason is the budget, not uv's error."""
    _write(tmp_path, "pkg/calc.py", "def add(a, b):\n    return a + b\n")
    _write(tmp_path, "tests/test_calc.py", _CALC_TEST)  # the importing suite (#1882)
    _as_mutmut3(monkeypatch, runner="uv")
    clock = _clocked(monkeypatch)

    def fake_run(cmd, **kwargs):
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        return subprocess.CompletedProcess(
            cmd, 2, stdout="", stderr="error: No interpreter found for Python 3.14 in "
                                      "managed installations or search path\n")

    def slow_retry(proc, *_a, **_k):
        clock["now"] += 61
        return proc, ""

    monkeypatch.setattr(tp.subprocess, "run", fake_run)
    monkeypatch.setattr(mutmut3, "retry_on_missing_interpreter", slow_retry)
    r = mutmut3._run_mutmut3(tmp_path, ["pkg/calc.py"], budget_seconds=60)
    assert r["groups"][0]["reason"] == budget.budget_reason(60, "environment build")
