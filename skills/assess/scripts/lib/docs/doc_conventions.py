"""Docs a tool loads by path convention, with no link to them (#1745).

A skill file under ``.agents/skills/``, a pull request or issue template and
the Copilot instruction file are read by the tool that owns the path, never by
following a link. ``lib.docs.doc_graph`` treats each one as an entry point, so
it is never an orphan or unreachable, the docs it links count as reachable,
and no action tells the reader to link or delete it. Other files under
``.agents/`` and ``.github/`` are ordinary docs.

``CONVENTION_LOADED_GLOBS`` is the one list. A pattern is matched segment by
segment against the repo-relative POSIX path, so ``*`` never crosses a ``/``,
and case-insensitively, because GitHub reads its template names in any case.
"""
from __future__ import annotations

from fnmatch import fnmatchcase
from pathlib import Path

CONVENTION_LOADED_GLOBS: tuple[str, ...] = (
    ".agents/skills/*/skill.md",
    ".github/skills/*/skill.md",
    "pull_request_template.md",
    ".github/pull_request_template.md",
    "docs/pull_request_template.md",
    "pull_request_template/*.md",
    ".github/pull_request_template/*.md",
    "docs/pull_request_template/*.md",
    ".github/issue_template/*.md",
    ".github/copilot-instructions.md",
)

_SPLIT_GLOBS = tuple(g.split("/") for g in CONVENTION_LOADED_GLOBS)


def is_convention_loaded(doc: Path, repo_root: Path) -> bool:
    """True when ``doc`` sits at a path in ``CONVENTION_LOADED_GLOBS``."""
    parts = doc.relative_to(repo_root).as_posix().lower().split("/")
    return any(
        len(glob) == len(parts) and all(map(fnmatchcase, parts, glob))
        for glob in _SPLIT_GLOBS
    )
