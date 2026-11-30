"""Compose existing signals into a single ranked test-focus block.

`/assess` already surfaces three independent truths about a file: how risky it is
(complexity x churn -> the hotspot band), whether a test covers it (the parsed
coverage report), and whether the test that covers it looks hollow (the cheap
heuristics). On their own each is a separate list the reader has to cross-join in
their head. This module does that cross-join deterministically and emits one
ranked list answering the only question that matters for write-side safety:
*which risky files most need test work, and which kind?*

`compute_test_focus` is the SINGLE source the report table (the focus block) and
the mutation offer both read - the contract is here, not duplicated downstream.
It takes four inputs as parameters (the ranked hot files, the parsed coverage
report, the hollow-test heuristics, and an optional ``repo_root``, plus an
optional prebuilt repository ``index``) and returns a plain dict. It imports no
orchestrator and never raises. It has two file-system probes, both only when
``repo_root`` is passed. The test-file check (``hot_file_is_test``) reads the body of
each test-named top-ten hot file through ``counts_as_test`` or
``body_defines_test``, whatever the
coverage report holds. The sibling-test check in `lib/testing/sibling_tests.py`
runs when a hot file lacks a coverage record: one repository index
(``build_test_index``, built on first use when not passed) plus existence checks
for at most ten hot files at a fixed ancestor depth. Without ``repo_root`` it
does no file I/O at all.

Signal per file (most to least actionable):
  - ``no_covering_test``      - a coverage report exists and it records this file
                                at a 0 line rate, or omits it with no test file
                                found: a risky file with no test.
  - ``covered_but_hollow``    - a test covers it, but it trips a hollow-test
                                heuristic (asserts internals, untested boundary,
                                duplicate truth).
  - ``unsupported``           - no coverage report and no sibling or
                                parallel-tree test file found (``repo_root``
                                given): the core cannot tell
                                whether a test exists, so it says so rather
                                than claim ``no_covering_test``.
  - ``sibling_test_only``     - a test file maps to it but no coverage record
                                does (no report, or a partial report that omits
                                the file): a test file is present, coverage is
                                unmeasured. Carries any hollow kinds it tripped.
  - ``unknown_no_coverage``   - no coverage report and no ``repo_root`` to look
                                for a test file: we *cannot* say it is covered,
                                so we do not pretend it is clean.
  - ``covered_clean``         - covered, no hollow hit. Not a focus target;
                                filtered out of the output.

Test-file evidence comes from `lib/testing/sibling_tests.has_sibling_test`, the same
resolver behind the hotspot page's ``Has test file`` row, so the two agree in
one run. A test-named source file is never its own test (``self_credit=False``
here; the hotspot page asks ``hot_file_is_test`` first, #1859), so one with no
real test reads ``unsupported`` here and no test file on its page. That resolver also reads a skill's script as tested when
a test outside the skill folder names it, by the skill-script-tests check's
``tested_elsewhere`` matcher (#1233), so ``tests/test_reposync*.py`` credits
``skills/reposync/scripts/reposync.sh`` here as it does there. The evidence is a
file's existence, so the core never spells it as coverage.

A hot file that is itself a test gives no row (#1782) and stays in the hotspot
list: nothing tests a test file, so "measure coverage" or "add tests" for it
cannot be acted on. ``hot_file_is_test`` decides with
`lib.skill_script_tests.counts_as_test` (#1781), so a library module named like a
test that defines none (``lib/testing/test_focus.py``) is source and keeps its
row; a name only that check does not know is decided by the same body patterns
(``body_defines_test``) when its suffix has one (``test_utils.ts``,
``ABTest.py``), else by `sibling_tests.is_test_path` (``FooTest.java``,
``baz_spec.rb``, anything under ``__tests__/``). Without ``repo_root`` the name alone
decides, as ``counts_as_test`` does for an unreadable file. The other rows keep
the risk band their hotspot position gives. A source file is never credited as
its own test (``self_credit=False``): a test-named helper that defines no test
needs a real test to read ``sibling_test_only``, else it reads ``unsupported``
and stays out of the mutation scope.

Mutation scope: `mutation_scope` takes the paths of the entries that carry test
evidence (``covered_but_hollow``, ``sibling_test_only``). Mutating a file with no
test yields all survivors and measures the missing test, not an existing one's
strength, so ``unsupported`` / ``no_covering_test`` / ``unknown_no_coverage``
entries stay in the table but out of the mutation pass. The block holds no test
file, so the scope needs no test filter of its own.

Honest degradation is the hard contract: ``coverage_data is None`` never yields
``covered_clean`` for an untested file and records ``coverage_present: False``.
A risky file we know nothing about is surfaced, not silently blessed as clean.

Inward-only imports: stdlib, `lib.testing.sibling_tests` and
`lib.skill_script_tests`; imported by the orchestrator
(`assess_core.py`), never importing one itself.

Cross-joins four inputs - the hotspot risk band (position in
`complexity_stats.top_hotspots`), the parsed coverage report, the
`test_pressure` cheap heuristics, and an optional `repo_root` - into one ranked
focus list. `compute_test_focus` skips a top-10 hot file that is itself a test
(#1782) and classifies each other
(`no_covering_test` / `covered_but_hollow` / `covered_clean` /
`unknown_no_coverage` / `unsupported` / `sibling_test_only`), filters out
`covered_clean`, and ranks by risk band then signal severity (less tested ranks
higher: `no_covering_test` > `covered_but_hollow` > `unsupported` >
`sibling_test_only`). Test-file evidence comes from `sibling_tests.has_sibling_test`,
so the focus table and the hotspot pages agree, a test-named source file
included (#1859). With a `repo_root`, a file with a
test file but no coverage record - no report at all, or a partial report that
omits it - is `sibling_test_only` (test file present, coverage unmeasured; never
a covered bucket); a file with no report and no sibling or parallel-tree test
file is `unsupported`; both
carry action `measure_coverage`. A report that records a 0 rate, or omits a file
with no test file, gives `no_covering_test`. Without `repo_root` a no-report file
is `unknown_no_coverage`. It never raises and records `coverage_present`. The
only file I/O is under `repo_root`: the body read of each test-named hot file
and the sibling-test probe (one repository index plus existence checks); the index is built on first use, or passed
in as `index` (`assess_core` hands over the one its hotspot pages built); imports no
orchestrator. This block is the SINGLE source both the report focus table and
the mutation offer consume. The mutation scope is `mutation_scope(block)`: the
entries with test evidence (`covered_but_hollow`, `sibling_test_only`) in ranked
order, so a file with no test never heads the mutation pass and comes back as an
`untrusted_hotspot` for tests that do not exist, and limited to
`MUTABLE_SUFFIXES` (the suffixes a mutation tool handles), so a credited `.sh`
does not push a mutable file out of the capped pass; `assess_core --opt-in-mutation`
and the SKILL.md Step 2d `jq` both apply it. Add cases in
`tests/test_test_focus.py` alongside any change to a classification, ranking,
or scope rule.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from lib.skill_script_tests import body_defines_test, counts_as_test, is_test_file
from lib.testing.sibling_tests import (
    TestIndex,
    build_test_index,
    has_sibling_test,
    is_test_path,
    shared_name_keys,
)

# Risk bands by position in the ranked top_hotspots list. Index 0-2 are the
# sharpest hotspots, 3-6 the next tier, 7-9 the tail; anything past the top 10 is
# not a hotspot and is excluded entirely.
_HIGH_MAX = 2
_MEDIUM_MAX = 6
_LOW_MAX = 9

# Ranking weights. Risk band dominates; signal severity breaks ties within a band.
_BAND_RANK = {"high": 3, "medium": 2, "low": 1}
#
# The scale ranks "less tested" higher: the list answers which risky files most
# need test work. ``no_covering_test`` (no test) outranks ``covered_but_hollow``
# (a weak test), and by the same rule ``unsupported`` (no test file found in any
# conventional location) outranks ``sibling_test_only`` (a test file exists).
# ``sibling_test_only`` and ``unknown_no_coverage`` share the bottom rank; they
# never appear in the same block (one needs ``repo_root``, the other its absence).
# The mutation pass does not read this order raw: `mutation_scope` keeps only
# entries with test evidence, since mutating a file with no test measures the
# missing test rather than the strength of an existing one.
_SIGNAL_SEVERITY = {
    "no_covering_test": 4,
    "covered_but_hollow": 3,
    "unsupported": 2,
    "sibling_test_only": 1,
    "unknown_no_coverage": 1,
    "covered_clean": 0,
}

# Which suggested action each signal implies.
_ACTION_BY_SIGNAL = {
    "no_covering_test": "add_tests",
    "unknown_no_coverage": "add_tests",
    "unsupported": "measure_coverage",
    "sibling_test_only": "measure_coverage",
    "covered_but_hollow": "strengthen_assertions",
    "covered_clean": "none",
}

# Signals whose file has test evidence - the only entries a mutation pass can
# say anything about. Kept in ranked order by `mutation_scope`. A hot file that
# is itself a test never reaches the block (`hot_file_is_test`), so the scope needs
# no test filter.
MUTATION_SCOPE_SIGNALS = frozenset({"covered_but_hollow", "sibling_test_only"})
# Suffixes some mutation tool in ``lib.test_pressure.mutation`` can mutate
# (stryker, mutmut, gremlins, cargo-mutants). A credited file in another
# language (a ``.sh`` with a bats suite) stays out of the scope: the pass keeps
# only the first few paths, so it would push a mutable file out and come back
# unmeasured. Pinned equal to the tool table by a test.
MUTABLE_SUFFIXES = frozenset({".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs"})

# The three hollow-test heuristic buckets, in report order. Each bucket entry
# names the file it flags under either ``file`` (boundary / duplicate-truth, a
# source file) or ``test_file`` (assertion-on-internal, a test file); we read
# whichever is present so a source hot file matches against any of them.
_HEURISTIC_BUCKETS = (
    "assertion_on_internal",
    "untested_boundaries",
    "duplicate_truth",
)


@dataclass
class TestFocusEntry:
    """One ranked focus target: a hot file, its risk, its test signal, the
    hollow-heuristic kinds it tripped, and the suggested remediation."""

    path: str
    risk_band: str  # 'high' | 'medium' | 'low'
    # 'no_covering_test'|'covered_but_hollow'|'covered_clean'|'unknown_no_coverage'
    # |'unsupported'|'sibling_test_only'
    test_signal: str
    hollow_heuristic_kinds: list[str] = field(default_factory=list)
    # 'add_tests' | 'strengthen_assertions' | 'measure_coverage' | 'none'
    suggested_action: str = "none"


def _entry_path(entry: Any) -> str | None:
    """Path of a top_hotspots entry, whether it is a dict (``{"path": ...}``) or a
    bare string. Anything else has no usable path."""
    if isinstance(entry, str):
        return entry or None
    if isinstance(entry, dict):
        path = entry.get("path")
        return path if isinstance(path, str) and path else None
    return None


def _risk_band(index: int) -> str | None:
    """Band for a file's position in the ranked hotspot list, or ``None`` if it
    falls outside the top 10 (not a hotspot)."""
    if index <= _HIGH_MAX:
        return "high"
    if index <= _MEDIUM_MAX:
        return "medium"
    if index <= _LOW_MAX:
        return "low"
    return None


def _is_covered(path: str, coverage_data: dict[str, Any]) -> bool:
    """True when the parsed coverage report carries a non-zero line rate for the
    file. Absent from the report, or a 0.0 rate, means no covering test."""
    per_file = coverage_data.get("per_file")
    if not isinstance(per_file, dict):
        return False
    rate = per_file.get(path)
    try:
        return rate is not None and float(rate) > 0.0
    except (TypeError, ValueError):
        return False


def _has_record(path: str, coverage_data: dict[str, Any]) -> bool:
    """True when the parsed coverage report carries any entry for the file,
    even a zero rate: the report measured it."""
    per_file = coverage_data.get("per_file")
    return isinstance(per_file, dict) and path in per_file


def _hollow_kinds(path: str, cheap_heuristics: dict[str, Any]) -> list[str]:
    """Heuristic buckets in which this file appears, in report order. Reads both
    the ``file`` and ``test_file`` keys so a source hot file matches whichever a
    bucket uses."""
    if not isinstance(cheap_heuristics, dict):
        return []
    kinds: list[str] = []
    for bucket in _HEURISTIC_BUCKETS:
        findings = cheap_heuristics.get(bucket)
        if not isinstance(findings, list):
            continue
        for finding in findings:
            if not isinstance(finding, dict):
                continue
            if finding.get("file") == path or finding.get("test_file") == path:
                kinds.append(bucket)
                break
    return kinds


def hot_file_is_test(path: str, root: Path | None) -> bool:
    """True when a hot file is itself a test (#1782). A Go ``*_test.go`` file is a
    test by name: Go builds it only for tests, so ``export_test.go`` with no
    ``Test`` function is still one. Any other name the skill-script-tests check
    knows is decided by its ``counts_as_test`` (#1781): any code file under a
    ``tests``/``test`` folder is a test whatever its name (``tests/helpers.py``, and
    so also a package named ``test``), elsewhere a test-named file is one only when
    it defines a test, so a library module such as
    ``lib/testing/test_focus.py`` is source. Any other name ``is_test_path`` reads
    as a test (``test_utils.ts``, ``foo_spec.ts``, ``ABTest.py``, a test name under
    a ``data/`` package, which that check reads as test data) is decided by the
    same body patterns (``body_defines_test``) when its suffix has one, so a helper
    that defines no test is source in every language. Spellings with no body
    pattern (``FooTest.java``, ``baz_spec.rb``) are tests by
    name, as is any file under ``__tests__/``. Without ``root`` the name decides and nothing is read."""
    rel = PurePosixPath(path)
    if rel.name.endswith("_test.go"):
        return True
    if is_test_file(rel):
        return root is None or counts_as_test(root / path, rel)
    if not is_test_path(path):
        return False
    if root is None or "__tests__" in rel.parts[:-1]:
        return True  # no file to read, or a test folder by convention
    defines = body_defines_test(root / path, rel)
    return True if defines is None else defines


def _classify(
    path: str,
    coverage_present: bool,
    coverage_data: dict[str, Any] | None,
    cheap_heuristics: dict[str, Any],
    repo_root: Path | None = None,
    shared_names: frozenset[str] = frozenset(),
    get_index: Callable[[], TestIndex] | None = None,
) -> tuple[str, list[str]]:
    """Resolve a file's test signal and the hollow kinds it tripped.

    No coverage report and a ``repo_root``: a test file credits the file as
    ``sibling_test_only`` (with any hollow kinds it tripped); none ->
    ``unsupported``. No report and no ``repo_root`` -> ``unknown_no_coverage``
    (we never claim clean). A report present: covered + a hollow hit ->
    ``covered_but_hollow``; covered + clean -> ``covered_clean``; a 0 rate ->
    ``no_covering_test``; absent from the report -> ``sibling_test_only`` when a
    test file exists (a partial report is not evidence of no test), otherwise
    ``no_covering_test``. A flat-tree-only test match does not credit a file
    whose bare name another hot file shares (``shared_names``).
    """
    def has_test() -> bool:
        return repo_root is not None and bool(
            has_sibling_test(repo_root, path, shared_names,
                             get_index() if get_index is not None else None,
                             self_credit=False))

    if not coverage_present or coverage_data is None:
        if repo_root is None:
            return "unknown_no_coverage", []
        if not has_test():
            return "unsupported", []
        return "sibling_test_only", _hollow_kinds(path, cheap_heuristics)
    if not _is_covered(path, coverage_data):
        if not _has_record(path, coverage_data) and has_test():
            return "sibling_test_only", _hollow_kinds(path, cheap_heuristics)
        return "no_covering_test", []
    kinds = _hollow_kinds(path, cheap_heuristics)
    if kinds:
        return "covered_but_hollow", kinds
    return "covered_clean", []


def compute_test_focus(
    hot_files: Any,
    coverage_data: dict[str, Any] | None,
    cheap_heuristics: dict[str, Any] | None,
    *,
    repo_root: Path | None = None,
    index: TestIndex | None = None,
) -> dict[str, Any]:
    """Cross-join the hotspot, coverage, and hollow-test signals into one ranked
    focus block.

    Args:
        hot_files: the ranked ``complexity_stats.top_hotspots`` list (entries are
            dicts with a ``path``, or bare path strings). Position sets the risk
            band; only the top 10 are considered, the rest are not hotspots.
        coverage_data: the parsed ``{_overall, per_file}`` report from
            ``load_coverage_data``, or ``None`` when no report was found.
        cheap_heuristics: the ``test_pressure`` block's ``cheap_heuristics`` dict
            (``assertion_on_internal`` / ``untested_boundaries`` /
            ``duplicate_truth`` buckets).
        repo_root: optional repository root. When given, a hot file with no
            coverage record is checked for a test file instead of degrading
            straight to ``unknown_no_coverage`` / ``no_covering_test``.
        index: optional repository index from ``build_test_index`` for that
            probe, so a caller that already built one does not walk the tree
            again. Absent, it is built on the first probe that reads it, and
            never when the coverage report records every hot file.

    Returns:
        ``{available, coverage_present, entries, total_focus_targets}`` where
        ``entries`` is the ranked list of focus targets (``covered_clean``
        filtered out), each a ``TestFocusEntry`` as a dict.
    """
    coverage_present = coverage_data is not None
    heuristics = cheap_heuristics if isinstance(cheap_heuristics, dict) else {}
    entries: list[TestFocusEntry] = []

    items = hot_files if isinstance(hot_files, list) else []
    # Bare names carried by more than one considered hot file: a flat tests/
    # match on such a name is ambiguous and credits none of them.
    shared_names = shared_name_keys(
        p for p in (_entry_path(i) for i in items[: _LOW_MAX + 1]) if p is not None)
    root = Path(repo_root) if repo_root is not None else None
    # One repository index for every hot file's parallel-tree (basename) probe,
    # built on first use: a report that records every hot file never needs it.
    built: list[TestIndex] = [index] if index is not None else []

    def get_index() -> TestIndex:
        if not built and root is not None:
            built.append(build_test_index(root))
        return built[0] if built else TestIndex()

    for position, item in enumerate(items):
        band = _risk_band(position)
        if band is None:
            break  # past the top 10 - no longer a hotspot
        path = _entry_path(item)
        if path is None or hot_file_is_test(path, root):
            continue  # a test file is no focus target; it keeps its hotspot band
        signal, kinds = _classify(
            path, coverage_present, coverage_data, heuristics,
            root, shared_names, get_index,
        )
        if signal == "covered_clean":
            continue  # not a focus target
        entries.append(
            TestFocusEntry(
                path=path,
                risk_band=band,
                test_signal=signal,
                hollow_heuristic_kinds=kinds,
                suggested_action=_ACTION_BY_SIGNAL[signal],
            )
        )

    # Rank by risk band first, then signal severity within a band. Python's sort
    # is stable, so files tied on both keys keep their original hotspot order.
    entries.sort(
        key=lambda e: (_BAND_RANK[e.risk_band], _SIGNAL_SEVERITY[e.test_signal]),
        reverse=True,
    )

    return {
        "available": True,
        "coverage_present": coverage_present,
        "entries": [asdict(e) for e in entries],
        "total_focus_targets": len(entries),
    }


def mutation_scope(test_focus: Any) -> list[str]:
    """Paths the bounded mutation pass should mutate, in ranked order: the
    ``test_focus`` entries whose signal is in ``MUTATION_SCOPE_SIGNALS`` (the
    file has test evidence). The block carries no test file. Accepts
    the block dict or its ``entries`` list; anything malformed yields ``[]``.
    Only paths with a :data:`MUTABLE_SUFFIXES` suffix are kept."""
    entries = test_focus.get("entries") if isinstance(test_focus, dict) else test_focus
    if not isinstance(entries, list):
        return []
    return [
        e["path"] for e in entries
        if isinstance(e, dict) and isinstance(e.get("path"), str) and e["path"]
        and e.get("test_signal") in MUTATION_SCOPE_SIGNALS
        and Path(e["path"]).suffix in MUTABLE_SUFFIXES
    ]
