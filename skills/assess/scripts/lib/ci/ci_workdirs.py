"""The working directory a GitHub workflow step's ``run:`` lines start in (issue #1834).

``step_workdirs(text)`` maps each ``run:`` command line of one workflow (its ``ci_line_text``)
to the directory the step's ``working-directory:`` key names, or the nearest
``defaults.run.working-directory`` of its job or of the workflow, as a repository-relative path
(``""`` for the root). A line with no such key, or with one the reader cannot settle (an
expression, an absolute path, ``~``, a ``$`` variable, a path above the checkout), maps to
None, and so does a ``run: |`` block line after an earlier block line that runs ``cd``,
``pushd`` or ``popd`` (the step's directory no longer holds there), and an action input
(``with: run:``, or a ``run:`` beside ``uses:``), which neither key applies to. ``settled_workdirs(occurrences)`` (``workflow_workdirs`` over a scan's CI texts, continuations
joined) keeps only the lines whose every occurrence across
the CI files maps to the same settled directory: one text read under two directories, or once
with none (a GitLab job, a step with no key), is not settled, so the reader falls back to every
build file the line may use, and so is a directory that holds no tracked file.

``lib.ci.ci_lines`` reads a settled directory as the step's whole working directory, so a
``make check`` there reads only that directory's Makefile (``lib.ci.ci_target_tests``). The
key settles where the step starts, not where the repository is checked out: a checkout under
``path:`` leaves the build file untracked at the joined path, and the reading is null.

Inward-only imports: ``lib.ci.ci_continuations``, ``lib.ci.ci_masking`` (the YAML line reader) and
``lib.instructions.command_index``. Tests: ``tests/test_ci_make_targets.py``.
"""
from __future__ import annotations

import posixpath
import re
from collections import Counter
from collections.abc import Iterable

from lib.ci.ci_continuations import join_continued
from lib.ci.ci_masking import IndentTree, parse_lines
from lib.instructions.command_index import ci_line_text

__all__ = ["settled_workdirs", "step_workdirs", "workflow_workdirs"]

_BLOCK = ("|", ">")
# A block line that may change the directory later lines run in (cd, pushd, popd).
_CHANGES_DIR = re.compile(r"(?:^|[;&|(\s])(?:cd|pushd|popd)(?:\s|$|;)")


def _directory(value: str) -> str | None:
    """A ``working-directory:`` value as a repository-relative path, or None when not settled."""
    value = value.strip().strip("\"'")
    if not value or value.startswith(("/", "~")) or "$" in value or "\\" in value:
        return None
    joined = posixpath.normpath(value)
    if joined == ".." or joined.startswith("../"):
        return None
    return "" if joined == "." else joined


def _key(tree: IndentTree, keys: list[int], name: str) -> int | None:
    return next((k for k in keys if tree.lines[k].key == name), None)


def _defaults(tree: IndentTree, keys: list[int]) -> int | None:
    """The ``defaults: run: working-directory:`` key line under one mapping, if any."""
    defaults = _key(tree, keys, "defaults")
    run = _key(tree, tree.children(defaults), "run") if defaults is not None else None
    return _key(tree, tree.children(run), "working-directory") if run is not None else None


def _workdir(tree: IndentTree, run: int) -> tuple[bool, str | None]:
    """``(keyed, directory)`` for the step whose ``run:`` key is line ``run``."""
    found = _key(tree, tree.siblings[tree.mapping_of[run]], "working-directory")
    for ancestor in tree.ancestors(run):
        if found is not None:
            break
        if ancestor in tree.mapping_of:
            found = _defaults(tree, tree.siblings[tree.mapping_of[ancestor]])
    if found is None:
        return False, None
    return True, _directory(tree.lines[found].value)


Occurrence = tuple[str, str | None, bool]


def step_workdirs(text: str) -> list[Occurrence]:
    """``(command line, directory, from the start)`` per ``run:`` line of one workflow (module
    docstring). ``from the start`` is true for a run step's line with no ``working-directory:``
    key or default and no earlier ``cd`` in its block: it starts in the workspace root."""
    lines = text.splitlines()
    tree = IndentTree(parse_lines(lines))
    out: list[Occurrence] = []
    for i, line in enumerate(tree.lines):
        if not line.structural or line.key != "run" or not line.value or i not in tree.mapping_of:
            continue   # defaults: run: (a mapping, no command)
        ancestors = tree.ancestors(i)
        step = tree.siblings[tree.mapping_of[i]]
        # an action input (with: run:) or a run: beside uses: is not a run step: no directory
        action = _key(tree, step, "uses") is not None or bool(ancestors) and tree.lines[ancestors[0]].key == "with"
        keyed, directory = (False, None) if action else _workdir(tree, i)
        body = [i] if line.value and not line.value.startswith(_BLOCK) else [
            j for j in tree.subtree(i) if j != i]
        moved = False   # an earlier block line changed directory: later lines are not settled
        for text in (ci_line_text(lines[j]) for j in body):
            if text:
                out.append((text, None if moved else directory, not (action or keyed or moved)))
                moved = moved or _CHANGES_DIR.search(text) is not None
    return out


def settled_workdirs(occurrences: Iterable[tuple[str, str | None]]) -> dict[str, str]:
    """The lines whose every occurrence names the same settled directory (module docstring)."""
    seen: dict[str, set[str | None]] = {}
    for text, directory in occurrences:
        seen.setdefault(text, set()).add(directory)
    out: dict[str, str] = {}
    for text, dirs in seen.items():
        only = next(iter(dirs))
        if len(dirs) == 1 and only is not None:
            out[text] = only
    return out


def workflow_workdirs(workflows: Iterable[tuple[str, str]], others: Iterable[str],
                      tracked: frozenset[str]) -> tuple[dict[str, str], frozenset[str]]:
    """``settled_workdirs`` over GitHub ``workflows`` and other CI texts (``others``: GitLab
    files, includes, a merged configuration), whose lines name no directory. Each workflow is
    ``(as written, as read)``: the directories come from the file as written, and a ``run:``
    line the reading adds (a local composite action's step copied in, where the job's
    ``defaults.run`` does not apply; a matrix copy) is not settled. A directory that holds no
    ``tracked`` file is not settled: the repository may be checked out under a ``path:``
    (``working-directory: app`` for a checkout at ``app/``). The second part holds the lines
    whose every occurrence starts from the step start (``step_workdirs``), the only lines
    ``lib.ci.ci_target_tests`` may read as running in the directory they name."""
    occurrences: list[Occurrence] = []
    for written, read in workflows:
        own = step_workdirs(join_continued(written))
        occurrences += own
        added = Counter(t for t, _, _ in step_workdirs(join_continued(read))) - Counter(t for t, _, _ in own)
        occurrences += [(t, None, False) for t in added]
    occurrences += [(ci_line_text(line), None, False) for text in others for line in join_continued(text).splitlines()]
    occurrences = [o for o in occurrences if o[0]]
    dirs = {posixpath.dirname(p) for p in tracked}
    held = {d for p in dirs for d in _parents(p)}
    settled = {t: d for t, d in settled_workdirs((t, d) for t, d, _ in occurrences).items() if d in held}
    not_start = {t for t, _, start in occurrences if not start}
    return settled, frozenset(t for t, _, _ in occurrences if t not in not_start)


def _parents(path: str) -> list[str]:
    parts = path.split("/") if path else []
    return [""] + ["/".join(parts[:i]) for i in range(1, len(parts) + 1)]
