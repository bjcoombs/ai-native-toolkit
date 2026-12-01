"""Signals whose meaning changed at a ``signals_schema_version`` bump (issue #867).

``SIGNALS_SCHEMA_VERSION`` (``lib/run/signals.py``) is bumped when a scanner change alters
when an existing signal reads true or null without a new signal name. ``MEANING_CHANGES``
records, for each version from 2, the signal paths whose meaning changed at the bump to it,
so the fleet comparison can enforce the convention instead of stating it: a repository
scanned at an earlier version reads each such signal as absent, never as a value to compare.

- ``stale_paths(then, now)``: the paths that changed meaning between two versions (either
  order), an empty set at one version (known or not), or None when a version is not an integer from 1 to
  the newest in the table (another toolkit's version: every signal may have changed).
- ``without(scans, paths)``: ``scans`` with each path (a block, or a dotted leaf or sub-block)
  removed; the input is never changed.
- ``held(scans, path)``: ``path`` is present in ``scans``.
- ``reads(path, signals)``: a changed path touches one of the signals a row reads (equal, or
  one a prefix of the other on a ``.`` boundary).
- ``older_scan(scans, then, now)`` (#1816): a stored scan came from an older scanner, so
  re-scoring it applies the new rules and not the new reading. True when ``stale_paths`` is not
  the empty set (None, an unknown version, counts as older), or when its ``instruction_claims`` block lacks ``unchecked``, the shape 4.0.0 wrote
  (which shared ``signals_schema_version`` 4 with the code that added the count). A degraded
  block (``available: false``) lacks the count at any version, so it is not read as that shape.

A pure rename is aliased instead (``lib/signal_aliases.py``). ``tests/test_signal_meaning.py``
fails when ``SIGNALS_SCHEMA_VERSION`` moves without an entry here, so a bump cannot ship
without saying what changed. This module imports nothing from ``lib``, so
``lib/fleet/fleet_compare.py`` imports it without a cycle.
"""
from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

# Version -> the signal paths whose meaning changed at the bump to it. Newest last.
MEANING_CHANGES: Mapping[int, tuple[str, ...]] = {
    # 2.2.0: the convention was stated; its two renames are aliases (lib/signal_aliases.py)
    2: (),
    # 3.0.0, #821: nested-only instruction files count; instruction_file_present may read null
    3: ("layer_grades.instruction_file_present", "layer_grades.instructions_grade"),
    # 4.0.0: #823 observability counts standard loggers and tracing, not test paths; #1045
    # loaded_in_full takes a file over 5000 tokens; #1152 toolkit_gate counts as resolved
    4: ("observability.rung", "observability.instrumented", "instruction_placement.loaded_in_full",
        "ci_checks.resolved_includes"),
    # 5.0.0: #846 and #1618/#1621 hooks and permissions read other harnesses' files and skip a
    # broad allow; #852 a doc CI keeps true is not stale; #922 a stub instruction file, no
    # dependency-only observability, review_evidence null without review_reality; #1350 and
    # #1751 secrets guard and guardrails; #1684 unknown self-merge; #1695 claims failed; #1775
    5: ("agent_ops.summary.hooks_present", "agent_ops.summary.permissions_encoded",
        "agent_ops.settings.allow_count", "agent_ops.managed",
        "doc_staleness.summary.stale_docs", "doc_staleness.summary.stale_pct",
        "layer_grades.instruction_presence", "layer_grades.instruction_file_present",
        "observability.instrumented", "observability.rung", "review_evidence.present",
        "secrets_guard.configured", "secrets_guard.pre_commit.present",
        "coverage_gate.enforced_meets_minimum", "guardrails.enforced", "guardrails.stated_pct",
        "review_reality.self_merged_share", "review_reality.self_merged_unapproved_count",
        "delivery.self_merged_share", "instruction_claims.failed", "api_compat.present"),
    # 5.1.0: #1781 a test-named file outside a tests folder that defines no test is a script,
    # so a skill can gain scripts or move between tested and untested. #1750, #1753 and #1790
    # add fields; #1895, #1896, #1907 and #1910 touch blocks new in this release.
    6: ("skill_script_tests.skills_untested", "skill_script_tests.skills_with_scripts",
        "skill_script_tests.skills"),
}


def _known(version: object) -> int | None:
    return version if type(version) is int and 1 <= version <= max(MEANING_CHANGES) else None


def stale_paths(then: object, now: object) -> frozenset[str] | None:
    """The signal paths whose meaning changed between versions ``then`` and ``now``.

    Empty at one version, even one this toolkit does not know; otherwise None when either is
    not a version this toolkit knows."""
    if type(then) is int and type(now) is int and then == now:
        return frozenset()
    a, b = _known(then), _known(now)
    if a is None or b is None:
        return None
    low, high = min(a, b), max(a, b)
    return frozenset(path for version in range(low + 1, high + 1)
                     for path in MEANING_CHANGES.get(version, ()))


def older_scan(scans: Any, then: object, now: object) -> bool:
    """``scans``, stored at version ``then``, came from an older scanner than one at ``now``."""
    claims = scans.get("instruction_claims") if isinstance(scans, Mapping) else None
    if isinstance(claims, Mapping) and claims.get("available") is not False and "unchecked" not in claims:
        return True
    return stale_paths(then, now) != frozenset()


def without(scans: Any, paths: Iterable[str]) -> Any:
    """``scans`` with each of ``paths`` removed (a copy); a non-map is returned as is."""
    if not isinstance(scans, dict):
        return scans
    out: dict[str, Any] = copy.deepcopy(scans)
    for path in sorted(paths):
        *head, last = path.split(".")
        node: Any = out
        for part in head:
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict):
            node.pop(last, None)
    return out


def held(scans: Any, path: str) -> bool:
    """``path`` is present in ``scans``."""
    node = scans
    for part in path.split("."):
        if not isinstance(node, dict) or part not in node:
            return False
        node = node[part]
    return True


def reads(path: str, signals: Iterable[str]) -> bool:
    """``path`` and one of ``signals`` are the same signal, or one holds the other."""
    return any(path == s or s.startswith(path + ".") or path.startswith(s + ".") for s in signals)
