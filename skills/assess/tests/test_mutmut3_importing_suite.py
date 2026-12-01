"""A focus file outside any Python package is placed by the suite that imports it (#1882).

The fixture is a script directory with no package marker (``tools/report.py``) whose
tests sit in a sibling package (``suite/``, with a ``pyproject.toml``). Grouped by
nearest package marker alone, the file fell back to the repository root with a
generated config, the copied tests could not import their own helpers, and the run
stored a raw import error. The pass now keeps the root run when a root-level test
imports the file; when only a sibling package's tests do, it records a group rooted at
that package that is not run, with a stated reason; with no importing suite, a root
group that is not run, with a stated reason. mutmut itself is faked: these tests read the grouping and the
stored reason, never a real mutation run.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import lib.test_pressure as tp
from lib.test_pressure import importing_suite, mutation, mutmut3
from lib.test_pressure import run_bounded_mutation

_IMPORT_ERROR = ("ImportError while loading conftest\n"
                 "E   ModuleNotFoundError: No module named 'suite_support'\n")

_LOADS_BY_PATH = (
    "import importlib.util\nfrom pathlib import Path\n\n"
    "SCRIPT = Path(__file__).resolve().parents[2] / \"tools\" / \"report.py\"\n\n\n"
    "def test_report_loads() -> None:\n    assert SCRIPT.is_file()\n")

_IMPORTS_BY_NAME = (
    "import sys\nfrom pathlib import Path\n\n"
    "sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))\n"
    "import report  # noqa: E402\n\n\n"
    "def test_total() -> None:\n    assert report.total([1, 2]) == 3\n")

_UNRELATED = "def test_other() -> None:\n    assert True\n"


def _write(root: Path, rel: str, text: str = "") -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


def _fixture(root: Path, test_body: str, suite_pyproject: str = "[project]\nname = 'suite'\n") -> None:
    _write(root, "tools/report.py", "def total(xs):\n    return sum(xs)\n")
    _write(root, "suite/pyproject.toml", suite_pyproject)
    _write(root, "suite/suite_support.py", "")
    _write(root, "suite/tests/test_report.py", test_body)


def _fake_mutmut(runs: list[Path]):
    """``mutmut run`` fails its baseline on an import error, as the copied tests did."""
    real_run = subprocess.run

    def run(cmd, **kwargs):
        if cmd[0] == "git":
            return real_run(cmd, **kwargs)
        runs.append(Path(kwargs["cwd"]))
        return subprocess.CompletedProcess(cmd, 1, stdout="failed to collect stats\n",
                                           stderr=_IMPORT_ERROR)
    return run


def _as_mutmut3(monkeypatch, runs: list[Path]) -> None:
    monkeypatch.setattr(tp.shutil, "which", lambda t: "/usr/bin/" + t)
    monkeypatch.setattr(mutation, "_mutmut_major", lambda _exe: 3)
    monkeypatch.setattr(mutmut3, "_resolve_runner", lambda *_a: ("path", ("mutmut",)))
    monkeypatch.setattr(tp.subprocess, "run", _fake_mutmut(runs))


def test_script_tested_from_a_sibling_package_groups_under_that_package(
        tmp_path: Path, monkeypatch) -> None:
    _fixture(tmp_path, _LOADS_BY_PATH)
    runs: list[Path] = []
    _as_mutmut3(monkeypatch, runs)

    r = run_bounded_mutation(tmp_path, hot_files=["tools/report.py"], opt_in=True)

    assert r["mutation_run"] is False
    assert runs == []  # nothing a run under the importing suite could mutate
    [group] = r["groups"]
    assert (group["root"], group["config"], group["scope"]) == (
        "suite", "generated", ["tools/report.py"])
    assert group["reason"] == r["reason"] == (
        "tools/report.py (imported by suite/tests/test_report.py) lies outside suite, "
        "the package whose tests import it, "
        "and mutmut mutates only files inside the package it runs from")
    assert "ModuleNotFoundError" not in r["reason"]


def test_sibling_package_with_its_own_config_is_recorded_as_repo(
        tmp_path: Path, monkeypatch) -> None:
    _fixture(tmp_path, _IMPORTS_BY_NAME,
             "[project]\nname = 'suite'\n\n[tool.mutmut]\nsource_paths = ['src']\n")
    runs: list[Path] = []
    _as_mutmut3(monkeypatch, runs)

    r = run_bounded_mutation(tmp_path, hot_files=["tools/report.py"], opt_in=True)

    assert runs == []
    assert [(g["root"], g["config"]) for g in r["groups"]] == [("suite", "repo")]
    assert r["reason"].startswith("tools/report.py (imported by suite/tests/test_report.py) lies outside suite, ")


def test_no_importing_suite_is_a_stated_reason_not_a_run(
        tmp_path: Path, monkeypatch) -> None:
    _fixture(tmp_path, _UNRELATED)
    runs: list[Path] = []
    _as_mutmut3(monkeypatch, runs)

    r = run_bounded_mutation(tmp_path, hot_files=["tools/report.py"], opt_in=True)

    assert runs == []
    assert r["mutation_run"] is False
    assert [(g["root"], g["scope"]) for g in r["groups"]] == [(".", ["tools/report.py"])]
    assert r["reason"] == ("tools/report.py: outside any Python package, and no "
                           "test file was found that imports it (by module or by path)")


def test_a_root_suite_that_imports_the_file_keeps_the_root_run(
        tmp_path: Path, monkeypatch) -> None:
    """No package marker anywhere and a root-level test importing the file: the
    repository-root run with a generated config stands, as before."""
    _write(tmp_path, "tools/report.py", "def total(xs):\n    return sum(xs)\n")
    _write(tmp_path, "tests/test_report.py", _IMPORTS_BY_NAME.replace("parents[2]", "parents[1]"))
    runs: list[Path] = []
    _as_mutmut3(monkeypatch, runs)

    r = run_bounded_mutation(tmp_path, hot_files=["tools/report.py"], opt_in=True)

    assert [(g["root"], g["config"]) for g in r["groups"]] == [(".", "generated")]
    assert len(runs) == 1


def test_importing_package_prefers_the_suite_with_most_importers(tmp_path: Path) -> None:
    _fixture(tmp_path, _LOADS_BY_PATH)
    _write(tmp_path, "suite/tests/test_report_more.py", _IMPORTS_BY_NAME)
    _write(tmp_path, "other/pyproject.toml", "[project]\nname = 'other'\n")
    _write(tmp_path, "other/tests/test_report.py", _LOADS_BY_PATH)

    found = importing_suite.importing_package(
        tmp_path, "tools/report.py", lambda rel: mutmut3._package_root(tmp_path, rel))

    assert found == ("suite", "suite/tests/test_report.py")


def test_a_stdlib_name_or_a_helper_never_counts_as_importing(tmp_path: Path) -> None:
    """``import json`` is not ``tools/json.py``, and a file that defines no test is
    not a suite."""
    _write(tmp_path, "tools/json.py", "")
    _write(tmp_path, "suite/pyproject.toml", "[project]\nname = 'suite'\n")
    _write(tmp_path, "suite/tests/test_codec.py", "import json\n\n\ndef test_x() -> None:\n    pass\n")
    _write(tmp_path, "suite/tests/helpers_test_data.py", "import json\n")

    assert importing_suite.importing_package(
        tmp_path, "tools/json.py", lambda rel: mutmut3._package_root(tmp_path, rel)) is None


def test_a_bare_import_of_the_packages_own_module_is_not_the_outside_file(tmp_path: Path) -> None:
    """``import report`` in a package holding its own ``report.py`` means that module."""
    _fixture(tmp_path, _IMPORTS_BY_NAME)
    _write(tmp_path, "suite/report.py", "")

    assert importing_suite.importing_package(
        tmp_path, "tools/report.py", lambda rel: mutmut3._package_root(tmp_path, rel)) is None


def test_files_imported_by_one_suite_share_one_group(tmp_path: Path, monkeypatch) -> None:
    _fixture(tmp_path, _LOADS_BY_PATH)
    _write(tmp_path, "tools/extra.py", "")
    _write(tmp_path, "suite/tests/test_extra.py",
           "EXTRA = '../tools/extra.py'\n\n\ndef test_extra() -> None:\n    pass\n")
    runs: list[Path] = []
    _as_mutmut3(monkeypatch, runs)

    r = run_bounded_mutation(tmp_path, hot_files=["tools/report.py", "tools/extra.py"], opt_in=True)

    assert runs == []
    assert [(g["root"], g["scope"]) for g in r["groups"]] == [
        ("suite", ["tools/report.py", "tools/extra.py"])]
    assert r["reason"].startswith(
        "tools/report.py (imported by suite/tests/test_report.py); "
        "tools/extra.py (imported by suite/tests/test_extra.py) lie outside suite, ")


def test_a_same_named_module_elsewhere_does_not_hide_a_root_suite(tmp_path: Path) -> None:
    """A root-level test's ``import report`` still means ``tools/report.py`` when an
    unrelated ``other/report.py`` exists; one beside the test would shadow it."""
    _write(tmp_path, "tools/report.py", "")
    _write(tmp_path, "other/report.py", "")
    _write(tmp_path, "tests/test_report.py", _IMPORTS_BY_NAME.replace("parents[2]", "parents[1]"))

    def package_of(rel: str) -> str:
        return mutmut3._package_root(tmp_path, rel)

    assert importing_suite.importing_package(tmp_path, "tools/report.py", package_of) == (
        "", "tests/test_report.py")
    _write(tmp_path, "tests/report.py", "")
    assert importing_suite.importing_package(tmp_path, "tools/report.py", package_of) is None


def test_a_root_level_importer_wins_over_a_larger_sibling_suite(tmp_path: Path) -> None:
    """Only the root run can measure the file, so one root-level importer beats two in
    a sibling package."""
    _fixture(tmp_path, _LOADS_BY_PATH)
    _write(tmp_path, "suite/tests/test_report_more.py", _LOADS_BY_PATH)
    _write(tmp_path, "tests/test_report.py", _IMPORTS_BY_NAME.replace("parents[2]", "parents[1]"))

    assert importing_suite.importing_package(
        tmp_path, "tools/report.py", lambda rel: mutmut3._package_root(tmp_path, rel)) == (
        "", "tests/test_report.py")


def test_a_backslash_scope_entry_is_read_as_its_posix_path(tmp_path: Path) -> None:
    _write(tmp_path, "pkg/setup.py", "")
    _write(tmp_path, "pkg/calc.py", "")

    runnable, groups = importing_suite.unrunnable_groups(
        tmp_path, [str(Path("pkg") / "calc.py")], lambda rel: mutmut3._package_root(tmp_path, rel),
        False, mutmut3._mutmut3_reads_config)

    assert (runnable, groups) == (["pkg/calc.py"], [])


def test_a_dotted_import_of_the_packages_own_module_is_not_the_outside_file(tmp_path: Path) -> None:
    """``from lib import util`` in a package with its own ``lib/util.py`` is not
    ``tools/lib/util.py``."""
    _write(tmp_path, "tools/lib/util.py", "")
    _write(tmp_path, "pkg/pyproject.toml", "[project]\nname = 'pkg'\n")
    _write(tmp_path, "pkg/lib/util.py", "")
    _write(tmp_path, "pkg/tests/test_a.py", "from lib import util\n\n\ndef test_a() -> None:\n    pass\n")

    assert importing_suite.importing_package(
        tmp_path, "tools/lib/util.py", lambda rel: mutmut3._package_root(tmp_path, rel)) is None
