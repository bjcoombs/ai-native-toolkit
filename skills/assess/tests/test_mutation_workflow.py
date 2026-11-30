"""This repository's weekly mutation run (#1797): ``.github/workflows/mutation.yml``
and ``[tool.mutmut]`` in ``skills/assess/pyproject.toml``.

mutmut 3 runs the selected tests inside ``mutants/``, which holds only
``source_paths``, ``tests/``, the config files and ``also_copy``. Modules in
scope resolve data files from the skill folder (``checks/core.toml``,
``levels/default.toml``), so those trees must be copied or the stats pass
fails before a single mutant is tested. And a run that tests no mutant has no
score, so the report step must fail rather than print an empty table.

The run mutates through the committed ``src -> scripts`` link (#1489): git
must record it as a link, the documented local command checks it before
running, and the contributing docs name the vendoring routes that keep it.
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


# The committed src link and the vendoring route (#1489). mutmut is the only
# reader of skills/assess/src; a copy tool that flattens symlinks writes it as
# a text file and breaks only a mutmut run, so the link is pinned in git, the
# documented local command checks it, and the docs say how to copy it intact.

_DOCS = TOOLKIT_ROOT / "docs" / "contributing"
_LINK_CHECK = 'test "$(readlink src)" = scripts'


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=SKILL, capture_output=True, encoding="utf-8",
                          errors="replace", check=True).stdout


@pytest.mark.toolkit_repo
def test_git_records_src_as_a_link_to_scripts() -> None:
    """Read from the index, so it holds on a checkout that cannot create symlinks."""
    entry = _git("ls-files", "-s", "--", "src").split()
    assert entry and entry[0] == "120000", f"skills/assess/src is not committed as a symlink: {entry}"
    assert _git("cat-file", "blob", entry[1]) == "scripts"


def test_documented_local_mutmut_run_checks_the_link_first() -> None:
    text = (SKILL / "pyproject.toml").read_text(encoding="utf-8")
    block = text.split("[tool.mutmut]", 1)[1]
    check = block.find(_LINK_CHECK)
    run = block.find("mutmut==3.8.0 mutmut run")
    assert check != -1, "the [tool.mutmut] local command does not check the src link"
    assert check < run, "the src link check must come before the local mutmut run"


@pytest.mark.toolkit_repo
def test_standalone_doc_names_both_vendoring_routes() -> None:
    text = (_DOCS / "standalone-skills.md").read_text(encoding="utf-8")
    section = text.split("## Vendoring the skills", 1)
    assert len(section) == 2, "docs/contributing/standalone-skills.md has no vendoring section"
    body = section[1].split("\n## ", 1)[0]
    for needle in ("standalone-skills-v<version>", "v<version>", "git archive",
                   "skills/assess/src", "mutmut"):
        assert needle in body, needle


@pytest.mark.toolkit_repo
def test_release_doc_says_what_each_tag_holds() -> None:
    text = (_DOCS / "release.md").read_text(encoding="utf-8")
    section = text.split("## What each tag holds", 1)
    assert len(section) == 2, "docs/contributing/release.md does not say what each tag holds"
    body = section[1].split("\n## ", 1)[0]
    assert "standalone-skills-v<version>" in body and "`v<version>`" in body
