"""Old version trees in a docs tree: the pages kept as frozen release snapshots (#1754).

A versioned docs tree keeps each past release's pages beside the current ones. Those
snapshots are not meant to track current code, so ``lib.docs.doc_staleness`` marks
their rows ``old_version: true`` and ``lib.docs.doc_complexity_join`` leaves them out
of ``lying_map``. They stay in ``doc_staleness.summary`` (``stale_pct``).

A doc is in an old version tree when either holds:

1. **Docusaurus.** A path part is ``versioned_docs`` (the current pages live in
   ``docs/``).
2. **Version directories.** A directory at or below a ``docs`` directory holds child
   directories named ``v<N>`` (``v1``, ``v2``, ``v1.4``, case-insensitive). When that
   directory also directly holds an unversioned page (``docs/server.md`` beside
   ``docs/v1/``), every version directory is old. Otherwise every one but the
   highest is old. An index page (``README``, ``index``, ``_index``) alone does
   not count as an unversioned page, and a single version directory with no
   unversioned page beside it is current.

Version directories outside a ``docs`` tree (``api/v1/README.md``) describe code
and are never old. Tests: ``tests/test_doc_lying_map_calibration.py``.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import PurePosixPath

DOCUSAURUS_VERSIONED = "versioned_docs"
_VERSION_DIR = re.compile(r"v(\d+(?:\.\d+)*)", re.IGNORECASE)
_INDEX_STEMS = frozenset({"readme", "index", "_index"})


def _version(name: str) -> tuple[int, ...] | None:
    m = _VERSION_DIR.fullmatch(name)
    return tuple(int(n) for n in m.group(1).split(".")) if m else None


def _version_split(parts: tuple[str, ...]) -> tuple[str, tuple[int, ...]] | None:
    """``(parent dir, version)`` for the outermost version
    directory at or below a ``docs`` directory in a doc's directory parts."""
    for i, name in enumerate(parts):
        version = _version(name)
        if version is not None and any(p.lower() == "docs" for p in parts[:i]):
            return "/".join(parts[:i]), version
    return None


def old_version_docs(doc_rels: Iterable[str]) -> set[str]:
    """The repo-relative POSIX doc paths that sit in an old version tree."""
    old: set[str] = set()
    versioned: dict[str, list[tuple[tuple[int, ...], str]]] = {}
    unversioned_beside: set[str] = set()
    for rel in sorted(set(doc_rels)):
        path = PurePosixPath(rel)
        dirs = path.parts[:-1]
        if DOCUSAURUS_VERSIONED in (p.lower() for p in dirs):
            old.add(rel)
            continue
        split = _version_split(dirs)
        if split is None:
            if path.stem.lower() not in _INDEX_STEMS:
                unversioned_beside.add(path.parent.as_posix())
            continue
        parent, version = split
        versioned.setdefault(parent, []).append((version, rel))
    for parent, entries in versioned.items():
        if parent in unversioned_beside:
            old.update(rel for _, rel in entries)
            continue
        highest = max(v for v, _ in entries)
        old.update(rel for v, rel in entries if v != highest)
    return old
