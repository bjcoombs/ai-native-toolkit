"""The one home for test-file naming conventions and the sibling-test probe.

Three consumers ask "does this file have a test file?" and must answer the same
way in one run: the hotspot wiki page (`run_wiki._has_sibling_test`, the
``Has test file`` row), the E2 test-to-code map (`keyhole_signals`), and the
test-focus signal (`test_focus`). Each used to carry its own copy of the idiom
list, and the copies drifted: a Java ``src/FooTest.java`` credited ``Foo.java``
on the hotspot page while the focus table called the same file ``unsupported``.
The conventions live here once so a new idiom lands in every consumer at once.

Names are per-extension (``foo_test.go`` for ``foo.go``) with one
cross-extension rule: a bats suite ``foo.bats`` is the test of ``foo.sh`` or an
extensionless ``foo`` script, and any ``*.bats`` file is a test.

Layers, narrowest first:

- :func:`sibling_test_names` / :func:`is_test_path` - pure name rules.
- :func:`find_colocated_test` - the test beside the source or in an adjacent
  ``__tests__/`` / ``tests/`` / ``test/`` / ``spec/`` directory. E2 uses this
  layer alone: its evidence is "co-located AND co-committed", so a far-away
  mirror tree is out of its scope by definition.
- :func:`sibling_test_match` - co-location, then a ``tests/`` / ``test/`` /
  ``spec/`` tree at any ancestor mirroring the source path (``MATCH_DIRECT``),
  then a conventionally named test anywhere in the repository that shares a
  directory with the source (``MATCH_BASENAME``: parallel trees such as
  ``app/unit-tests/`` or Dart's ``test/unit/`` that do not mirror the path),
  then a test file that imports the source (``MATCH_IMPORT``: a large test
  split by concern into ``test_foo_<family>.py`` files, none named after
  ``foo.py``; the scan lives in :mod:`lib.testing.import_credit`), then, for a
  skill's script only, a test file outside the skill folder that names it
  (``MATCH_ELSEWHERE``: ``tests/test_reposync.py`` for
  ``skills/reposync/scripts/reposync.sh``, by the ``tested_elsewhere`` matcher of
  :mod:`lib.skill_script_tests`, so the two checks agree in one run, #1233), then
  a bounded flat tree holding the bare name (``MATCH_FLAT``, weaker).
- :func:`has_sibling_test` - the yes/no/unknown verdict the hotspot page and the
  focus signal both read, with a flat-only match dropped for a bare name that
  more than one hot file shares (:func:`shared_name_keys`).

The basename tier reads a :class:`TestIndex` of the repository's files, built
once per run by :func:`build_test_index` (``git ls-files`` when the root is a
git repository, a pruned walk otherwise; built-in excluded trees such as
``node_modules`` and ``tests/fixtures`` skipped). A test found this way belongs
to the same-named source whose directory shares the deepest common ancestor
with it; a tie across sources (two ``index.js`` equally close, or a ``run.sh``
and an extensionless ``run`` equally close to one ``run.bats``) credits none, and
a common ancestor of only the repository root credits nothing. A non-git walk
past :data:`MAX_INDEX_FILES`, or one that cannot read a directory, yields an
empty index, so the tier credits nothing.

Two stated limits of the basename tier:

- Existence differs by tier. The co-located, mirrored and flat tiers probe a
  named path with ``is_file()``, so an untracked test beside the source counts.
  The basename tier needs a repository-wide listing, and in a git repository
  that listing is ``git ls-files``: it leaves out build output and untracked
  scratch, which a disk walk would index as evidence. An untracked parallel
  test is therefore invisible to it.
- A helper module whose name matches a test convention (``test_utils.py`` in
  ``pkg/b/helpers/``) is indexed as a test with no same-named source to compete
  for it, so it credits a lone ``utils.py`` elsewhere under the same directory.
  In a single-package layout (everything under one ``src/``) that directory is
  the whole package, and the rivals count carries the precision alone. The
  credit is ``sibling_test_only``, which sends the file to mutation testing,
  where a helper that tests nothing shows up as all-surviving mutants.

The import tier reads the same index: its test and source lists are the ones
the basename tier keys, so the built-in excludes and the tracked-files rule
apply to it unchanged, and the files are read only when a probe reaches it.

Inward-only: stdlib plus ``lib.history.git_churn`` / ``lib.docs.doc_graph`` /
``lib.testing.import_credit`` / ``lib.skill_script_tests``, imports no orchestrator.
Beyond the index and the skill tier's test-file read (cached per run in
:mod:`lib.skill_script_tests`), file I/O is existence checks (``is_file`` /
``is_dir``) bounded by :data:`MAX_ANCESTOR_LEVELS`. Never raises.

The one sibling-test resolver. Holds the test-file naming idioms (`<stem>_test`,
`.test`, `.spec`, `_spec`, `test_<stem>`, `<stem>Test`, `<stem>Tests`, with a
hyphenated stem also matched as underscores, plus the one cross-extension rule
from issue #593: `<stem>.bats` for a `.sh` or extensionless script, and any
`*.bats` file is a test; `run.sh` and an extensionless `run` share the flat
key `run.bats` and are rivals for a parallel-tree `run.bats`, issue #635), the adjacent test directories
(`__tests__/` / `tests/` / `test/` / `spec/`), and the is-this-a-test rule, plus a
layered probe: `find_colocated_test` (beside the source or in an adjacent test
directory), `sibling_test_match` (then a `tests/` / `test/` / `spec/` tree at any
ancestor mirroring the source path, then a conventionally named test anywhere in
the repository - a parallel tree such as `app/unit-tests/` or Dart's
`test/unit/` - then a test file that imports the source (`import_credit.py`), then for a
skill's script a test outside the skill folder naming it (`skill_script_tests`, #1233), then a flat
tree within two components),
and `has_sibling_test` (the yes/no/unknown verdict, dropping a flat-only match
on a bare name more than one hot file shares). Three consumers read it and must
agree in one run: the hotspot page's `Has test file` row
(`run_wiki._has_sibling_test`), the E2 test-to-code map
(`keyhole_signals._find_sibling_test`, co-location layer only, since E2 means
co-located and co-committed), and the `test_focus` signal. The parallel-tree
(basename) tier reads a `TestIndex` built once per run by `build_test_index`
(`git ls-files`, or a walk pruned of `doc_graph.EXCLUDE_DIRS` outside git): a
test belongs to the same-named source sharing the deepest common directory with
it, a tie between sources (two `index.js` equally close) credits none, and a
root-only common ancestor credits nothing. Tracked files deleted from disk are
left out. A walk past 200,000 files, or one that cannot read a directory, yields
an empty index (fail closed: the missed files may hold a rival source). The module
docstring names two limits: an untracked parallel test is invisible to this tier
while the path probes see untracked files, and a helper named like a test
(`test_utils.py`) can credit a lone `utils.py`. Imports `git_churn` and `doc_graph`;
existence checks bounded to 16 ancestor levels; never raises.
`tests/test_sibling_tests.py` pins the three-way agreement.
"""
from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from lib.docs.doc_graph import EXCLUDE_DIRS, is_excluded_path
from lib.history.git_churn import tracked_files
from lib.skill_script_tests import script_tested_elsewhere
from lib.testing.import_credit import BATS_SUFFIX, FileReader, ImportCredits

# Test-file name builders keyed off a source file's stem + suffix (``.ext``
# including the dot, or empty). A cheap precision heuristic, not a build graph.
TEST_SIBLING_BUILDERS: tuple[Callable[[str, str], str], ...] = (
    lambda stem, ext: f"{stem}_test{ext}",    # Go, Python (pytest co-located)
    lambda stem, ext: f"{stem}.test{ext}",    # JS/TS (jest)
    lambda stem, ext: f"{stem}.spec{ext}",    # JS/TS/Angular (jasmine/jest)
    lambda stem, ext: f"{stem}_spec{ext}",    # Ruby (rspec), some JS
    lambda stem, ext: f"test_{stem}{ext}",    # Python (unittest / pytest)
    lambda stem, ext: f"{stem}Test{ext}",     # Java/Kotlin/C# (JUnit)
    lambda stem, ext: f"{stem}Tests{ext}",    # C#/Swift (XCTest, MSTest)
)
# A bats suite tests a shell script under its own extension: ``foo.bats`` for
# ``foo.sh`` or an extensionless ``foo``. Only these source suffixes get the
# cross-extension name, so a ``foo.bats`` never credits ``foo.py``.
BATS_SOURCE_SUFFIXES: frozenset[str] = frozenset({"", ".sh"})
# Directories beside a source file that hold its tests. Probed for every
# builder name and for the bare source name.
ADJACENT_TEST_DIRS: tuple[str, ...] = ("__tests__", "tests", "test", "spec")
# Directories that hold a parallel test tree at some ancestor. ``__tests__`` is a
# JS co-location idiom, never a repo-level tree, so it is not one of them.
TREE_TEST_DIRS: tuple[str, ...] = ("tests", "test", "spec")
# Stem markers meaning the file IS a test (a ``.bats`` suffix is one too).
IS_TEST_RE = re.compile(r"(^test_|_test$|\.test$|\.spec$|_spec$|Tests?$)")
# Bound on how many ancestor directories the tree walk visits.
MAX_ANCESTOR_LEVELS = 16
# A flat tree (test named by bare file name, no path mirrored) is only trusted
# within this many components of the source directory: beside it (1) or beside
# its top-level package directory (2: ``skills/assess/tests`` for
# ``skills/assess/scripts/lib/``). Further up a bare-name match carries no path
# relationship: a root ``tests/test_mod.py`` would credit every ``mod.py``.
MAX_FLAT_BELOW = 2

# Bound on the files a non-git walk indexes. A walk that reaches it yields an
# empty index: the files it dropped may include a rival same-named source, so a
# partial index could credit a test the complete one calls a tie. The basename
# tier then credits nothing (``git ls-files`` is uncapped).
MAX_INDEX_FILES = 200_000

MATCH_DIRECT = "direct"  # co-located, mirrored, or the file is itself a test
MATCH_BASENAME = "basename"  # a same-named test elsewhere, closest source wins
MATCH_IMPORT = "import"  # a test file imports the source
MATCH_FLAT = "flat"  # only a bounded flat tree held the bare name
MATCH_ELSEWHERE = "skill_elsewhere"  # a skill script named by a test outside its skill folder


@dataclass(frozen=True)
class TestIndex:
    """The repository's files split for the basename tier: test files keyed by
    file name, other files keyed by :func:`name_key`, each value the directory
    parts of every repo-relative path carrying that name."""

    __test__ = False  # not a pytest class, despite the name

    tests_by_name: dict[str, list[tuple[str, ...]]] = field(default_factory=dict)
    sources_by_key: dict[str, list[tuple[str, ...]]] = field(default_factory=dict)
    imports: ImportCredits | None = field(default=None, compare=False, repr=False)


def sibling_test_names(name: str) -> list[str]:
    """Conventional test-file names for a source file name, one per builder. A
    hyphenated stem also yields its underscore spelling, since a Python test for
    ``complexity-treemap.py`` has to be importable as
    ``test_complexity_treemap.py``. A shell script (``.sh`` or no extension)
    also yields its bats suite name, ``<stem>.bats``."""
    p = Path(name)
    stem, ext = p.stem, p.suffix
    if not stem:
        return []
    stems = [stem] + ([stem.replace("-", "_")] if "-" in stem else [])
    names = [build(s, ext) for s in stems for build in TEST_SIBLING_BUILDERS]
    if ext in BATS_SOURCE_SUFFIXES:
        names.append(stem + BATS_SUFFIX)  # bats names keep the hyphens
    return names


def is_test_path(rel_path: str) -> bool:
    """True when the file is itself a test: its stem follows a test naming
    convention, it is a ``.bats`` suite, or it lives under a ``__tests__/``
    directory."""
    p = Path(rel_path)
    return (bool(IS_TEST_RE.search(p.stem)) or p.suffix == BATS_SUFFIX
            or "__tests__" in p.parts[:-1])


def name_key(rel_path: str) -> str:
    """Bare file name with hyphens folded to underscores: two files with the
    same key resolve to the same conventional test names."""
    return Path(rel_path).name.replace("-", "_")


def _flat_keys(rel_path: str) -> frozenset[str]:
    """The keys a flat-tree test name may stand for: the :func:`name_key`, and
    for a shell script its bats suite name, which ``run.sh`` and an
    extensionless ``run`` share."""
    p = Path(rel_path)
    if p.suffix in BATS_SOURCE_SUFFIXES and p.stem:
        return frozenset({name_key(rel_path), p.stem + BATS_SUFFIX})
    return frozenset({name_key(rel_path)})


def shared_name_keys(paths: Iterable[str]) -> frozenset[str]:
    """Name keys carried by more than one path: a flat-tree match on such a
    name cannot say which of them the test belongs to. ``run.sh`` and ``run``
    share the key ``run.bats``."""
    counts: dict[str, int] = {}
    for path in paths:
        for key in _flat_keys(path):
            counts[key] = counts.get(key, 0) + 1
    return frozenset(k for k, n in counts.items() if n > 1)


def _repo_files(repo_root: Path) -> list[Path] | None:
    """Repo-relative file paths: the git-tracked files under ``repo_root`` when
    it is in a git repository and still on disk, else a walk pruned of
    :data:`EXCLUDE_DIRS`; ``None`` when that walk finds more than
    :data:`MAX_INDEX_FILES` files. A directory the walk cannot read raises."""
    root = repo_root.resolve()
    tracked = tracked_files(root)
    if tracked is not None:
        out: list[Path] = []
        for path in tracked:
            try:
                rel = path.relative_to(root)
            except ValueError:
                continue  # tracked, but outside the assessed root
            if (root / rel).is_file():  # a deletion not yet staged is gone
                out.append(rel)
        return out
    walked: list[Path] = []
    def fail_closed(error: OSError) -> None:
        raise error  # an unread subtree may hold a rival source

    for dirpath, dirnames, filenames in os.walk(root, onerror=fail_closed):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS)
        rel_dir = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            if len(walked) >= MAX_INDEX_FILES:
                return None  # truncated: fail closed
            walked.append(rel_dir / name)
    return walked


def build_test_index(repo_root: Path) -> TestIndex:
    """Index the repository once for the basename tier. An empty index when the
    root or any directory under it cannot be read, or the walk passed
    :data:`MAX_INDEX_FILES`. Never raises."""
    try:
        files = _repo_files(Path(repo_root))
    except (OSError, ValueError):
        return TestIndex()
    if files is None:
        return TestIndex()
    tests_by_name: dict[str, list[tuple[str, ...]]] = {}
    sources_by_key: dict[str, list[tuple[str, ...]]] = {}
    tests: list[str] = []
    sources: list[str] = []
    for rel in files:
        if is_excluded_path(rel):
            continue
        posix = rel.as_posix()
        if is_test_path(posix):
            tests_by_name.setdefault(rel.name, []).append(rel.parts[:-1])
            tests.append(posix)
        else:
            sources_by_key.setdefault(name_key(posix), []).append(rel.parts[:-1])
            sources.append(posix)
    reader = FileReader(Path(repo_root).resolve().as_posix())
    return TestIndex(tests_by_name, sources_by_key,
                     ImportCredits(reader, tests, sources))


def _common_depth(a: tuple[str, ...], b: tuple[str, ...]) -> int:
    depth = 0
    for x, y in zip(a, b):
        if x != y:
            break
        depth += 1
    return depth


def _rival_keys(rel_path: str, test_name: str) -> tuple[str, ...]:
    """The :func:`name_key` values whose sources compete for ``test_name``: the
    source's own key, and for a bats suite name both shell spellings, since
    ``run.sh`` and an extensionless ``run`` each name ``run.bats``."""
    p = Path(rel_path)
    if test_name.endswith(BATS_SUFFIX) and p.suffix in BATS_SOURCE_SUFFIXES:
        return tuple(name_key(p.stem + s) for s in sorted(BATS_SOURCE_SUFFIXES))
    return (name_key(rel_path),)


def _basename_match(index: TestIndex, rel_path: str) -> bool:
    """True when some conventionally named test in the index belongs to this
    source: they share at least one directory, and no other source that the
    test's name also fits shares as deep a common ancestor with that test."""
    src_dirs = Path(rel_path).parts[:-1]
    # An untracked source still competes for its test. Checked against its own
    # key: a rival spelling in the same directory (``run`` beside ``run.sh``)
    # does not stand in for it (issue #648).
    untracked = src_dirs not in index.sources_by_key.get(name_key(rel_path), [])
    for name in sibling_test_names(Path(rel_path).name):
        peers = [d for key in _rival_keys(rel_path, name)
                 for d in index.sources_by_key.get(key, [])]
        if untracked:
            peers.append(src_dirs)
        for test_dirs in index.tests_by_name.get(name, []):
            depth = _common_depth(src_dirs, test_dirs)
            if depth == 0:
                continue  # only the root in common: no path relationship
            rivals = sum(1 for p in peers if _common_depth(p, test_dirs) >= depth)
            if rivals == 1:  # this source alone is the closest
                return True
    return False


def find_colocated_test(repo_root: Path, rel_path: str) -> Path | None:
    """The co-located test file for a source path, or ``None``: a builder name
    beside the source, or a builder name or the bare source name in an adjacent
    test directory. Does not check whether ``rel_path`` is itself a test."""
    try:
        src = repo_root / rel_path
        directory = src.parent
        names = sibling_test_names(src.name)
        for name in names:
            if (directory / name).is_file():
                return directory / name
        for sub in ADJACENT_TEST_DIRS:
            test_dir = directory / sub
            if not test_dir.is_dir():
                continue
            for name in [*names, src.name]:
                if (test_dir / name).is_file():
                    return test_dir / name
    except (OSError, ValueError):
        return None
    return None


def _tree_dirs_for(rel_dir: Path) -> list[tuple[Path, bool]]:
    """Repo-relative tree directories that may hold a test for a source in
    ``rel_dir``, most local first, each paired with whether it is a flat probe.
    At each ancestor up to the root: a test tree mirroring the source's path
    below that ancestor, the same with the first component (a ``src/``-style
    root) dropped, and - within ``MAX_FLAT_BELOW`` components - the flat tree.
    The adjacent directories are left to :func:`find_colocated_test`."""
    dirs: dict[Path, bool] = {rel_dir / d: False for d in ADJACENT_TEST_DIRS}
    parts = rel_dir.parts
    for depth in range(len(parts), -1, -1)[:MAX_ANCESTOR_LEVELS]:
        ancestor = Path(*parts[:depth])
        below = parts[depth:]
        for tree in TREE_TEST_DIRS:
            base = ancestor / tree
            if below:
                dirs.setdefault(base.joinpath(*below), False)
                if len(below) > 1:
                    dirs.setdefault(base.joinpath(*below[1:]), False)
            if len(below) <= MAX_FLAT_BELOW:
                dirs.setdefault(base, True)
    adjacent = {rel_dir / d for d in ADJACENT_TEST_DIRS}
    return [(d, flat) for d, flat in dirs.items() if d not in adjacent]


def _tree_match(repo_root: Path, rel_dir: Path, names: list[str]) -> str | None:
    """``MATCH_DIRECT`` when a mirrored test tree holds a builder name,
    ``MATCH_FLAT`` when only a bounded flat tree does, else ``None``."""
    flat_hit = False
    for rel, is_flat in _tree_dirs_for(rel_dir):
        if is_flat and flat_hit:
            continue  # already have the weak match; only a direct one helps
        directory = repo_root / rel
        if not directory.is_dir():
            continue
        if any((directory / n).is_file() for n in names):
            if not is_flat:
                return MATCH_DIRECT
            flat_hit = True
    return MATCH_FLAT if flat_hit else None


def sibling_test_match(
    repo_root: Path, rel_path: str, index: TestIndex | None = None,
    *, self_credit: bool = True,
) -> str | None:
    """How a conventionally named test for ``rel_path`` was found, or ``None``.

    ``MATCH_DIRECT``: the file is itself a test, a test is co-located, or a test
    tree at an ancestor mirrors the source path. ``MATCH_BASENAME``: a test in
    the repository index (``index``, built here when not passed) shares a
    directory with the source and no same-named source sits closer to it.
    ``MATCH_IMPORT``: a test file in the index imports the source
    (:mod:`lib.testing.import_credit`). ``MATCH_FLAT``: only a bounded flat tree holds
    a builder name - weaker
    evidence the caller disambiguates with :func:`shared_name_keys`.
    ``MATCH_ELSEWHERE``: a skill's script that a test outside its skill folder
    names (:func:`lib.skill_script_tests.script_tested_elsewhere`, #1233),
    tried before the flat result is returned. A source
    not on disk (a stale stats entry for a deleted file) is never credited.
    ``self_credit=False`` skips the "is itself a test" credit, for a caller that
    has already read a test-named file as source (``test_focus``, #1782).
    Never raises."""
    try:
        source = repo_root / rel_path
        if not source.is_file():
            return None
        if self_credit and is_test_path(rel_path):
            return MATCH_DIRECT
        if find_colocated_test(repo_root, rel_path) is not None:
            return MATCH_DIRECT
        rel_dir = Path(rel_path).parent
        if ".." in rel_dir.parts or rel_dir.is_absolute():
            return None
        tree = _tree_match(repo_root, rel_dir, sibling_test_names(source.name))
        if tree == MATCH_DIRECT:
            return MATCH_DIRECT
        if index is None:
            index = build_test_index(repo_root)
        posix = Path(rel_path).as_posix()
        if _basename_match(index, posix):
            return MATCH_BASENAME
        if index.imports is not None and index.imports.credits(posix):
            return MATCH_IMPORT
        if script_tested_elsewhere(repo_root, posix):
            return MATCH_ELSEWHERE
        return tree
    except (OSError, ValueError):
        return None


def has_sibling_test(
    repo_root: Path, rel_path: str, shared_names: frozenset[str] = frozenset(),
    index: TestIndex | None = None, *, self_credit: bool = True,
) -> bool | None:
    """Does this file have a test file? ``None`` when the file is not on disk
    (honestly unknown), ``True`` for a direct, basename, import or skill-elsewhere
    match or a flat match on a name no other considered file shares, otherwise
    ``False``. Callers probing several files pass one ``index`` from
    :func:`build_test_index`. ``self_credit`` is passed to
    :func:`sibling_test_match`."""
    try:
        if not (repo_root / rel_path).is_file():
            return None
    except (OSError, ValueError):
        return None
    match = sibling_test_match(repo_root, rel_path, index, self_credit=self_credit)
    if match in (MATCH_DIRECT, MATCH_BASENAME, MATCH_IMPORT, MATCH_ELSEWHERE):
        return True
    return match == MATCH_FLAT and _flat_keys(rel_path).isdisjoint(shared_names)
