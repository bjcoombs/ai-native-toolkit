"""Tier 0 structure drift, architecture-doc half: stale path references in boundary docs.

``structure_drift.detect_path_existence_drift`` joins two lists of declarations
that match zero tracked files: CODEOWNERS globs and architecture-doc path
references. This module builds the second list. It re-walks the docs
``ownership_parser`` discovers (an ``ARCHITECTURE.md`` / ``DESIGN.md``, or a
``README.md`` with ownership vocabulary) with the parser's own building blocks
and keeps each reference whose resolution is empty: a renamed or deleted
directory, a typo'd path.

A seam ``README.md`` is mostly prose for users, so not every slash-bearing token
in it names a repository path (#1759). ``is_drift_candidate`` drops, before
resolution:

- a slash command: a leading ``/`` with a ``:`` (``/x:next``), or a leading
  ``/`` whose first segment the repository lacks (``/help``);
- URLs, globs, placeholders (``<pkg>/core``), home paths and excluded trees
  (``.git``, ``tests/fixtures``, ``.assess``), through
  ``instruction_content._path_candidate`` and ``doc_graph.is_excluded_path``;
- a git ref (``refs/notes/x``) and a slug placeholder (``owner/repo``,
  ``org/repo``, ``user/repo``).

A relative link (``../GONE.md``) and a wikilink (``[[note]]``, ``[[Old Module]]``)
stay candidates: a wikilink is a deliberate link, so only a URL or an excluded tree
drops it. Known limit: a file the tool creates in its *user's* repository,
named in its own README, cannot be told apart from a deleted file and is still
listed.

Rows are one per (doc, pattern): ``declared_in`` is ``<doc>::<header>``, with
every header that names the pattern joined by ``", "`` in document order. Only
the empty list is filtered; the declared, matched and boundary counts in
``structure_drift`` walk every reference as before.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import TypedDict

from lib.docs.doc_graph import is_excluded_path
from lib.docs.ownership_parser import (
    _FENCE_RE,
    _HEADER_RE,
    _WIKILINK_RE,
    _discover_arch_docs,
    _extract_path_refs,
    _resolve_doc_ref,
    _strip_anchor,
    _tracked_rel_paths,
)
from lib.history.git_churn import tracked_files
from lib.instructions.instruction_content import _NOT_A_PATH, _path_candidate


class EmptyOwnershipPattern(TypedDict):
    """A declared boundary (CODEOWNERS glob or architecture-doc path) that
    matches no tracked file. ``owners`` is always empty today; it keeps the
    CODEOWNERS and architecture rows one shape."""

    pattern: str
    declared_in: str
    owners: list[str]


_SLUG_PLACEHOLDERS = frozenset({"owner/repo", "org/repo", "user/repo"})
_RELATIVE_PREFIX = re.compile(r"^(?:\.\.?/)+")


def is_drift_candidate(ref: str, top_level: set[str]) -> bool:
    """True when ``ref`` may name a repository path (see the module doc).

    ``top_level`` holds the first path segment of every tracked file.
    """
    path = ref
    if path.startswith("/"):
        path = path.lstrip("/")
        if ":" in path or path.split("/", 1)[0] not in top_level:
            return False
    path = _RELATIVE_PREFIX.sub("", path)
    if path.startswith("refs/") or path in _SLUG_PLACEHOLDERS:
        return False
    if _path_candidate(path) is not None:
        return True
    # ``_extract_path_refs`` trims a trailing ``/``, so `` `removed/` `` arrives as a
    # bare word with no extension for ``_path_candidate`` to read; keep it.
    return ("/" not in path and "." not in path and not _NOT_A_PATH.search(path)
            and not is_excluded_path(Path(path)))


def _wikilink_targets(segment: str) -> set[str]:
    """Wikilink targets in ``segment``, normalised as ``_extract_path_refs`` does,
    less any URL or excluded tree."""
    targets = {_strip_anchor(m.group(1)).rstrip("/.,;:)") for m in _WIKILINK_RE.finditer(segment)}
    return {t for t in targets if "://" not in t and not is_excluded_path(Path(t))}


def _empty_architecture_refs(repo_root: Path) -> list[EmptyOwnershipPattern]:
    """Architecture-doc path references that resolve to zero tracked files.

    ``parse_architecture_md`` drops references that resolve to nothing, so the
    stale reference is the one it discards; this re-walks the same docs and keeps
    those. ``owners`` is empty (architecture docs carry no owner tokens).
    """
    docs = _discover_arch_docs(repo_root)
    if not docs:
        return []

    rel_paths = set(_tracked_rel_paths(repo_root, tracked_files(repo_root)))
    top_level = {p.split("/", 1)[0] for p in rel_paths}

    out: list[EmptyOwnershipPattern] = []
    for doc in docs:
        try:
            text = doc.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            # Best-effort: an unreadable doc is skipped, never aborts the scan
            # (the same honest-degrade the parser applies).
            continue
        doc_rel = doc.relative_to(repo_root).as_posix()
        out.extend(_empty_refs_in_doc(text, doc_rel, repo_root, rel_paths, top_level))
    return out


def _empty_refs_in_doc(
    text: str, doc_rel: str, repo_root: Path, rel_paths: set[str],
    top_level: set[str],
) -> list[EmptyOwnershipPattern]:
    """Drift-candidate references in one doc that resolve to no tracked file.

    Mirrors ``ownership_parser._parse_one_arch_doc``: strip fenced code (a fence
    is a sample listing, not a boundary) and section the body by markdown header.
    References before the first header belong to the doc's own name. Returns one
    row per pattern, naming every header it appears under.
    """
    body = _FENCE_RE.sub("\n", text)
    current = Path(doc_rel).name
    buffer: list[str] = []
    headers: dict[str, list[str]] = {}

    def flush(header: str, lines: list[str]) -> None:
        if not lines:
            return
        segment = "\n".join(lines)
        wikilinks = _wikilink_targets(segment)
        for ref in sorted(_extract_path_refs(segment)):
            if ref not in wikilinks and not is_drift_candidate(ref, top_level):
                continue
            if _resolve_doc_ref(ref, doc_rel, repo_root, rel_paths):
                continue
            seen = headers.setdefault(ref, [])
            if header not in seen:
                seen.append(header)

    for line in body.splitlines():
        m = _HEADER_RE.match(line)
        if m:
            flush(current, buffer)
            buffer = []
            current = m.group(2).strip()
        else:
            buffer.append(line)
    flush(current, buffer)
    return [
        {"pattern": ref, "declared_in": f"{doc_rel}::{', '.join(names)}", "owners": []}
        for ref, names in sorted(headers.items())
    ]
