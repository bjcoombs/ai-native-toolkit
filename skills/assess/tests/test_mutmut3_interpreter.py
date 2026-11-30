"""The uv runner's retry when uv cannot obtain the pinned interpreter (issue #1761).

A package's ``.python-version`` can name a Python the installed ``uv`` cannot
fetch while ``requires-python`` allows one already installed. The pass then
asks ``uv python find`` (downloads off) for an installed interpreter inside
``requires-python``, retries once with ``--python`` inside the same budget and
records the version it used; with none found, the reason names the pin and
how to fix it. The stubbed ``uv`` fails with the text ``uv`` 0.5.9 printed in
the observed run and succeeds when ``--python`` is given.
"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from lib.test_pressure import interpreter_fallback, mutmut3

_PROJECT = ('[project]\nname = "demo"\nversion = "0.1.0"\n'
            'requires-python = ">=3.11"\n')
_UV_MISSING = ("error: No interpreter found for Python 3.14 in managed "
               "installations or search path\n")
_INSTALLED = "/opt/py/bin/python3.12"


def _write(root: Path, rel: str, text: str = "") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _package(root: Path, pin_at: str = ".python-version") -> None:
    _write(root, "pkg/pyproject.toml", _PROJECT)
    _write(root, "pkg/calc.py", "def f():\n    return 1\n")
    _write(root, pin_at, "3.14\n")


def _stub_uv(calls: list, *, found: str | None = _INSTALLED, other_error: str = ""):
    """``subprocess.run`` with a stubbed uv: ``uv run`` fails with the
    interpreter-not-found text (or ``other_error``) until ``--python`` is
    given, ``uv python find`` answers ``found``, and the found interpreter
    reports 3.12.7."""
    def fake_run(cmd, **kwargs):
        calls.append((list(cmd), kwargs))
        if cmd[0] == "git":
            return subprocess.CompletedProcess(cmd, 128, stdout="", stderr="")
        if cmd[:3] == ["/opt/bin/uv", "python", "find"]:
            if found:
                return subprocess.CompletedProcess(cmd, 0, stdout=found + "\n", stderr="")
            return subprocess.CompletedProcess(
                cmd, 2, stdout="",
                stderr="error: No interpreter found for Python >=3.11 in managed "
                       "installations or search path\n")
        if cmd[0] == _INSTALLED:
            return subprocess.CompletedProcess(cmd, 0, stdout="3.12.7\n", stderr="")
        if "--python" not in cmd:
            return subprocess.CompletedProcess(cmd, 2, stdout="",
                                               stderr=other_error or _UV_MISSING)
        _write(Path(kwargs["cwd"]), "mutants/calc.py.meta",
               json.dumps({"exit_code_by_key": {"calc.x_f__mutmut_1": 1}}))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
    return fake_run


def _uv_runs(calls: list) -> list[list[str]]:
    return [c for c, _ in calls if c[:2] == ["/opt/bin/uv", "run"]]


def test_a_missing_pin_retries_with_an_installed_interpreter(tmp_path: Path,
                                                             monkeypatch) -> None:
    _package(tmp_path)
    calls: list = []
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", _stub_uv(calls))

    record, rows = mutmut3._run_group(tmp_path, "pkg", ["calc.py"],
                                      time.monotonic() + 60)

    assert record["mutation_run"] is True, record
    assert record["runner"] == "uv" and record["interpreter"] == "3.12.7"
    assert rows == [{"file": "pkg/calc.py", "killed": 1, "survived": 0, "total": 1}]
    first, retry = _uv_runs(calls)
    assert "--python" not in first
    assert retry[:4] == ["/opt/bin/uv", "run", "--python", _INSTALLED]
    assert retry[4:] == first[2:]
    find, find_kwargs = next((c, k) for c, k in calls if c[1:3] == ["python", "find"])
    assert find[3:] == [">=3.11"]
    assert find_kwargs["env"]["UV_PYTHON_DOWNLOADS"] == "never"
    assert not str(find_kwargs["cwd"]).startswith(str(tmp_path))


def test_no_installed_interpreter_names_the_pin_and_the_fix(tmp_path: Path,
                                                            monkeypatch) -> None:
    _package(tmp_path)
    calls: list = []
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", _stub_uv(calls, found=None))

    record, rows = mutmut3._run_group(tmp_path, "pkg", ["calc.py"],
                                      time.monotonic() + 60)

    assert rows == [] and record["mutation_run"] is False
    assert "interpreter" not in record
    assert len(_uv_runs(calls)) == 1
    assert record["reason"] == (
        "no mutant records recovered from mutmut output (exit code 2): "
        "error: No interpreter found for Python 3.14 in managed installations "
        "or search path; uv could not obtain Python 3.14, pinned in "
        ".python-version, and no installed interpreter satisfies requires-python "
        ">=3.11: update uv, or install Python 3.14")


def test_the_reason_names_a_package_level_pin(tmp_path: Path, monkeypatch) -> None:
    _package(tmp_path, pin_at="pkg/.python-version")
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", _stub_uv([], found=None))

    record, _ = mutmut3._run_group(tmp_path, "pkg", ["calc.py"], time.monotonic() + 60)

    assert "pinned in pkg/.python-version," in record["reason"]


def test_another_uv_failure_is_not_retried(tmp_path: Path, monkeypatch) -> None:
    _package(tmp_path)
    calls: list = []
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", _stub_uv(
        calls, other_error="error: Failed to resolve dependencies\n"))

    record, _ = mutmut3._run_group(tmp_path, "pkg", ["calc.py"], time.monotonic() + 60)

    assert len(_uv_runs(calls)) == 1
    assert not any(c[1:3] == ["python", "find"] for c, _ in calls)
    assert record["reason"].endswith("error: Failed to resolve dependencies")
    assert "interpreter" not in record


def test_a_spent_budget_skips_the_retry_and_claims_nothing(tmp_path: Path) -> None:
    """With no time left there is no search, so the reason does not say that
    no installed interpreter satisfies the package."""
    calls: list = []
    proc = subprocess.CompletedProcess(["uv"], 2, stdout="", stderr=_UV_MISSING)
    record: dict = {"root": ".", "config": "generated", "scope": []}

    def rerun(invocation, timeout):
        calls.append(invocation)
        raise AssertionError("no retry past the deadline")

    got, note = interpreter_fallback.retry_on_missing_interpreter(
        proc, ("/opt/bin/uv", "run", "mutmut"), rerun, scratch=tmp_path,
        pkg_on_disk=tmp_path, repo_root=tmp_path, deadline=time.monotonic() - 1,
        record=record)

    assert got is proc and note == "" and calls == []
    assert "interpreter" not in record


def test_the_observed_uv_text_names_the_pinned_version() -> None:
    proc = subprocess.CompletedProcess(["uv"], 2, stdout="", stderr=_UV_MISSING)
    assert interpreter_fallback.missing_interpreter(proc) == "3.14"
    ok = subprocess.CompletedProcess(["uv"], 1, stdout="", stderr="error: other\n")
    assert interpreter_fallback.missing_interpreter(ok) is None


def test_the_phrase_inside_suite_output_is_not_uvs_error() -> None:
    """A failing suite whose own output quotes the phrase (an assertion diff,
    a log line) is not a missing interpreter: only uv's ``error:`` line on
    stderr counts."""
    quoted = f"E   AssertionError: assert 'x' == '{_UV_MISSING.strip()}'\n"
    for proc in (subprocess.CompletedProcess(["uv"], 1, stdout=_UV_MISSING, stderr=""),
                 subprocess.CompletedProcess(["uv"], 1, stdout="", stderr=quoted)):
        assert interpreter_fallback.missing_interpreter(proc) is None


def test_requires_python_reads_the_project_table(tmp_path: Path) -> None:
    _write(tmp_path, "pyproject.toml", _PROJECT)
    assert interpreter_fallback.requires_python(tmp_path) == ">=3.11"
    _write(tmp_path, "pyproject.toml", '[project]\nname = "demo"\n')
    assert interpreter_fallback.requires_python(tmp_path) is None
    _write(tmp_path, "pyproject.toml", "not = [valid")
    assert interpreter_fallback.requires_python(tmp_path) is None


def test_without_requires_python_any_installed_interpreter_serves(
        tmp_path: Path, monkeypatch) -> None:
    _write(tmp_path, "pkg/pyproject.toml", '[project]\nname = "demo"\nversion = "0.1.0"\n')
    _write(tmp_path, "pkg/calc.py", "def f():\n    return 1\n")
    _write(tmp_path, ".python-version", "3.14\n")
    calls: list = []
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", _stub_uv(calls))

    record, _ = mutmut3._run_group(tmp_path, "pkg", ["calc.py"], time.monotonic() + 60)

    find = next(c for c, _ in calls if c[1:3] == ["python", "find"])
    assert find == ["/opt/bin/uv", "python", "find"]
    assert record["interpreter"] == "3.12.7" and record["mutation_run"] is True


def test_an_unreadable_version_retries_without_naming_one(tmp_path: Path,
                                                          monkeypatch) -> None:
    """``interpreter`` holds ``X.Y.Z`` only: a probe that prints no version
    leaves it unset, and the retry still runs."""
    _package(tmp_path)
    calls: list = []
    stub = _stub_uv(calls)

    def fake_run(cmd, **kwargs):
        if cmd[0] == _INSTALLED:
            return subprocess.CompletedProcess(cmd, 1, stdout="", stderr="boom\n")
        return stub(cmd, **kwargs)
    monkeypatch.setattr(mutmut3.shutil, "which", lambda t: "/opt/bin/" + t)
    monkeypatch.setattr(mutmut3.subprocess, "run", fake_run)

    record, rows = mutmut3._run_group(tmp_path, "pkg", ["calc.py"], time.monotonic() + 60)

    assert record["mutation_run"] is True and rows
    assert "interpreter" not in record
    assert len(_uv_runs(calls)) == 2
