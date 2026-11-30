"""Which nested hidden_coupling findings a deeper finding already explains (#1756).

A pair that crosses ``pkg/core/auth`` and reaches outside ``pkg`` crosses
``pkg/core`` and ``pkg`` as well, so every level of the chain reads as its own
finding for one seam. :func:`explained_ancestors` names each flagged directory
whose crossing pairs are all crossing pairs of one flagged descendant; the
caller drops those, so the deepest directory carries the finding. A parent
with a crossing pair no single descendant shares (its own seam, or seams split
across two children) stays, and so does one with no recorded crossing pair,
since an empty list is no evidence of a shared seam.

A pair crosses directory ``D`` when exactly one of its files is inside ``D``,
the same rule ``keyhole_signals._attach_coupled_pairs`` uses to fill each
finding's ``coupled_pairs``. The candidates are the full pair list, before the
repository-wide cut, so the test reads the same evidence the export does. One
pass over the pairs; memory is bounded by the findings, not the history.
"""
from __future__ import annotations

from pathlib import Path

from lib.run_context_types import CoChangePair, CouplingRow


def ancestor_dirs(path: str) -> list[str]:
    """Every proper ancestor directory of a repo-relative ``path``, as posix.

    Derived exactly as ``keyhole_signals._candidate_dirs`` derives the
    directories it flags - ``Path(path).parents``, each ``.as_posix()``, the
    root ``.`` dropped - so the names compared here are always the names a
    finding carries. A pair's paths come from ``str(Path)``, backslash-separated
    on Windows; splitting them on a literal slash would match nothing there.
    ``src/app2/x.py`` gives ``src/app2`` and ``src``, never ``src/app``: a file
    is inside ``D`` exactly when it begins with ``D + "/"``.
    """
    out = []
    for parent in Path(path).parents:
        s = parent.as_posix()
        if s != ".":
            out.append(s)
    return out


def crossed_dirs(pair: CoChangePair) -> set[str]:
    """The directories holding exactly one of the pair's two files."""
    return set(ancestor_dirs(pair["file_a"])) ^ set(ancestor_dirs(pair["file_b"]))


def explained_ancestors(
    findings: list[CouplingRow], all_pairs: list[CoChangePair],
) -> set[str]:
    """Paths of flagged directories whose crossing pairs one flagged descendant all shares."""
    paths = {f["path"] for f in findings}
    descendants = {a: [d for d in paths if d.startswith(a + "/")] for a in paths}
    # (ancestor, descendant) pairs not yet shown to differ: a crossing pair of
    # the ancestor that the descendant does not cross breaks the relation.
    unbroken = {(a, d) for a, ds in descendants.items() for d in ds}
    if not unbroken:
        return set()
    has_pair: set[str] = set()
    for pair in all_pairs:
        crossed = crossed_dirs(pair) & paths
        has_pair |= crossed
        for a in crossed:
            for d in descendants[a]:
                if d not in crossed:
                    unbroken.discard((a, d))
    return {a for a, _ in unbroken if a in has_pair}
