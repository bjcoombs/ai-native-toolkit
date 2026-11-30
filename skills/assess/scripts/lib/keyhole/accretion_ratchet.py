"""Accretion-ratchet scan: files that only ever grow.

The first of the three write-side tendencies named in this repo's goal statement.
An agent does what is asked, and what is asked is feature after feature -
nothing in that loop ever asks for a refactor, so files only grow. Absent a
consciously requested restructuring, size and complexity ratchet monotonically
upward. This module turns that tendency into a deterministic signal: the file
whose accumulated line count never meaningfully comes back down.

The instrument walks a file's full numstat history in *author-time order* and
accumulates net delta (additions - deletions). A file is flagged when two
conditions hold together:

  - **Monotonic growth.** The running net-delta is non-decreasing across the
    history - the file gained lines and effectively never gave them back. A
    single late refactor that cuts the file is enough to clear the flag.
  - **Low deletion fraction.** Across its whole history, deletions are a small
    share of total churn (``deletions / (additions + deletions)`` below a
    threshold). A file that churns by rewriting - deleting as much as it adds -
    is being maintained, not merely accreted, even if its net size still drifts
    up.

Both are required: net growth alone is normal for any developing file; it is
growth *with almost no deletion pressure* that fingerprints pure accretion.

Determinism is non-negotiable - same repo, byte-identical output. The history
is parsed once and sorted by author time (``%at``) with the commit SHA as a
tie-breaker, so the accumulation order never depends on git's traversal
heuristics or clone-to-clone ref ordering. A file's history follows its renames:
the walk detects renames with ``-M`` and the file limit pinned on the command
line (``RENAME_ARGS``), so a rename credits only the lines it really changed, and
each historical path folds into its current path through the shared rename map
(``build_rename_map``, as churn does), so a moved file is not read as one large
addition with no history before it (#1776). The walk also reads with ``-B``
(``COPY_MOVE_ARGS``), so a module copied to a new path while its old path is
rewritten into a stub - a copy-and-stub move, which ``-M`` alone reads as a new
file - shows as a copy, and the new path starts from the history the old path
held before the move (#1870); a rename-shaped row whose old path has a row of its
own in the same commit is that copy. A move that overwrites a path still in the
tree, which ``-B`` also pairs, takes the lines that path held off it. Only this
walk follows copies: the shared
rename map keeps renames, so churn, hotspots and the cross-run diff are
unchanged. When rename history cannot be read
the walk falls back to ``--no-renames``, where a rename nets the old path to zero
and leaves the new path a single all-additions commit, and the scan reads
``reliable: False`` with the reason ``rename history unreadable``. A history
that spans fewer than ``MIN_HISTORY_DAYS`` days or holds fewer than
``MIN_HISTORY_COMMITS`` non-merge commits reads ``reliable: False`` with the
reason ``short_history: <commits> over <days>, ...`` (#1758; both minimums
uncalibrated), since a few snapshots that touch the same files pass the
degenerate check. A walk with
rename detection that times out on every attempt is read again without it,
with the reason ``rename detection unavailable: <the git failure>``. A rename
whose old name is reused later is left out of the map; the walk splits that
file's history at the move as ``--no-renames`` would, so the reused name never
keeps the moved file's lines. ``--no-merges`` keeps
merge double-counts out of the totals.

Pure subprocess (git) + stdlib. No LLM calls, no heavy dependencies, every git
call capped by ``GIT_TIMEOUT_SECONDS``. Degrades to ``available: False`` on any
git failure and to ``reliable: False`` on degenerate history (shallow clone,
squashed import - same verdict as every other churn consumer), never raises out
of ``scan_accretion_ratchet``. A git call that times out or cannot start is a
fact about the machine, not the repository: it is made ``GIT_ATTEMPTS`` times,
then the scan degrades with a reason naming the timeout (``GitUnavailable``),
never as "not a git repository" or "no commit history" (#1686).

CLI (standalone use)::

    uv run accretion_ratchet.py <repo_root> [--deletion-threshold 0.15] [--json OUT]

Write-side accretion instrument: detects files that only ever grow. Walks each
file's full numstat history in author-time order (one `git log --no-merges -B -M -l1000
--numstat -z` pass, sorted explicitly by `%at` then SHA so the accumulation order is
clone-independent, each historical path folded into its current one through
`build_rename_map`, the run's shared map when the caller passes one, and a copy-and-stub
move's new path starting from the old path's history; `--no-renames` and
`reliable: False` when that map is incomplete or the walk with renames times out) and flags a file when its running
net-delta is non-decreasing *and* its deletion fraction (deletions over total
churn) stays below a threshold - growth with almost no deletion pressure, the
fingerprint of pure append-only accretion rather than ordinary maintenance. A
multi-commit gate drops single-touch files; binary files (numstat
`-`) are skipped, and documentation files (`DOC_SUFFIXES`: `.md`, `.markdown`, `.mdx`,
`.rst`, `.adoc`; not `.txt`, which covers `CMakeLists.txt` and `requirements.txt`) are never
flagged, since an appended-to document carries no change risk. Compensates the *Accretion* contributor tendency named in the
repo goal statement. Degrades to `available: False` on git failure and
`reliable: False` on degenerate history (same verdict as `git_churn`) and on a
history under 30 days or 30 commits (`short_history`, #1758); a git
call that times out or cannot start is retried once, then degrades with a reason
naming it (`GitUnavailable`), so load never reads as an empty history. Reuses
`git_churn`'s `GIT_TIMEOUT_SECONDS` and `churn_is_degenerate`; imports no
orchestrator. `net_additions` is net physical lines (numstat additions minus
deletions over the file's non-merge commits), not scored LOC, so the hotspot
page's growth-profile line (`wiki_writer`) and the keyhole's per-file items
label it "lines net" and the deletion share "of churn deleted". Add a
fixture-backed test in `tests/test_accretion_ratchet.py` alongside any change
to the flagging rule.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

try:
    from lib.history.change_coupling import RENAME_ARGS, RenameMap, build_rename_map
    from lib.history.git_churn import GIT_TIMEOUT_SECONDS, churn_is_degenerate
except ImportError:  # standalone CLI: script dir is lib/keyhole/, put scripts/ on path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from lib.history.change_coupling import RENAME_ARGS, RenameMap, build_rename_map
    from lib.history.git_churn import GIT_TIMEOUT_SECONDS, churn_is_degenerate

# The walk's own rename detection: the shared RENAME_ARGS plus ``-B``, which
# breaks a rewritten file into a delete and an add, so a module copied to a new
# path while its old path is rewritten into a stub (a copy-and-stub move) reads
# as a copy of the old path rather than an all-additions file (#1870). Only this
# walk reads with it: build_rename_map, and so churn, hotspots and the cross-run
# diff, keep plain renames.
COPY_MOVE_ARGS = ("-B", *RENAME_ARGS)

# A file is flagged only when deletions are below this share of its total churn:
# deletions / (additions + deletions). 0.15 means "fewer than ~1 deleted line
# for every 6 lines of churn" - the fingerprint of a file that is appended to
# rather than reworked. A file that churns by rewriting clears the flag.
DELETION_FRACTION_THRESHOLD = 0.15

# Accretion is a property of repeated growth. Requiring at least this many
# commits keeps a file written once or twice out, and covers a rename whose old
# history could not be read: under --no-renames it is a single all-additions
# commit under the new name, which would otherwise read as perfect accretion.
MIN_COMMITS_FOR_ACCRETION = 3

# Documentation is never accretion. A plan or changelog that grows by appending
# is the normal life of a document and carries no change risk, yet scc scores
# markdown, so a long document lands in the top size band on LOC alone. Matched
# case-insensitively on the final suffix. Filtered by extension rather than by the
# stats row's ``source``: scc-only languages (Dart) have no lizard row either.
# ``.txt`` is deliberately absent: it covers CMakeLists.txt (build logic) and
# requirements.txt (a manifest whose growth is a real accretion signal).
DOC_SUFFIXES = frozenset({".md", ".markdown", ".mdx", ".rst", ".adoc"})

# Average days per month for the time-span readout (Gregorian mean).
DAYS_PER_MONTH = 30.44

# A history shorter than either minimum reads ``reliable: False`` with the
# ``short_history`` reason (#1758): a few release snapshots over a few days touch
# the same files in every commit, so they pass ``churn_is_degenerate``, yet every
# file only extended between snapshots reads as a ratchet. A span alone or a count
# alone still passes a long series of bundled snapshots, so both are required.
# Neither value is calibrated; the reason says so.
MIN_HISTORY_DAYS = 30
MIN_HISTORY_COMMITS = 30
SHORT_HISTORY = "short_history"

# A git call that times out or cannot start is made again before the scan
# degrades: a loaded machine, not the repository, caused the failure (#1686).
GIT_ATTEMPTS = 2

# Cap the files carried into run-context.json so a pathological repo can't bloat
# the bus; the scan still measures every file, only the report list is capped.
MAX_TOP_OFFENDERS = 10


@dataclass(frozen=True)
class AccretionFile:
    """A file whose line count only ever ratcheted upward.

    ``net_additions`` is the final accumulated additions - deletions (always
    positive for a flagged file). ``deletion_fraction`` is deletions over total
    churn across the whole history. ``time_span_months`` is the span from the
    file's first to last commit, a context cue for how long the ratchet ran.
    """

    path: str
    net_additions: int
    commit_count: int
    deletion_fraction: float
    time_span_months: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "net_additions": self.net_additions,
            "commit_count": self.commit_count,
            "deletion_fraction": round(self.deletion_fraction, 4),
            "time_span_months": round(self.time_span_months, 1),
        }


@dataclass
class AccretionScan:
    """Result of an accretion-ratchet scan.

    ``available`` is False when the directory is not a git repo or git is
    unreachable. ``reliable`` is False on degenerate history (shallow clone,
    squashed import) where the per-file commit distribution carries no signal -
    same verdict definition as every other churn consumer - on a rename fallback,
    and on a short history (``short_history``, #1758); ``reason`` names the cause
    except on degenerate history. ``files`` holds the
    flagged ``AccretionFile`` records, sorted by net additions descending.
    """

    available: bool
    reason: str = ""
    reliable: bool = True
    deletion_fraction_threshold: float = DELETION_FRACTION_THRESHOLD
    files: list[AccretionFile] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        top = self.files[:MAX_TOP_OFFENDERS]
        return {
            "available": self.available,
            "reason": self.reason,
            "reliable": self.reliable,
            "deletion_fraction_threshold": self.deletion_fraction_threshold,
            "total_accreting": len(self.files),
            "top_offenders": [f.to_dict() for f in top],
        }


@dataclass
class _FileHistory:
    """Per-file accumulation state, built up while walking the commit history."""

    additions: int = 0
    deletions: int = 0
    commit_count: int = 0
    first_time: int = 0
    last_time: int = 0
    # Running net delta after each commit, in author-time order. Monotonicity is
    # judged off this sequence, not the endpoints, so a file that grew, was cut
    # back, then grew again is not mistaken for a pure ratchet.
    net_sequence: list[int] = field(default_factory=list)


class GitUnavailable(RuntimeError):
    """A git call timed out or could not start on every attempt.

    A busy machine, not the repository, caused it, so the scan names the failure
    instead of reading it as "no commit history" (#1686).
    """


def _run_git(cmd: list[str]) -> str | None:
    """Stdout of a git call, or None when git refuses it.

    A non-zero exit (not a repository, or no commit yet) and a missing git binary
    are answers about the target and return None. A timeout or a failed start
    (``fork`` refused under load) is a fact about the machine: the call is tried
    ``GIT_ATTEMPTS`` times and then raises :class:`GitUnavailable`, so a loaded
    machine is never reported as "not a git repository" or "no commit history".
    """
    failure = ""
    for _ in range(GIT_ATTEMPTS):
        try:
            return subprocess.run(
                cmd, capture_output=True, text=True, encoding="utf-8", check=True,
                errors="replace", timeout=GIT_TIMEOUT_SECONDS,
            ).stdout
        except (subprocess.CalledProcessError, FileNotFoundError):
            return None
        except subprocess.TimeoutExpired:
            failure = f"timed out after {GIT_TIMEOUT_SECONDS}s"
        except OSError as exc:
            failure = f"could not start: {exc}"
    raise GitUnavailable(f"git {cmd[3]} {failure} on {GIT_ATTEMPTS} attempts")


def _repo_top(repo_root: Path) -> str | None:
    """Absolute repo top-level for ``repo_root``, or None if not in a git repo."""
    out = _run_git(["git", "-C", str(repo_root), "rev-parse", "--show-toplevel"])
    return None if out is None else out.strip()


def _numstat_rows(body: str) -> list[tuple[int, int, str, str]]:
    """``(added, removed, path, source)`` rows from one commit's ``--numstat -z`` body.

    A plain row is ``added\tremoved\tpath`` then NUL, with ``source`` empty. A
    rename row leaves the path empty and names the old and new paths as the next
    two NUL fields: ``source`` is the old path, ``path`` the new one, and the
    counts are the lines the rename really changed. Binary files (``-`` for
    added/removed) carry no line-count signal and are skipped.
    """
    rows: list[tuple[int, int, str, str]] = []
    fields = iter(body.split("\0"))
    for field_ in fields:
        parts = field_.strip("\n").split("\t")
        if len(parts) < 3:
            continue
        added_s, removed_s, path, source = parts[0], parts[1], parts[2], ""
        if not path:
            source = next(fields, "")
            path = next(fields, "")
        if not path or not added_s.isdigit() or not removed_s.isdigit():
            continue
        rows.append((int(added_s), int(removed_s), path, source))
    return rows


def _accumulate_history(
    repo_top: str, renames: Mapping[str, str] | None = None,
) -> dict[str, _FileHistory]:
    """Per-file growth from :func:`_read_history`, without the commit times.

    A test seam: the scan calls :func:`_read_history`; the tests read per-file
    histories through this.
    """
    return _read_history(repo_top, renames)[0]


def _read_history(
    repo_top: str, renames: Mapping[str, str] | None = None,
) -> tuple[dict[str, _FileHistory], list[int]]:
    """Walk the full numstat history and accumulate per-file growth.

    Returns the per-file histories and the author time of every non-merge commit
    walked, sorted, which the short-history check reads (#1758).

    Returns ``{repo-relative-path: _FileHistory}``. Each commit contributes its
    author time (``%at``) plus the numstat rows that follow it. The history is
    sorted by (author_time, sha) before accumulation so the running net-delta
    sequence is built in a clone-independent order - the essential
    reproducibility guarantee. Binary files (numstat ``-`` for added/removed)
    are skipped: they carry no line-count signal.

    ``renames`` is the historical-path to current-path map
    (``build_rename_map(...).paths``). Given it, the walk detects renames and
    copy-and-stub moves (``COPY_MOVE_ARGS``), credits a rename only its real line
    changes and folds every historical path into its current one. A copy (a
    rename-shaped row whose old path also has a row of its own in that commit)
    gives a new path the old path's history up to the move; a new path that
    already had a history is rewritten to the copied content instead. A move
    onto a path that still held lines takes those lines off it, unless they
    leave through a row of their own (a swap). ``None`` means rename history
    is unknown: the walk keeps ``--no-renames``, so no old-name commit is
    credited to a path it cannot be traced to.
    """
    # \x1e (RS) opens each commit record; the header is "<author_time> <sha>",
    # then a newline and the NUL-separated numstat fields.
    rename_mode = ["--no-renames"] if renames is None else list(COPY_MOVE_ARGS)
    cmd = [
        "git", "-C", repo_top, "log",
        "--no-merges", *rename_mode, "--numstat", "-z",
        "--pretty=format:\x1e%at %H",
    ]
    raw = _run_git(cmd)
    if raw is None:
        return {}, []
    current = renames or {}

    # Parse into (author_time, sha, [(added, removed, path), ...]) per commit,
    # then sort. We do NOT trust git's emission order: --reverse / traversal
    # order can differ across clones, so the ordering pin is an explicit sort
    # on (author_time, sha) rather than the order git happened to print.
    commits: list[tuple[int, str, list[tuple[int, int, str, str]]]] = []
    for chunk in raw.split("\x1e"):
        if not chunk.strip("\0\n "):
            continue
        head, _, body = chunk.partition("\n")
        header = head.split(" ", 1)
        if len(header) != 2:
            continue
        try:
            author_time = int(header[0])
        except ValueError:
            continue
        commits.append((author_time, header[1], _numstat_rows(body)))

    commits.sort(key=lambda c: (c[0], c[1]))

    histories: dict[str, _FileHistory] = defaultdict(_FileHistory)
    for author_time, _sha, rows in commits:
        merged, inherits = _commit_credits(rows, histories, current)
        for path, origin in inherits.items():
            histories[path] = _inherited(histories[origin])
        for path, (added, removed) in merged.items():
            hist = histories[path]
            hist.additions += added
            hist.deletions += removed
            hist.commit_count += 1
            if hist.first_time == 0:
                hist.first_time = author_time
            hist.last_time = author_time
            hist.net_sequence.append(hist.additions - hist.deletions)
    return histories, [c[0] for c in commits]


def _commit_credits(
    rows: list[tuple[int, int, str, str]],
    histories: Mapping[str, _FileHistory],
    current: Mapping[str, str],
) -> tuple[dict[str, tuple[int, int]], dict[str, str]]:
    """One commit's ``(added, removed)`` per current path, and its copy inheritances.

    ``histories`` is the state before the commit. The second map names each new
    path of a copy-and-stub move and the old path whose history it starts from.
    """
    # A commit that touched two names of one file (an old-name row folded onto
    # the current name) counts once.
    merged: dict[str, tuple[int, int]] = {}
    # Paths with a plain row of their own this commit. Under ``-B``, a
    # rename-shaped row whose source is one of them is a copy: the old path was
    # rewritten (a stub) and its old content moved on (#1870).
    kept = {path for _a, _r, path, source in rows if not source}
    inherits: dict[str, str] = {}

    def credit(path: str, added: int, removed: int) -> None:
        a0, r0 = merged.get(path, (0, 0))
        merged[path] = (a0 + added, r0 + removed)

    # Paths whose old content leaves through a rename-shaped row of their own.
    leaving = {source for _a, _r, _p, source in rows if source}
    for added, removed, path, source in rows:
        target = current.get(path, path)
        origin = current.get(source, source) if source else target
        size = _net(histories.get(origin))
        # Lines the new path held before this commit and gives up to the
        # incoming content: none when they leave through a row of their own (a
        # swap) or when the new path folds onto the old one.
        held = 0 if path in leaving or origin == target else _net(histories.get(target))
        if source and source in kept:
            # Copy-and-stub: the new path takes the history the old path held
            # before this commit; the old path keeps its own, and its own row
            # records the rewrite.
            if target not in histories and origin in histories:
                inherits[target] = origin
                credit(target, added, removed)
            else:
                # A new path that already had a history (a name used before),
                # or one the shared map folds onto the old path, takes the
                # copied content as one change, without the old path's commits.
                credit(target, max(0, size + added - removed), held)
            continue
        if origin == target:
            credit(target, added, removed)
            continue
        # A rename the map does not carry to the same current path splits the
        # history as --no-renames would: the old name gives up every line it
        # held and the new name takes the whole file. The old name was reused
        # (build_rename_map left it out), or, under -B, the move overwrote a
        # path that still had lines, which it gives up.
        if origin in histories:
            credit(origin, 0, size)
        credit(target, max(0, size + added - removed), held)
    return merged, inherits


def _net(hist: _FileHistory | None) -> int:
    """Lines a history holds now: additions minus deletions, 0 for none."""
    return 0 if hist is None else hist.additions - hist.deletions


def _inherited(hist: _FileHistory) -> _FileHistory:
    """A copy of ``hist`` for the new path of a copy-and-stub move (#1870)."""
    return replace(hist, net_sequence=list(hist.net_sequence))


def history_caveat(reason: str) -> str:
    """The hotspot page's disclaimer for an unreliable scan, from the scan's reason.

    A ``short_history`` reason reads "history too short to judge - <detail>";
    any other reason reads "history may be incomplete - <reason>", and an empty
    one (degenerate history) names a shallow or squashed repo (#1871, #1758).
    """
    code, _, detail = reason.partition(": ")
    if code == SHORT_HISTORY and detail:
        return f"history too short to judge - {detail}"
    return f"history may be incomplete - {reason or 'shallow/squashed repo'}"


def _short_history_reason(times: list[int]) -> str:
    """The ``short_history`` reason when the walk is under either minimum, else "".

    ``times`` is the sorted author time of every non-merge commit walked.
    """
    days = (times[-1] - times[0]) / 86400 if times else 0.0
    if days >= MIN_HISTORY_DAYS and len(times) >= MIN_HISTORY_COMMITS:
        return ""
    whole = int(days)
    return (
        f"{SHORT_HISTORY}: {len(times)} commit{'s' if len(times) != 1 else ''} over "
        f"{whole} day{'s' if whole != 1 else ''}, under the {MIN_HISTORY_COMMITS} commits "
        f"and {MIN_HISTORY_DAYS} days a reliable reading needs; both minimums are uncalibrated"
    )


def _is_monotonic_nondecreasing(sequence: list[int]) -> bool:
    """True when the running net-delta never falls below an earlier high.

    A single step down (a commit that deleted more than it added, net) breaks
    the ratchet - that is the deletion pressure the signal looks for. An empty
    or single-point sequence is vacuously monotonic.
    """
    return all(b >= a for a, b in zip(sequence, sequence[1:]))


def _build_accretion_file(
    path: str, hist: _FileHistory, deletion_threshold: float
) -> AccretionFile | None:
    """Promote one file's history to an AccretionFile, or None if it isn't accreting.

    Applies the multi-commit gate, the monotonic-growth test, and the
    deletion-fraction threshold. A file passes only when it grew across multiple
    commits, its running net-delta never came back down, and its deletions stayed
    below ``deletion_threshold`` share of total churn. The threshold is the
    caller's value (see :func:`scan_accretion_ratchet`) so the cut applied is the
    one reported, with no second filter downstream. Documentation files
    (:data:`DOC_SUFFIXES`) are never promoted.
    """
    if Path(path).suffix.lower() in DOC_SUFFIXES:
        return None
    if hist.commit_count < MIN_COMMITS_FOR_ACCRETION:
        return None

    total_churn = hist.additions + hist.deletions
    if total_churn == 0:
        return None
    deletion_fraction = hist.deletions / total_churn
    if deletion_fraction >= deletion_threshold:
        return None

    net = hist.additions - hist.deletions
    # A net-zero or net-negative file is not accreting even if its history reads
    # as non-decreasing (e.g. a file that was only ever deleted from).
    if net <= 0:
        return None
    if not _is_monotonic_nondecreasing(hist.net_sequence):
        return None

    span_days = max(0, (hist.last_time - hist.first_time)) / 86400
    time_span_months = span_days / DAYS_PER_MONTH
    return AccretionFile(
        path=path,
        net_additions=net,
        commit_count=hist.commit_count,
        deletion_fraction=deletion_fraction,
        time_span_months=time_span_months,
    )


def scan_accretion_ratchet(
    repo_root: Path,
    deletion_threshold: float = DELETION_FRACTION_THRESHOLD,
    rename_map: RenameMap | None = None,
) -> AccretionScan:
    """Full pipeline: parse numstat history -> accumulate -> flag pure-growth files.

    Returns an :class:`AccretionScan`. ``available`` is False when ``repo_root``
    is not inside a git repo or git is unreachable; ``reliable`` is False on
    degenerate or short history. Flagged files are sorted by net additions descending,
    then by path for a stable tie-break. ``rename_map`` is the run's shared
    :class:`RenameMap`; without one the scan builds its own.
    """
    try:
        repo_top = _repo_top(repo_root)
        if repo_top is None:
            return AccretionScan(available=False, reason="not a git repository")

        if rename_map is None:
            rename_map = build_rename_map(Path(repo_top), top=repo_top)
        reason = "" if rename_map.complete else "rename history unreadable"
        try:
            histories, times = _read_history(
                repo_top, rename_map.paths if rename_map.complete else None,
            )
        except GitUnavailable as exc:
            if not rename_map.complete:
                raise
            # Rename detection is the walk's extra cost: on a repository where
            # it cannot finish, read without it rather than report nothing.
            histories, times = _read_history(repo_top, None)
            reason = f"rename detection unavailable: {exc}"
        if not histories:
            return AccretionScan(available=False, reason="no commit history")

        # Degenerate history (every file ~1 commit: shallow clone, squashed
        # import) means the accumulation sequence carries no signal. Report what
        # we found but mark it unreliable so nothing downstream reads it as a
        # clean bill of health. Same verdict definition as git_churn.
        commit_counts = [h.commit_count for h in histories.values()]
        degenerate = churn_is_degenerate(commit_counts)
        reliable = not degenerate
        # Without renames, a moved file's history splits at the move: the
        # result is the --no-renames reading, named rather than passed off as
        # the full one.
        if reason:
            reliable = False
        # A short history passes the degenerate check yet carries too few
        # snapshots to tell a ratchet from ordinary early growth (#1758). A
        # rename fallback reason, already set, keeps its place, and degenerate
        # history keeps its empty reason, so a shallow clone still reads as
        # shallow/squashed (its fix is a full fetch), not as a short history.
        short = _short_history_reason(times)
        if short:
            reliable = False
            if not degenerate:
                reason = reason or short

        files: list[AccretionFile] = []
        for path, hist in histories.items():
            accreting = _build_accretion_file(path, hist, deletion_threshold)
            if accreting is not None:
                files.append(accreting)

        files.sort(key=lambda f: (-f.net_additions, f.path))
        return AccretionScan(
            available=True,
            reason=reason,
            reliable=reliable,
            deletion_fraction_threshold=deletion_threshold,
            files=files,
        )
    except Exception as exc:  # noqa: BLE001 - degrade, never crash the core
        return AccretionScan(
            available=False, reason=f"{type(exc).__name__}: {exc}"
        )


def main() -> int:
    import argparse
    import time

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("repo_root", type=Path)
    ap.add_argument(
        "--deletion-threshold", type=float, default=DELETION_FRACTION_THRESHOLD,
        help="flag files whose deletion fraction is below this (default 0.15)",
    )
    ap.add_argument("--json", type=Path, help="write full summary JSON here")
    args = ap.parse_args()

    t0 = time.monotonic()
    scan = scan_accretion_ratchet(args.repo_root.resolve(), args.deletion_threshold)
    elapsed = time.monotonic() - t0
    s = scan.summary()
    s["elapsed_seconds"] = round(elapsed, 2)

    if args.json:
        args.json.write_text(json.dumps(s, indent=2))

    if not scan.available:
        print(f"unavailable: {scan.reason}")
        return 1
    reliability = (
        "reliable" if scan.reliable
        else f"UNRELIABLE ({scan.reason or 'degenerate history'})"
    )
    print(
        f"scanned in {elapsed:.2f}s  threshold={scan.deletion_fraction_threshold} "
        f"deletion-fraction  {reliability}"
    )
    print(f"accreting files: {s['total_accreting']}")
    print("\ntop offenders (net additions, never meaningfully cut back):")
    for f in s["top_offenders"]:
        print(
            f"  +{f['net_additions']:>7}  {f['commit_count']:>3} commits  "
            f"del {f['deletion_fraction']:.2f}  over {f['time_span_months']:.1f}mo  "
            f"{f['path']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
