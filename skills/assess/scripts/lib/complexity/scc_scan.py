"""Run scc, and count the tracked files it did not score.

scc applies ``.gitignore`` its own way: under an allowlist (``/*`` then
``!/skills/``) scc 3.7.0 returns the root-level files only, so every file under
the re-included folder that scc alone scores vanishes (#1772). In a git
repository ``walk`` therefore passes ``--no-gitignore`` and the caller keeps the
files ``tracked_under`` lists, so ignored and untracked files stay out. With no
repository, or nothing tracked under the root, scc keeps its own ignore rules.

``unread`` finds what is still missing (a ``.gitmodules`` rule, or a failed
walk): it names every tracked, non-excluded file no backend read on scc's
command line (``probe``), where scc reads it whatever the ignore files say. A
file scc returns there with at least one code line is of a language scc scores
and was not read. A file the user's ``.ignore`` or ``.sccignore`` excludes is
left out on purpose and is not counted: ``_user_ignored`` finds those by walking
with those files honoured and again with them off. The ``SccUnread`` block goes
to the stats sidecar as ``scc_unread``: None when there is nothing to compare
with (no scc, no tracked files), ``files`` None when the probe itself failed,
never a false 0. ``complexity-treemap.py`` writes it, ``run_setup.py`` copies it
into ``stats_summary``, ``anomaly_detector.py`` reports ``SCC_UNREAD_FILES`` and
``assess_report.py`` names it under the metrics. Stdlib only. Tests:
``tests/test_scc_unread.py``.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TypedDict

from lib.history.git_churn import tracked_files
from lib.run_context_types import JsonDict

# Command-line room per probe call; Windows caps a command line at 32,767.
MAX_ARG_CHARS = 30_000
_BASE = ("scc", "--by-file", "--format", "json")


class SccUnread(TypedDict):
    """Tracked files of a language scc scores that the run did not score."""

    files: int | None
    languages: dict[str, int]
    scc_version: str | None


def version() -> str | None:
    """The installed scc version, or None when scc is not on PATH or will not say.

    scc prints ``scc version 3.7.0``; the trailing token is the version.
    """
    if shutil.which("scc") is None:
        return None
    try:
        out = subprocess.run(["scc", "--version"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=True).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        return None
    return out.split()[-1] if out else None


def tracked_under(root: Path) -> frozenset[Path] | None:
    """Tracked files under ``root``, or None when there is no list to filter by."""
    return tracked_files(root) or None


def _run(args: list[str]) -> list[JsonDict] | None:
    try:
        raw = subprocess.run([*_BASE, *args], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=True).stdout
    except (subprocess.CalledProcessError, OSError) as e:
        print(f"warning: scc failed ({e}); continuing without scc scores", file=sys.stderr)
        return None
    try:
        payload: list[JsonDict] = json.loads(raw)
    except json.JSONDecodeError:
        print("warning: scc returned invalid JSON; continuing without scc scores",
              file=sys.stderr)
        return None
    return payload


def walk(root: Path, exclude_dirs: set[str], tracked_only: bool,
         extra: tuple[str, ...] = ()) -> list[JsonDict] | None:
    """scc's per-language blocks for the tree under ``root``; None when it failed.

    ``tracked_only`` turns scc's ``.gitignore`` handling off: the caller holds
    the result to the tracked files instead.
    """
    flags = [*extra, *(["--no-gitignore"] if tracked_only else [])]
    return _run([*flags, f"--exclude-dir={','.join(sorted(exclude_dirs))}", str(root)])


def probe(paths: list[Path]) -> list[JsonDict] | None:
    """scc's blocks for ``paths`` named one by one, in as many calls as the
    command line needs; None when any call failed."""
    blocks: list[JsonDict] = []
    chunk: list[str] = []
    size = 0
    for arg in [str(p) for p in paths]:
        if chunk and size + len(arg) + 1 > MAX_ARG_CHARS:
            found = _run(chunk)
            if found is None:
                return None
            blocks += found
            chunk, size = [], 0
        chunk.append(arg)
        size += len(arg) + 1
    if chunk:
        found = _run(chunk)
        if found is None:
            return None
        blocks += found
    return blocks


def _with_code(blocks: list[JsonDict]) -> dict[Path, str]:
    """``{path: language}`` for the files in ``blocks`` with a code line."""
    return {Path(f["Location"]).resolve(): str(block.get("Name", ""))
            for block in blocks for f in block.get("Files", []) if int(f["Code"]) > 0}


def _user_ignored(root: Path, exclude_dirs: set[str]) -> set[Path]:
    """The files ``.ignore`` / ``.sccignore`` keep out of a walk; empty when
    either walk failed, so an unanswered question never hides a file."""
    honoured = walk(root, exclude_dirs, True)
    everything = walk(root, exclude_dirs, True, ("--no-ignore", "--no-scc-ignore"))
    if honoured is None or everything is None:
        return set()
    return set(_with_code(everything)) - set(_with_code(honoured))


def unread(root: Path, read: set[Path], exclude_dirs: set[str],
           skip: Callable[[Path, Path], bool]) -> SccUnread | None:
    """The tracked files of an scc language that are not in ``read``.

    ``exclude_dirs`` and ``skip(path, relative_path)`` drop what the run leaves
    out on purpose.
    """
    tracked = tracked_under(root)
    if shutil.which("scc") is None or tracked is None:
        return None
    candidates: list[Path] = []
    for path in sorted(tracked - read):
        if not path.is_relative_to(root) or not path.is_file():
            continue
        rel = path.relative_to(root)
        under = f"/{rel.as_posix()}"
        if any(f"/{d}/" in under for d in exclude_dirs) or skip(path, rel):
            continue
        candidates.append(path)
    blocks = probe(candidates)
    if blocks is None:
        return {"files": None, "languages": {}, "scc_version": version()}
    missing = _with_code(blocks)
    if missing:
        for path in _user_ignored(root, exclude_dirs):
            missing.pop(path, None)
    languages: dict[str, int] = {}
    for name in missing.values():
        languages[name] = languages.get(name, 0) + 1
    return {"files": sum(languages.values()), "languages": dict(sorted(languages.items())),
            "scc_version": version()}


def describe(block: SccUnread) -> str:
    """``3 tracked files (Shell 2, TOML 1), scc 3.7.0``."""
    count = block.get("files")
    found = block.get("scc_version")
    tool = f"scc {found}" if found else "scc version unknown"
    if count is None:
        return f"unknown number of tracked files, {tool}"
    langs = ", ".join(f"{name} {n}" for name, n in block.get("languages", {}).items())
    noun = "file" if count == 1 else "files"
    return f"{count} tracked {noun} ({langs}), {tool}"
