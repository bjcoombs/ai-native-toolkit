"""Whether an action is ``root`` or ``unit`` work, and the CODEOWNERS owners its tracker item goes to (#1648).

In a monorepo a gap in shared CI filed beside a product's own code lands on the wrong team, so
each ``actions.json`` entry carries a ``scope``. ``stamp_scopes(actions, ctx)`` sets it at
finalize, from the run alone; a ``scope`` in the finalize input is replaced, never read.
``action_scope`` reads, in order:

1. a blocker action (``blocker_gate``) is ``root``: it is a repository gate;
2. an entry naming no file, or only shared CI files, is ``root``;
3. a file finding (``finding``, or a file that is a ``prescribed_actions`` path) is ``unit``;
4. an entry that moves a maturity-model condition (``condition``) or is a ``gap_actions`` proposal
   (its ``action`` text, spacing aside) is ``root``: the files it names show where to look, and
   the practice is the repository's. A reworded proposal is not recognised and reads ``unit``
   unless it carries a ``condition``;
5. anything else names its own files: ``unit``.

``action_owners(entry, repo_root)`` reads the checkout's CODEOWNERS file
(``lib.fleet.fleet_repo_facts.codeowners_text``) as ``ownership_parser.codeowners_owners`` matches
it. Only ``@`` handles count: an email address is not copied into a tracker item.

- ``root``: the owners of the shared CI files the checkout holds (GitHub Actions workflows,
  ``.gitlab-ci.yml``, ``Jenkinsfile``, ``.circleci/config.yml``, ``azure-pipelines.yml``). Where
  they differ, the owners of the most files, so one product's own workflow does not draw the
  item; every owner set of a tie. Files with no owner count as one group, and no owner is named
  when that group has the most files or ties for them.
- ``unit``: every owner of every file the entry names.

``[]`` means file the item as it would be filed without CODEOWNERS: no file, no matching entry,
no shared CI file, unowned shared CI files leading, or an ``actions.json`` written before ``scope`` existed.
Tests: ``tests/test_action_scope.py``.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from lib.docs.ownership_parser import codeowners_owners
from lib.fleet.fleet_repo_facts import codeowners_text
from lib.instructions.command_index import ci_config_files, repo_files
from lib.report.action_identity import action_paths

__all__ = ["ROOT", "UNIT", "action_owners", "action_scope", "stamp_scopes"]

ROOT = "root"
UNIT = "unit"
# CI files of systems ``ci_config_files`` does not list.
_OTHER_CI = frozenset({"Jenkinsfile", ".circleci/config.yml", "azure-pipelines.yml"})
_HANDLE = re.compile(r"@[\w.-]+(?:/[\w.-]+)*")


def _files(entry: Mapping[str, Any]) -> list[str]:
    return sorted({posixpath.normpath(p) for p in action_paths(entry)})


def _ci(files: Sequence[str] | frozenset[str]) -> list[str]:
    return sorted({*ci_config_files(files), *(f for f in files if f in _OTHER_CI)})


def _words(text: Any) -> str:
    return " ".join(text.split()) if isinstance(text, str) else ""


def _listed(ctx: Mapping[str, Any], block: str, key: str) -> set[str]:
    rows = ctx.get(block)
    if not isinstance(rows, list):
        return set()
    return {_words(r.get(key)) for r in rows if isinstance(r, Mapping)} - {""}


def action_scope(entry: Mapping[str, Any], ctx: Mapping[str, Any]) -> str:
    """``root`` or ``unit`` for one action of this run (the rules above)."""
    files = _files(entry)
    if entry.get("blocker_gate") or not files or len(_ci(files)) == len(files):
        return ROOT
    if entry.get("finding") or _listed(ctx, "prescribed_actions", "path") & set(files):
        return UNIT
    if entry.get("condition") or _words(entry.get("action")) in _listed(ctx, "gap_actions", "action"):
        return ROOT
    return UNIT


def stamp_scopes(actions: Sequence[Any], ctx: Mapping[str, Any]) -> list[Any]:
    """``actions`` with each entry's ``scope`` set; run after ``stamp_blockers``."""
    return [{**a, "scope": action_scope(a, ctx)} if isinstance(a, Mapping) else a for a in actions]


def _handles(text: str, rel: str) -> tuple[str, ...]:
    return tuple(o for o in codeowners_owners(text, rel) if _HANDLE.fullmatch(o))


def action_owners(entry: Mapping[str, Any], repo_root: Path) -> list[str]:
    """The ``@`` handles the entry's tracker item goes to; ``[]`` to file it with no owner."""
    scope = entry.get("scope")
    if scope not in (ROOT, UNIT) or (text := codeowners_text(repo_root)) is None:
        return []
    if scope == UNIT:
        return list(dict.fromkeys(o for f in _files(entry) for o in _handles(text, f)))
    # () is the vote of a file no handle owns
    votes = Counter(tuple(sorted(set(_handles(text, f)))) for f in _ci(repo_files(repo_root)))
    most = max(votes.values(), default=0)
    if votes[()] == most:
        return []
    return sorted({o for handles, n in votes.items() if n == most for o in handles})
