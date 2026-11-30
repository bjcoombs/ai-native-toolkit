"""This repository's weekly mutation run (#1797): ``.github/workflows/mutation.yml``
and ``[tool.mutmut]`` in ``skills/assess/pyproject.toml``.

mutmut 3 runs the selected tests inside ``mutants/``, which holds only
``source_paths``, ``tests/``, the config files and ``also_copy``. Modules in
scope resolve data files from the skill folder (``checks/core.toml``,
``levels/default.toml``), so those trees must be copied or the stats pass
fails before a single mutant is tested. And a run that tests no mutant has no
score, so the report step must fail rather than print an empty table.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from assess_test_support import TOOLKIT_ROOT
from lib.manifest.check_manifest import CORE_MANIFEST
from lib.scoring.signal_grades import DEFAULT_LEVELS

SKILL = Path(__file__).resolve().parents[1]
_WORKFLOW = TOOLKIT_ROOT / ".github" / "workflows" / "mutation.yml"


def _mutmut_config() -> dict[str, list[str]]:
    data = tomllib.loads((SKILL / "pyproject.toml").read_text(encoding="utf-8"))
    return data["tool"]["mutmut"]


@pytest.mark.parametrize("data_file", [CORE_MANIFEST, DEFAULT_LEVELS], ids=["manifest", "levels"])
def test_also_copy_carries_the_data_the_modules_in_scope_read(data_file: Path) -> None:
    top = data_file.relative_to(SKILL).parts[0]
    also_copy = _mutmut_config().get("also_copy", [])
    assert top in also_copy, f"{top}/ is read from the skill folder but is not copied into mutants/"


def test_every_also_copy_entry_exists() -> None:
    for entry in _mutmut_config().get("also_copy", []):
        assert (SKILL / entry).exists(), entry


def _report_step() -> str:
    text = _WORKFLOW.read_text(encoding="utf-8")
    steps = [s for s in re.split(r"(?m)^      - ", text) if s.startswith("name: Report score per module")]
    assert len(steps) == 1, "expected one 'Report score per module' step in mutation.yml"
    return steps[0]


def _report_script() -> str:
    body = re.search(r"<<'PY'[^\n]*\n(.*?)\n\s*PY\n", _report_step(), re.S)
    assert body is not None, "the report step no longer runs a python heredoc"
    lines = body.group(1).splitlines()
    indent = min(len(ln) - len(ln.lstrip()) for ln in lines if ln.strip())
    return "\n".join(ln[indent:] for ln in lines) + "\n"


def _run_report(cwd: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PYTHONPATH": str(SKILL / "scripts")}
    return subprocess.run([sys.executable, "-"], input=_report_script(), cwd=cwd, env=env,
                          capture_output=True, encoding="utf-8", errors="replace", check=False)


@pytest.mark.toolkit_repo
def test_report_fails_when_no_mutant_records_were_collected(tmp_path: Path) -> None:
    (tmp_path / "mutants").mkdir()
    proc = _run_report(tmp_path)
    assert proc.returncode == 3, proc.stdout + proc.stderr
    assert "no mutant records" in proc.stdout


@pytest.mark.toolkit_repo
def test_report_passes_and_totals_when_mutants_were_tested(tmp_path: Path) -> None:
    meta = tmp_path / "mutants" / "src" / "lib" / "calc.py.meta"
    meta.parent.mkdir(parents=True)
    meta.write_text(json.dumps({"exit_code_by_key": {"a": 1, "b": 0}}), encoding="utf-8")
    proc = _run_report(tmp_path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "| **all** | 1 | 1 | 50.0% |" in proc.stdout


@pytest.mark.toolkit_repo
def test_report_step_does_not_lose_the_exit_code_to_tee() -> None:
    """GitHub's default ``bash -e`` has no pipefail, so ``python3 | tee`` exits with tee's 0."""
    assert re.search(r"(?m)^\s+set -o pipefail\s*$", _report_step())
