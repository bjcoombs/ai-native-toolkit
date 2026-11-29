"""Hotspot page identity and the status of a hotspot that left the top list.

A hotspot page under ``.assess/hotspots/`` is named by `slug_for_path` and carries
its source path in its heading and its status in its metadata line. A file that
left the top list is one of three things (#1774): ``graduated`` (the run scored
it), ``not measured`` (it is there but the run did not score it), or ``retired``
(its path is no longer tracked: moved or deleted). `source_gone` and `new_home`
decide which, `stamp_departed` writes it onto the page, `prune_orphan_hotspots`
retires any other page whose file left the disk, and `retire_excluded_hotspots`
those excluded before finalize (#356). Every retired status begins ``retired``.
`wiki_writer` re-exports the page identity and retirement names. Tests: ``tests/test_hotspot_departures.py``,
``tests/test_hotspot_orphan_invariant.py``.
"""
from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Iterable, Mapping
from pathlib import Path


def slug_for_path(path: str) -> str:
    """Convert a file path into a safe, collision-resistant filename slug.

    The slug is the normalized path (alphanumeric joined by hyphens) followed
    by a short hash of the original path. The hash ensures distinct paths
    that normalize identically (e.g., `src/foo-bar.py` vs `src/foo/bar.py`)
    don't overwrite each other's hotspot pages.
    """
    readable = re.sub(r"[^a-zA-Z0-9]+", "-", path).strip("-").lower()
    digest = hashlib.sha256(path.encode("utf-8")).hexdigest()[:8]
    return f"{readable}-{digest}"


# --- orphan hotspot pruning (issue: assess-obey-thyself, task 9) --------------
#
# A hotspot page whose source file has been deleted is a lying map: it keeps
# describing a file that no longer exists, and its status token still reads
# "active" (or new/persistent/...). Rather than delete the page - the .assess/
# wiki is a *compounding* history where past hotspots stay visible even after
# they graduate - each run stamps an orphaned page RETIRED. History is preserved,
# but the page no longer claims to describe a live file. This mirrors the
# graduated-hotspot idiom (a page that survives after the file leaves the top
# list) rather than the deletion idiom, which the wiki has none of.
RETIRED_STATUS = "retired - file deleted"
# A file first flagged by a run that was never finalized, then excluded by
# `.assess/config.toml` before the superseding run (#356). The file may still be
# on disk, so this is a separate wording; every retired status begins "retired".
RETIRED_EXCLUDED_STATUS = "retired - excluded before finalize"
_RETIRED_PREFIX = "retired"
RETIRED_MOVED_STATUS = "retired - file moved"
GRADUATED_STATUS = "graduated"
NOT_MEASURED_STATUS = "not measured"
_DELETED_REASON = (
    "the source file was absent from disk or no longer tracked at the latest "
    "run (deleted, moved, or renamed). This page is preserved for history "
    "and no longer describes a live file."
)
_BANNER_RE = re.compile(r"\n> \*\*(?:Retired|Not measured):\*\* [^\n]*")
_LAST_SEEN_RE = re.compile(r"(?P<prefix>Last seen: )[^\n]+?(?=\. Status: )")

# The source path a hotspot page describes lives in its `# Hotspot: `<path>``
# heading (there is no YAML frontmatter). The status lives in the italic
# metadata line `_First flagged: .... Status: <status>._`.
_HOTSPOT_PATH_RE = re.compile(r"^# Hotspot: `(?P<path>.+?)`", re.MULTILINE)
_HOTSPOT_STATUS_RE = re.compile(r"(?P<prefix>Status: )(?P<status>.+?)(?P<suffix>\._)")


def hotspot_page_source_path(content: str) -> str | None:
    """The source file path a hotspot page describes, from its heading, or None."""
    m = _HOTSPOT_PATH_RE.search(content)
    return m.group("path") if m else None


def hotspot_page_status(content: str) -> str | None:
    """The status token a hotspot page carries in its metadata line, or None."""
    m = _HOTSPOT_STATUS_RE.search(content)
    return m.group("status") if m else None


def prune_orphan_hotspots(assess_dir: Path, repo_root: Path) -> list[str]:
    """Stamp every hotspot page whose source file is absent from disk as retired.

    Returns the sorted list of source paths retired *this* call (already-retired
    pages and live-file pages are left untouched, so the operation is idempotent).
    A retired page keeps all its history; only its status token flips and a visible
    retirement banner is inserted, so no active page ever references a missing file.
    """
    hotspots_dir = assess_dir / "hotspots"
    if not hotspots_dir.is_dir():
        return []
    retired: list[str] = []
    for page in sorted(hotspots_dir.glob("*.md")):
        content = page.read_text(encoding="utf-8")
        path = hotspot_page_source_path(content)
        if path is None:
            continue  # not a recognisable hotspot page - leave it alone
        if is_retired_status(hotspot_page_status(content)):
            continue  # already retired (for any reason) - idempotent
        if (repo_root / path).exists():
            continue  # source still on disk - a legitimate hotspot, untouched
        _stamp_retired(page, content, RETIRED_STATUS, _DELETED_REASON)
        retired.append(path)
    return sorted(retired)


def retire_excluded_hotspots(
    assess_dir: Path, paths: list[str],
) -> tuple[list[str], list[str]]:
    """Stamp the pages of ``paths`` retired as excluded before finalize (#356).

    The caller picks the paths: excluded by config and first flagged only by a
    run that was never finalized. Returns ``(retired, unstamped)``, both sorted:
    the paths whose page this call retired, and the paths whose page exists but
    carries no status token to stamp (left as-is, so the caller can keep their
    first-flagged entries). A path with no page, or whose page is already
    retired, is in neither list.
    """
    retired: list[str] = []
    unstamped: list[str] = []
    for path in sorted(set(paths)):
        page = assess_dir / "hotspots" / f"{slug_for_path(path)}.md"
        if not page.exists():
            continue
        content = page.read_text(encoding="utf-8")
        status = hotspot_page_status(content)
        if status is None:
            unstamped.append(path)
            continue
        if is_retired_status(status):
            continue
        _stamp_retired(page, content, RETIRED_EXCLUDED_STATUS, (
            "this file was first flagged by a run that was never finalized and "
            "is now excluded by `.assess/config.toml`. This page is preserved for "
            "history and no longer describes a live hotspot."
        ))
        retired.append(path)
    return retired, unstamped


def is_retired_status(status: str | None) -> bool:
    """True for any retired status token: every one begins with ``retired``."""
    return status is not None and status.startswith(_RETIRED_PREFIX)


def _stamp_retired(page: Path, content: str, status: str, reason: str) -> None:
    """Flip the page's status token to ``status`` and add a retirement banner."""
    page.write_text(_restamp(content, status, banner=f"> **Retired:** {reason}"), encoding="utf-8")


def _restamp(content: str, status: str, *, banner: str = "", last_seen: str | None = None) -> str:
    """``content`` with its status token set to ``status`` and its status banner
    replaced by ``banner`` (none for ""); ``last_seen`` also moves that date."""
    content = _BANNER_RE.sub("", content)
    if last_seen is not None:
        content = _LAST_SEEN_RE.sub(lambda m: f"{m.group('prefix')}{last_seen}", content, count=1)
    line = f"\n{banner}" if banner else ""
    return _HOTSPOT_STATUS_RE.sub(
        lambda m: f"{m.group('prefix')}{status}{m.group('suffix')}{line}",
        content, count=1,
    )


def retired_status(moved_to: str | None) -> str:
    """The status of a hotspot whose path git no longer tracks.

    The new path is named in the status unless it holds a character that would
    break the page's metadata line or the index table.
    """
    if moved_to is None:
        return RETIRED_STATUS
    if any(c in moved_to for c in ("|", "`", "\n")) or "._" in moved_to:
        return RETIRED_MOVED_STATUS
    return f"retired - moved to `{moved_to}`"


def stamp_departed(
    assess_dir: Path, *, run_date: str, graduated: Iterable[str],
    not_measured: Iterable[str], retired: Iterable[tuple[str, str | None]],
) -> list[str]:
    """Write each departed hotspot's status onto its page.

    A graduated file was scored by this run, so its "Last seen" moves to
    ``run_date``; a not-measured or retired one keeps the date of the last run
    that ranked it. ``retired`` pairs a path with its new path, or None. Returns
    the sorted paths whose page this call retired.
    """
    for path in graduated:
        _stamp_page(assess_dir, path, GRADUATED_STATUS, last_seen=run_date)
    for path in not_measured:
        _stamp_page(assess_dir, path, NOT_MEASURED_STATUS, banner=(
            "> **Not measured:** the latest run did not score this file, so the "
            "metrics below are from the last run that ranked it."
        ))
    stamped: list[str] = []
    for path, moved_to in retired:
        # A path holding a backtick needs the double-backtick code span.
        tick = "`` " if moved_to and "`" in moved_to else "`"
        reason = _DELETED_REASON if moved_to is None else (
            f"git records this file as moved to {tick}{moved_to}{tick[::-1]}. This page is "
            "preserved for history and no longer describes a live file."
        )
        if _stamp_page(assess_dir, path, retired_status(moved_to),
                       banner=f"> **Retired:** {reason}"):
            stamped.append(path)
    return sorted(stamped)


def _stamp_page(
    assess_dir: Path, path: str, status: str, *, banner: str = "", last_seen: str | None = None,
) -> bool:
    """Restamp ``path``'s page; False when it has none, carries no status token
    or is already retired."""
    page = assess_dir / "hotspots" / f"{slug_for_path(path)}.md"
    if not page.exists():
        return False
    content = page.read_text(encoding="utf-8")
    current = hotspot_page_status(content)
    if current is None or is_retired_status(current):
        return False
    page.write_text(_restamp(content, status, banner=banner, last_seen=last_seen), encoding="utf-8")
    return True


def source_gone(repo_root: Path, tracked: frozenset[Path] | None, path: str, *, scored: bool) -> bool:
    """True when the repository no longer holds ``path``.

    A path with no file on disk is gone. One left on disk but no longer tracked
    is gone too, unless the run scored it (a new file not yet added to git).
    ``tracked`` is ``tracked_files`` of the repository, None outside git.
    """
    file = repo_root / path
    if not file.is_file():
        return True
    return not scored and tracked is not None and file.resolve() not in tracked


def new_home(repo_root: Path, top: str | None, renames: Mapping[str, str], path: str) -> str | None:
    """The path git's rename map moved ``path`` to, when a file is there.

    ``renames`` is keyed from the git top level ``top``; paths in and out are
    relative to ``repo_root``.
    """
    if top is None:
        return None
    root, git_top = repo_root.resolve(), Path(top).resolve()
    if not root.is_relative_to(git_top):
        return None
    prefix = root.relative_to(git_top)
    target = renames.get((prefix / path).as_posix())
    if target is None or not (git_top / target).is_file():
        return None
    return Path(os.path.relpath(git_top / target, root)).as_posix()
