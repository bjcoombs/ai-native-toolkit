"""The package whose test suite imports a focus file that sits outside any Python package (#1882).

The mutmut 3 pass groups focus files by their nearest package marker
(``mutmut3._package_root``). A script directory with no marker (``tools/report.py``,
no ``pyproject.toml``, ``setup.cfg`` or ``setup.py`` on its path or at the root) has
no package of its own, and its tests often live in a sibling package that loads it
by path. Run from the repository root, those copied tests fail on import and the
run stores a raw import error. The maintainer's rule: such a file belongs to the
package whose test suite imports it.

:func:`importing_package` finds that package. A Python test file (a test by name,
``sibling_tests.is_test_path``, that defines a ``test*`` function or ``Test*``
class) imports the file when either

- one of its imports (``import_credit.python_imports``) names the file's module:
  a dotted name that ends the file's module path (``import report`` after a
  ``sys.path`` insert), a one-part name never a standard-library module, and a
  relative import only when it resolves to the exact module; or
- a line names the file by path: its parent directory as a path segment, then
  its file name (``Path(...) / "tools" / "report.py"``, ``"tools/report.py"``),
  the matcher ``skill_script_tests`` uses for scripts tested elsewhere.

Each importing test counts for the package that holds it (``package_of``, the
nearest marker; ``""`` for a test outside every package). The package with the
most importing tests wins, ties to the first in path order; None when no test
imports the file. The walk skips VCS, environment and tool-state directories
and test data (``fixtures``), and reads at most :data:`MAX_TEST_FILES` test
files of at most :data:`MAX_FILE_BYTES` each, in sorted order, so the answer is
the same on every platform. No code runs.
"""
from __future__ import annotations

import os
import re
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from lib.run_context_types import MutationGroup
from lib.testing.import_credit import module_parts, python_imports
from lib.testing.sibling_tests import is_test_path

MAX_TEST_FILES = 5000
MAX_FILE_BYTES = 512 * 1024

_SKIP_DIRS = frozenset({
    ".git", ".assess", "mutants", "node_modules", ".venv", "venv", "__pycache__",
    ".mutmut-cache", ".tox", ".pytest_cache", ".mypy_cache", "fixtures"})
_DEFINES_TEST = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+test|^class[ \t]+Test", re.M)


def _test_files(repo_root: Path) -> list[str]:
    """Repo-relative POSIX paths of the Python test files, sorted, at most
    :data:`MAX_TEST_FILES`."""
    found: list[str] = []
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        rel_dir = Path(dirpath).relative_to(repo_root).as_posix()
        for name in filenames:
            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
            if name.endswith(".py") and is_test_path(rel):
                found.append(rel)
    return sorted(found)[:MAX_TEST_FILES]


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _imports_module(text: str, test_rel: str, module: tuple[str, ...]) -> bool:
    test_dirs = tuple(PurePosixPath(test_rel).parts[:-1])
    for exact, names in python_imports(text, test_dirs):
        for name in names:
            if exact:
                if name == module:
                    return True
            elif name and module[-len(name):] == name and not (
                    len(name) == 1 and name[0] in sys.stdlib_module_names):
                return True
    return False


def _path_pattern(rel: str) -> re.Pattern[str] | None:
    p = PurePosixPath(rel)
    if len(p.parts) < 2:
        return None  # a root file has no parent directory to anchor the name
    return re.compile(rf"[\"'/\\]{re.escape(p.parts[-2])}[\"'/\\].*?"
                      rf"(?<![\w.-]){re.escape(p.name)}(?![\w-])")


def imports_file(text: str, test_rel: str, rel: str) -> bool:
    """Whether the test file ``test_rel`` (body ``text``) imports or names ``rel``."""
    if not _DEFINES_TEST.search(text):
        return False
    module = module_parts(rel)
    if module and _imports_module(text, test_rel, module):
        return True
    pattern = _path_pattern(rel)
    return pattern is not None and any(pattern.search(line) for line in text.splitlines())


def importing_package(repo_root: Path, rel: str,
                      package_of: Callable[[str], str]) -> str | None:
    """The package (repo-relative POSIX root, ``""`` outside every package) whose
    test files import ``rel`` most often, or None when no test file imports it."""
    counts: Counter[str] = Counter()
    for test_rel in _test_files(repo_root):
        text = _read(repo_root / test_rel)
        if text is not None and imports_file(text, test_rel, rel):
            counts[package_of(test_rel)] += 1
    if not counts:
        return None
    return min(counts, key=lambda pkg: (-counts[pkg], pkg))


def unrunnable_groups(repo_root: Path, scope: list[str], package_of: Callable[[str], str],
                      root_is_package: bool, reads_config: Callable[[Path], bool],
                      ) -> tuple[list[str], list[MutationGroup]]:
    """Split ``scope`` into the files the per-package pass can run and a stated-reason
    group for each file outside any package that it cannot: one imported only by a
    package's suite (grouped under that package, whose mutmut run cannot reach a file
    above its working directory) or by no suite at all. A file a root-level suite
    imports stays in the runnable list, for the repository-root run."""
    runnable: list[str] = []
    groups: list[MutationGroup] = []
    for rel in scope:
        if root_is_package or package_of(rel):
            runnable.append(rel)
            continue
        suite = importing_package(repo_root, rel, package_of)
        if suite == "":
            runnable.append(rel)
        elif suite is None:
            groups.append({"root": ".", "config": "generated", "scope": [rel], "mutation_run": False,
                           "reason": f"{rel} is outside any Python package and no test file imports it"})
        else:
            groups.append({"root": suite, "scope": [rel], "mutation_run": False,
                           "config": "repo" if reads_config(repo_root / suite) else "generated",
                           "reason": (f"{rel} lies outside {suite}, the package whose tests import it, "
                                      f"and mutmut mutates only files inside the package it runs from")})
    return runnable, groups
