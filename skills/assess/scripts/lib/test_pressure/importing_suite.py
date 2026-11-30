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
  relative import only when it resolves to the exact module (a name never counts
  in a package that holds a module ending with it: ``import utils`` or ``from lib
  import util`` there means its own ``utils.py`` or ``lib/util.py``); or
- a line names the file by path: its parent directory as a path segment, then
  its file name (``Path(...) / "tools" / "report.py"``, ``"tools/report.py"``),
  the matcher ``skill_script_tests`` uses for scripts tested elsewhere.

Each importing test counts for the package that holds it (``package_of``, the
nearest marker; ``""`` for a test outside every package). The package with the
most importing tests wins (a root-level importer always does, since only the
root run can measure the file), ties to the first in path order, and the first of its
tests is named in the group's reason so the claim can be checked; None when no
test imports the file. The tests are read once per pass (:func:`load_corpus`). The walk skips VCS, environment and tool-state directories
and test data (``fixtures``), and reads at most :data:`MAX_TEST_FILES` test
files of at most :data:`MAX_FILE_BYTES` each, in sorted order, so the answer is
the same on every platform. No code runs.
"""
from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import NamedTuple

from lib.run_context_types import MutationGroup
from lib.testing.import_credit import module_parts, python_imports
from lib.testing.sibling_tests import is_test_path

MAX_TEST_FILES = 5000
MAX_FILE_BYTES = 512 * 1024

_SKIP_DIRS = frozenset({
    ".git", ".assess", "mutants", "node_modules", ".venv", "venv", "__pycache__",
    ".mutmut-cache", ".tox", ".pytest_cache", ".mypy_cache", "fixtures"})
_DEFINES_TEST = re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+test|^class[ \t]+Test", re.M)



class TestCorpus(NamedTuple):
    """The repository's Python test files with their text, and every Python module path
    by stem, read once per pass however many focus files ask."""

    tests: list[tuple[str, str]]
    modules: dict[str, list[str]]


def load_corpus(repo_root: Path) -> TestCorpus:
    """One walk: the test files (sorted, at most :data:`MAX_TEST_FILES`, each read once)
    and the module index the own-module rule reads."""
    test_paths: list[str] = []
    modules: dict[str, list[str]] = {}
    for dirpath, dirnames, filenames in os.walk(repo_root):
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS)
        rel_dir = Path(dirpath).relative_to(repo_root).as_posix()
        for name in filenames:
            if not name.endswith(".py"):
                continue
            rel = name if rel_dir == "." else f"{rel_dir}/{name}"
            if is_test_path(rel):
                test_paths.append(rel)
            else:
                parts = module_parts(rel)
                if parts:
                    modules.setdefault(parts[-1], []).append(rel)
    tests = [(t, text) for t in sorted(test_paths)[:MAX_TEST_FILES]
             if (text := _read(repo_root / t)) is not None]
    return TestCorpus(tests, modules)


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _own_module(name: tuple[str, ...], rel: str, pkg: str, test_rel: str,
                modules: dict[str, list[str]]) -> bool:
    """Whether an ``import`` of the dotted ``name`` in the test means a module of its own
    rather than ``rel``: in a package, any other module inside it whose module path ends
    with ``name`` (``from lib import util`` and its ``lib/util.py``); for a root-level test
    (no package), only one whose import root is beside the test or the repository root,
    since a same-named module in an unrelated directory is no nearer than ``rel``."""
    test_dir = PurePosixPath(test_rel).parent.parts
    for m in modules.get(name[-1], []):
        parts = module_parts(m)
        if m == rel or parts[-len(name):] != name:
            continue
        if m.startswith(f"{pkg}/") if pkg else parts[:-len(name)] in (test_dir, ()):
            return True
    return False


def _imports_module(text: str, test_rel: str, rel: str, pkg: str,
                    modules: dict[str, list[str]]) -> bool:
    module = module_parts(rel)
    if not module:
        return False
    test_dirs = tuple(PurePosixPath(test_rel).parts[:-1])
    for exact, names in python_imports(text, test_dirs):
        for name in names:
            if exact:
                if name == module:
                    return True
            elif not name or module[-len(name):] != name:
                continue
            elif not ((len(name) == 1 and name[0] in sys.stdlib_module_names)
                      or _own_module(name, rel, pkg, test_rel, modules)):
                return True
    return False


def _path_pattern(rel: str) -> re.Pattern[str] | None:
    p = PurePosixPath(rel)
    if len(p.parts) < 2:
        return None  # a root file has no parent directory to anchor the name
    return re.compile(rf"[\"'/\\]{re.escape(p.parts[-2])}[\"'/\\].*?"
                      rf"(?<![\w.-]){re.escape(p.name)}(?![\w-])")


def imports_file(text: str, test_rel: str, rel: str, pkg: str = "",
                 modules: dict[str, list[str]] | None = None) -> bool:
    """Whether the test file ``test_rel`` (body ``text``, in package ``pkg``) imports or
    names ``rel``. An import does not count when ``pkg`` holds a module ending with that
    name (``modules``, by stem): ``import utils`` in a package with its own ``utils.py``."""
    if not _DEFINES_TEST.search(text):
        return False
    if _imports_module(text, test_rel, rel, pkg, modules or {}):
        return True
    pattern = _path_pattern(rel)
    return pattern is not None and any(pattern.search(line) for line in text.splitlines())


def importing_package(repo_root: Path, rel: str, package_of: Callable[[str], str],
                      corpus: TestCorpus | None = None) -> tuple[str, str] | None:
    """The package (repo-relative POSIX root, ``""`` outside every package) whose test
    files import ``rel`` most often (the root, ``""``, whenever a root-level test does),
    with the first of those tests in path order; None
    when no test file imports it. ``corpus`` (:func:`load_corpus`) is read when absent."""
    corpus = corpus or load_corpus(repo_root)
    found: dict[str, list[str]] = {}
    for test_rel, text in corpus.tests:
        pkg = package_of(test_rel)
        if imports_file(text, test_rel, rel, pkg, corpus.modules):
            found.setdefault(pkg, []).append(test_rel)
    if not found:
        return None
    # a root-level importer wins outright: its root run can measure the file, which a
    # sibling package's group never does
    best = "" if "" in found else min(found, key=lambda pkg: (-len(found[pkg]), pkg))
    return best, found[best][0]


def unrunnable_groups(repo_root: Path, scope: list[str], package_of: Callable[[str], str],
                      root_is_package: bool, reads_config: Callable[[Path], bool],
                      ) -> tuple[list[str], list[MutationGroup]]:
    """Split ``scope`` into the files the per-package pass can run and stated-reason
    groups for the files outside any package that it cannot: those imported only by a
    package's suite (one group per package, whose mutmut run cannot reach a file above
    its working directory; the reason names a test that imports each) and those
    imported by no suite (one root group). A file a root-level suite imports stays in
    the runnable list, for the repository-root run. The tests are read once."""
    runnable: list[str] = []
    scope = [PurePosixPath(Path(f).as_posix()).as_posix() for f in scope]
    outside = [rel for rel in scope if not (root_is_package or package_of(rel))]
    corpus = load_corpus(repo_root) if outside else None
    by_suite: dict[str, list[tuple[str, str]]] = {}
    orphans: list[str] = []
    for rel in scope:
        if rel not in outside:
            runnable.append(rel)
            continue
        hit = importing_package(repo_root, rel, package_of, corpus)
        if hit is None:
            orphans.append(rel)
        elif hit[0] == "":
            runnable.append(rel)
        else:
            by_suite.setdefault(hit[0], []).append((rel, hit[1]))
    groups: list[MutationGroup] = []
    for suite, files in by_suite.items():
        named = "; ".join(f"{rel} (imported by {test})" for rel, test in files)
        groups.append({"root": suite, "scope": [rel for rel, _ in files], "mutation_run": False,
                       "config": "repo" if reads_config(repo_root / suite) else "generated",
                       "reason": (f"{named} {'lies' if len(files) == 1 else 'lie'} outside {suite}, the package whose tests import it, "
                                  f"and mutmut mutates only files inside the package it runs from")})
    if orphans:
        groups.append({"root": ".", "config": "generated", "scope": orphans, "mutation_run": False,
                       "reason": f"{', '.join(orphans)}: outside any Python package, and no test file was found that imports it (by module or by path)"})
    return runnable, groups
