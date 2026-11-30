"""Whether each skill's scripts have tests beside them, in the skill's own folder (#1045).

A skill's scripts run with an agent's permissions every time the skill triggers, and in a skill
marketplace a skill ships on its own: only the tests in its folder travel with it. This module
lists, for each skill folder (a folder holding a ``SKILL.md`` that
``instruction_placement.skill_and_agent_files`` reads), its script files and the test files
beside them. No model is involved and no suite runs.

**Presence, not coverage.** The check records whether tests exist beside the scripts. It does not
measure how much of the scripts they cover: ``/assess`` never runs a suite, and a coverage figure
read from a report would describe some earlier run, not the commit.

The tendency it compensates for is guardrail erosion at the edge: a skill's scripts grow without
a test that would catch the change, because nothing in the folder asks for one.

**What counts.** Under the skill folder, outside the ``SKIP_DIRS`` (``tests``, ``test``,
``fixtures``, ``examples``, caches, ``node_modules``):

- a **script** is a file with a ``SCRIPT_EXTENSIONS`` suffix (``.py``, ``.sh``, ``.bash``, ``.js``,
  ``.mjs``, ``.cjs``, ``.ts``, ``.rb``) that is not itself a test file;
- a **test** (``counts_as_test``) is a file named like a test anywhere in it (``test_*.py``,
  ``*_test.py``, ``*_test.go``, ``*.test.[jt]s``, ``*.spec.[jt]s``, ``*.bats``) that, outside a
  ``tests``/``test`` folder, defines a test (``def test``, ``func Test``, ``it(``, ``@test``; #1781:
  a library module such as ``lib/testing/test_focus.py`` with no test function is a script), or a code file
  (``TEST_CODE_EXTENSIONS``) under a ``tests``/``test`` folder other than package and fixture
  plumbing (``TEST_SUPPORT_NAMES``: ``__init__.py``, ``conftest.py``, ...); nothing under test data
  (``TEST_DATA_DIRS``: fixtures, goldens, snapshots) is a test, so a README or a fixture tree
  there counts for nothing. ``body_defines_test`` is that body check alone, for a caller
  that names tests by a wider convention (the test-focus block, #1782).

A skill with scripts and no test beside them is ``untested``. **Tested elsewhere** (information
only): a test file outside the skill folder with a line that names the skill folder's name as a
path segment and, after it on the same line, one of the skill's script file names
(``"fleet" / "scripts" / "fleet.py"``, ``skills/reposync/scripts/reposync.sh``) is listed under
``tested_elsewhere``, up to ``ELSEWHERE_MAX``: files whose name, without its test affix, names a
script or the skill (``test_reposync_clone.py``) first, test-named files before helpers, then in
path order, with the number left out in ``tested_elsewhere_cut`` (#1781). It changes nothing: those
tests do not ship with the skill, so the skill still reads untested, and the report says where its tests are and to move or copy them into the folder.
``script_tested_elsewhere(repo_root, rel_path)`` asks the same question of one script, with the same
matcher, for the "does this file have a test file?" probe in ``lib.testing.sibling_tests`` (#1233):
a script tested only from the top-level ``tests/`` then reads as having a test file in
``test_focus`` and on the hotspot pages, as it does here. The probe applies no user excludes, like
the rest of ``sibling_tests``, so the two agree when ``.assess`` sets none; with excludes set, a
test under an excluded folder credits the script there but is not listed here.

Block (``skill_script_tests`` in run-context.json)::

    {"available": True,
     "skills": [{"path": str, "scripts": int, "tests": int,
                 "untested": bool | None,          # None: the skill holds no script
                 "tested_elsewhere": [str, ...],   # repository-relative, information only
                 "tested_elsewhere_cut": int}],    # matches beyond ELSEWHERE_MAX
     "skills_with_scripts": int, "skills_untested": int}

``skills`` is sorted by path. With ``scope`` (a skill unit's folder in the unit pass, or the ``--scope`` folders) only the
skills under it are listed, while ``tested_elsewhere`` still searches the whole repository. With no
skill holding a script, ``skills_with_scripts`` is 0 and the condition reads not measured
(``no_skill_scripts``), never met. Counts-only output drops the paths, or hashes them under
``--hash-paths``.

Skill script tests (#1045), presence not coverage, no model. `scan_skill_script_tests(repo_root,
scope, excludes)` lists each skill folder's scripts (`SCRIPT_EXTENSIONS`, outside `SKIP_DIRS`, not
test-named) and its tests (`counts_as_test`); a skill with scripts and no test is `untested`;
`tested_elsewhere` names outside test files that reference a script file name with the skill folder
name as a path segment (information only, up to `ELSEWHERE_MAX`). Tests:
`tests/test_skill_script_tests.py`.

**Read once per run (#1189).** The unit pass calls the scan once per skill unit, and each untested
skill needs the repository's test files. ``_outside_tests`` is cached per (repository root, HEAD,
excludes), the ``doc_staleness`` pattern, so a run reads them once however many units it scans.
``assess_fix.clear_scan_caches`` clears it with the other ``lib`` caches before a re-read.
"""
from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import TypedDict

from lib.run.run_scope import Scope
from lib.assess_config import is_user_excluded
from lib.history.git_churn import GIT_TIMEOUT_SECONDS
from lib.instructions.instruction_placement import skill_and_agent_files

SCRIPT_EXTENSIONS = frozenset({".py", ".sh", ".bash", ".js", ".mjs", ".cjs", ".ts", ".rb"})
SKIP_DIRS = frozenset({"tests", "test", "fixtures", "examples", "__pycache__", "node_modules", ".venv",
                       ".pytest_cache", ".mypy_cache", ".ruff_cache", ".git"})
TEST_DIRS = frozenset({"tests", "test"})
# A file under a tests folder is a test only when it is code, outside fixtures and goldens:
# a README, a fixture tree or a golden JSON there is test data, not a test.
TEST_CODE_EXTENSIONS = SCRIPT_EXTENSIONS | {".go", ".bats", ".tsx", ".jsx"}
TEST_DATA_DIRS = frozenset({"fixtures", "golden", "goldens", "data", "snapshots", "__snapshots__"})
# Package and fixture plumbing under a tests folder: on its own it tests nothing.
TEST_SUPPORT_NAMES = frozenset({"__init__.py", "conftest.py", "setup.py", "jest.config.js", "jest.config.ts",
                                "vitest.config.ts", "vitest.config.js"})
# Folders the repository-wide walk never enters.
WALK_SKIP = frozenset({".git", "node_modules", ".venv", "__pycache__", ".pytest_cache", ".mypy_cache",
                       ".ruff_cache", "dist", "build"})
ELSEWHERE_MAX = 3
_TEST_NAME = re.compile(r"^(test_.+\.py|.+_test\.(py|go)|.+\.(test|spec)\.[cm]?[jt]sx?|.+\.bats)$")
_READ_MAX_BYTES = 512_000  # a test file larger than this is not read for references
# What a test-named file outside a tests folder must hold to count as a test (#1781), by suffix:
# a pytest or unittest function or method, a Go test, a Jest/Vitest/Mocha block, a Bats case.
_DEFINES_TEST = {
    ".py": re.compile(r"^[ \t]*(?:async[ \t]+)?def[ \t]+test(?:_|[A-Z0-9]|[ \t]*\()", re.MULTILINE),
    ".go": re.compile(r"^func[ \t]+(?:Test|Benchmark|Fuzz|Example)", re.MULTILINE),
    ".bats": re.compile(r"^[ \t]*@test\b", re.MULTILINE),
}
_JS_DEFINES_TEST = re.compile(r"(?<![.\w$])(?:test|it|describe)(?:\.\w+)?[ \t]*\(")
_JS_SUFFIXES = frozenset({".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx"})
# The affixes stripped from a test file's name before ranking it against the script and skill names.
_TEST_AFFIX = re.compile(r"^test_|_test$")  # applied to the name before its first dot


class SkillTests(TypedDict):
    path: str  # the skill folder, repository-relative
    scripts: int
    tests: int
    untested: bool | None  # None: the skill holds no script
    tested_elsewhere: list[str]
    tested_elsewhere_cut: int  # matches beyond ELSEWHERE_MAX, left out of tested_elsewhere


class SkillScriptTestsBlock(TypedDict):
    """``run-context.json`` ``skill_script_tests`` (see the module doc)."""

    available: bool
    skills: list[SkillTests]
    skills_with_scripts: int
    skills_untested: int


def is_test_file(rel: PurePosixPath) -> bool:
    """A test by name (``test_*.py`` and the like), or a code file under a ``tests``/``test`` folder
    outside its test data (``TEST_DATA_DIRS``)."""
    folders = rel.parts[:-1]
    if any(part in TEST_DATA_DIRS for part in folders):
        return False
    if _TEST_NAME.match(rel.name):
        return True
    return (rel.suffix in TEST_CODE_EXTENSIONS and rel.name not in TEST_SUPPORT_NAMES
            and any(part in TEST_DIRS for part in folders))


def _defines_test(rel: PurePosixPath, text: str) -> bool:
    pattern = _DEFINES_TEST.get(rel.suffix, _JS_DEFINES_TEST)
    return pattern.search(text) is not None


def body_defines_test(path: Path, rel: PurePosixPath) -> bool | None:
    """Whether the file at ``path`` defines a test, by the ``counts_as_test`` body patterns
    for ``rel``'s suffix (#1782). ``None`` when no pattern covers the suffix (``.java``,
    ``.rb``) or the file is unreadable or too large to read: the caller keeps its name's
    verdict."""
    if rel.suffix not in _DEFINES_TEST and rel.suffix not in _JS_SUFFIXES:
        return None
    try:
        if path.stat().st_size > _READ_MAX_BYTES:
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return _defines_test(rel, text)


def counts_as_test(path: Path, rel: PurePosixPath, text: str | None = None) -> bool:
    """``is_test_file``, except that a file named like a test outside a ``tests``/``test`` folder
    counts only when it defines a test (#1781): ``lib/testing/test_focus.py``, a library module
    with no test function, is a script. ``rel`` decides the folder rules, ``path`` is the file
    read; ``text`` is its content when the caller has read it. An unreadable or oversized file
    keeps the name's verdict."""
    if not is_test_file(rel):
        return False
    if any(part in TEST_DIRS for part in rel.parts[:-1]):
        return True
    if text is None:
        try:
            if path.stat().st_size > _READ_MAX_BYTES:
                return True
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return True
    return _defines_test(rel, text)


def _files(folder: Path, dirs: set[str], pats: list[str], repo: Path) -> Iterator[Path]:
    """The files under ``folder``, pruning ``WALK_SKIP`` and excluded folders as it walks."""
    for here, subdirs, names in os.walk(folder):
        base = Path(here)
        subdirs[:] = sorted(d for d in subdirs if d not in WALK_SKIP and not (base / d).is_symlink()
                            and not is_user_excluded((base / d).relative_to(repo), dirs, pats))
        for name in sorted(names):
            path = base / name
            if path.is_file() and not path.is_symlink() and not is_user_excluded(path.relative_to(repo), dirs, pats):
                yield path


def _count(folder: Path, repo: Path, dirs: set[str], pats: list[str]) -> tuple[list[str], int]:
    """The skill's script file names and its test count."""
    scripts: list[str] = []
    tests = 0
    for path in _files(folder, dirs, pats, repo):
        rel = PurePosixPath(path.relative_to(folder).as_posix())
        if counts_as_test(path, rel):
            tests += 1
        elif path.suffix in SCRIPT_EXTENSIONS and not any(p in SKIP_DIRS for p in rel.parts[:-1]):
            scripts.append(path.name)
    return scripts, tests


def _head(repo: Path) -> str | None:
    """HEAD's sha, the cache key of the test-file index; None outside git or on failure."""
    try:
        return subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True,
                              encoding="utf-8", check=False, timeout=GIT_TIMEOUT_SECONDS).stdout.strip() or None
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None


def _outside_tests(repo: Path, dirs: set[str], pats: list[str]) -> tuple[tuple[Path, tuple[str, ...]], ...]:
    """Every test file in the repository with its lines, read once per run (see the module doc)."""
    return _test_index(repo, _head(repo), frozenset(dirs), tuple(pats))


@lru_cache(maxsize=4)
def _test_index(repo: Path, head: str | None, dirs: frozenset[str],
                pats: tuple[str, ...]) -> tuple[tuple[Path, tuple[str, ...]], ...]:
    """The test-file index, built once per (repository, HEAD, excludes)."""
    out: list[tuple[Path, tuple[str, ...]]] = []
    for path in _files(repo, set(dirs), list(pats), repo):
        rel = PurePosixPath(path.relative_to(repo).as_posix())
        if not is_test_file(rel):
            continue
        try:
            if path.stat().st_size > _READ_MAX_BYTES:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if counts_as_test(path, rel, text):
            out.append((path, tuple(text.splitlines())))
    return tuple(out)


def _names_subject(path: Path, subjects: frozenset[str]) -> bool:
    """Whether a test file's name, without its test affix, names a script or the skill as whole
    ``_``-separated tokens (``test_reposync_clone.py`` for ``reposync.sh``; ``test_runner.py`` does
    not name ``run.sh``)."""
    stem = _TEST_AFFIX.sub("", path.name.split(".", 1)[0]).lower().replace("-", "_")
    return any(re.search(rf"(?:^|_){re.escape(subject)}(?:_|$)", stem) for subject in subjects)


def _elsewhere(repo: Path, folder: Path, scripts: list[str],
               outside: tuple[tuple[Path, tuple[str, ...]], ...], limit: int = ELSEWHERE_MAX) -> tuple[list[str], int]:
    """Outside test files with a line that names one of ``scripts`` after the skill folder's name
    as a path segment (``"fleet" / "scripts" / "fleet.py"``, ``skills/reposync/scripts/reposync.sh``),
    those named for a script or the skill first, test-named files before helpers, then in path
    order, cut at ``limit``; and how many
    were cut (#1781)."""
    name = re.escape(folder.name)
    alternatives = "|".join(re.escape(s) for s in sorted(set(scripts)))
    path_like = re.compile(rf"[\"'/\\]{name}[\"'/\\].*?(?<![\w.-])(?:{alternatives})(?![\w-])")
    subjects = frozenset(s.lower().replace("-", "_") for s in
                         [folder.name, *(PurePosixPath(script).stem for script in scripts)] if s)
    found = [path for path, lines in outside
             if not path.is_relative_to(folder) and any(path_like.search(line) for line in lines)]
    ranked = sorted(found, key=lambda p: (not _names_subject(p, subjects), _TEST_NAME.match(p.name) is None,
                                          p.relative_to(repo).as_posix()))
    return [p.relative_to(repo).as_posix() for p in ranked[:limit]], max(0, len(ranked) - limit)


def _skill_folder_of(repo: Path, rel_path: str) -> Path | None:
    """The nearest folder above ``rel_path`` that holds a ``SKILL.md``, inside ``repo``, or None."""
    rel = PurePosixPath(rel_path)
    if rel.is_absolute() or ".." in rel.parts:
        return None  # never a folder outside the repository
    for parent in rel.parents:
        if parent == PurePosixPath("."):
            return None
        folder = repo.joinpath(*parent.parts)
        if (folder / "SKILL.md").is_file():
            return folder
    return None


def script_tested_elsewhere(repo_root: Path, rel_path: str) -> bool:
    """True when ``rel_path`` is one of a skill folder's scripts and a test file outside that folder
    names it, by the matcher behind ``tested_elsewhere`` (#1233). ``test_focus`` and the hotspot
    pages read it through ``sibling_tests.has_sibling_test``, so a script tested from the top-level
    ``tests/`` reads as having a test file there too. A script whose file name another script in the
    same skill folder shares gets no credit, since the matcher keys on the name. Never raises."""
    try:
        repo = repo_root.resolve()
        folder = _skill_folder_of(repo, rel_path)
        if folder is None:
            return False
        rel = PurePosixPath(Path(rel_path).relative_to(folder.relative_to(repo)).as_posix())
        if (rel.suffix not in SCRIPT_EXTENSIONS or counts_as_test(repo / rel_path, rel)
                or any(p in SKIP_DIRS for p in rel.parts[:-1])):
            return False
        scripts, _tests = _count(folder, repo, set(), [])
        if scripts.count(rel.name) > 1:
            return False  # the matcher keys on the name: it cannot say which same-named script a test names
        return bool(_elsewhere(repo, folder, [rel.name], _outside_tests(repo, set(), []), limit=1)[0])
    except (OSError, ValueError):
        return False


def _skill_folders(repo: Path, scope: Scope | None, excludes: tuple[set[str], list[str]] | None) -> list[Path]:
    return sorted({p.parent.resolve() for p, kind in skill_and_agent_files(repo, None, excludes)
                   if kind == "skill" and (scope is None or scope.contains(p))})


def scan_skill_script_tests(
    repo_root: Path, scope: Scope | None = None, excludes: tuple[set[str], list[str]] | None = None,
) -> SkillScriptTestsBlock:
    """Build the ``skill_script_tests`` block (see the module doc)."""
    repo = repo_root.resolve()
    dirs, pats = excludes or (set(), [])
    folders = _skill_folders(repo, scope, excludes)
    outside: tuple[tuple[Path, tuple[str, ...]], ...] | None = None
    skills: list[SkillTests] = []
    for folder in folders:
        scripts, tests = _count(folder, repo, dirs, pats)
        untested = None if not scripts else tests == 0
        elsewhere: list[str] = []
        cut = 0
        if untested:
            if outside is None:  # only when some skill needs it; cached across the run's scans
                outside = _outside_tests(repo, dirs, pats)
            elsewhere, cut = _elsewhere(repo, folder, scripts, outside)
        skills.append(SkillTests(path=folder.relative_to(repo).as_posix(), scripts=len(scripts), tests=tests,
                                 untested=untested, tested_elsewhere=elsewhere, tested_elsewhere_cut=cut))
    return SkillScriptTestsBlock(
        available=True, skills=skills,
        skills_with_scripts=sum(s["untested"] is not None for s in skills),
        skills_untested=sum(s["untested"] is True for s in skills))
