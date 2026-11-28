"""Every default-branch commit in the census period, matched to the change it came through (#1670).

The census (``lib/hosting/merged_census.py``, #1668) lists the changes merged in an absolute
``--period``. This module proves the other direction: every commit that landed on the default
branch in the period came through one of them. It reads the first-parent commits of the
default branch from the local clone, matches each to a change, and fails closed.

Commits. ``git log --first-parent --format=%H %ct %ae %an`` over the default branch:
``refs/remotes/origin/HEAD``'s target when the clone has one, else a local ``main`` or
``master``; with none of these the read is ``no_default_branch`` (the checked-out branch is
never taken, since a feature branch would read as the default). A commit is in the period
when its committer date, in UTC, falls on one of the period's days; a merge, squash or rebase
merge stamps the committer date at the merge. A shallow clone is ``shallow_clone``: the
history in the period may be cut. The clone is read as fetched, so fetch before a period that
reaches the day of the run.

Matching, in order, each commit once:

1. Linked by merge commit, no call: GitHub ``mergeCommit.oid`` of a census change (the
   merge commit, the squash commit, or the last commit of a rebase merge); GitLab
   ``merge_commit_sha``, ``squash_commit_sha`` and, for a fast-forward merge, the head
   ``sha``.
2. Excluded, no call: a commit whose author e-mail or noreply login is in ``[identities]
   bots`` (merge-queue and housekeeping commits; ``lib.agent_identity.ConfirmedIdentities``).
   Excluded is never unlinked. A bot commit that a change merged links in step 1.
3. Looked up, one REST call per commit (#1660 question 12): GitHub ``GET
   repos/<slug>/commits/<sha>/pulls``, linked when a returned pull request has ``merged_at``;
   GitLab ``projects/<id>/repository/commits/<sha>/merge_requests``, linked when a returned
   merge request is ``merged``. The earlier commits of a rebase merge link here. Anything else
   is unlinked: a direct push.

Ceiling. At most ``LOOKUP_CEILING`` (500) lookups, retries included. When more commits need
one, no lookup is made and the reconciliation is ``truncated``. A lookup refused with HTTP 502
or 504, or the CLI timeout, is read again once; a second refusal is ``truncated``, any other
refusal its code (``no_access``, ``not_found``, ``rate_limited``, ``gh_error``, ...).

Fails closed. An incomplete census is ``census_incomplete`` and nothing is read. On any
failure ``linked_commit_count`` and ``unlinked_commit_count`` read null; ``commit_count`` and
``excluded_commit_count`` stay when the local read finished (a lookup failure does not change
them) and read null when it did not.

Value. ``commit_reconciliation`` is the private ``network=True`` registry entry (reads
``repo_root``, ``merged_census``, ``fleet_config``); its :class:`CommitReconciliation` holds
the linked (sha, change reference: ``"901"`` on GitHub, ``"!42"`` on GitLab), unlinked and
excluded SHAs for the evidence export. None when the census is unavailable. The published
``change_census`` block takes only :func:`reconciliation_fields`: counts, a flag and a reason
code, never a SHA. Lookups pass ``cache=False``: their responses carry logins. Tests:
``tests/test_commit_reconcile.py``.
"""
from __future__ import annotations

import subprocess
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any, TypedDict, cast

from lib.agent_identity import ConfirmedIdentities, identity_keys
from lib.fleet_config import FleetConfig, identities_section
from lib.hosting.gh_cli import GhUnavailable, GithubRepo, gh_json
from lib.hosting.gitlab_cli import GitlabProject, glab_api
from lib.hosting.merged_sample import RETRY_STATUSES

if TYPE_CHECKING:
    from lib.hosting.merged_census import CensusOrReason, MergedCensus

# The most per-commit lookups one reconciliation makes, retries included.
LOOKUP_CEILING = 500

GIT_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class LocalCommit:
    sha: str
    email: str
    name: str


@dataclass(frozen=True)
class CommitReconciliation:
    """The result (see the module docstring). ``commit_count`` is None when the local read
    did not finish; ``reason`` is set exactly when ``complete`` is False."""

    complete: bool
    reason: str | None
    commit_count: int | None
    linked: tuple[tuple[str, str], ...] = ()
    unlinked: tuple[str, ...] = ()
    excluded: tuple[str, ...] = ()
    lookups: int = 0


class ReconciliationFields(TypedDict, total=False):
    """The fields :func:`reconciliation_fields` adds to ``change_census``."""

    reconciliation_complete: bool
    reconciliation_incomplete_reason: str
    commit_count: int | None
    linked_commit_count: int | None
    unlinked_commit_count: int | None
    excluded_commit_count: int | None
    commit_lookups: int
    commit_lookup_ceiling: int


class _Stop(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _git(repo_root: Path, *args: str) -> str | None:
    try:
        proc = subprocess.run(["git", "-C", str(repo_root), *args], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=GIT_TIMEOUT_SECONDS)
    except FileNotFoundError:
        raise _Stop("git_not_installed") from None
    except subprocess.TimeoutExpired:
        raise _Stop("git_timeout") from None
    return proc.stdout if proc.returncode == 0 else None


def _default_ref(repo_root: Path) -> str:
    head = (_git(repo_root, "symbolic-ref", "-q", "refs/remotes/origin/HEAD") or "").strip()
    candidates = [head] if head else []
    candidates += ["refs/heads/main", "refs/heads/master"]
    for ref in candidates:
        if _git(repo_root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}") is not None:
            return ref
    raise _Stop("no_default_branch")


def local_commits(repo_root: Path, census: MergedCensus) -> list[LocalCommit]:
    """The default branch's first-parent commits in the census period, newest first.
    Raises ``_Stop`` with the reason code when the clone cannot answer."""
    if (_git(repo_root, "rev-parse", "--is-shallow-repository") or "").strip() == "true":
        raise _Stop("shallow_clone")
    ref = _default_ref(repo_root)
    out = _git(repo_root, "log", "--first-parent", "--format=%H%x1f%ct%x1f%ae%x1f%an", ref, "--")
    if out is None:
        raise _Stop("git_error")
    commits: list[LocalCommit] = []
    for line in out.splitlines():
        parts = line.split("\x1f")
        if len(parts) != 4 or not parts[1].isdigit():
            raise _Stop("git_error")
        day = datetime.fromtimestamp(int(parts[1]), tz=timezone.utc).date()
        if census.period.start <= day <= census.period.end:
            commits.append(LocalCommit(parts[0], parts[2], parts[3]))
    return commits


def _merge_keys(census: MergedCensus) -> dict[str, str]:
    """Each SHA a census change landed as -> the change's reference."""
    keys: dict[str, str] = {}
    for change in census.changes:
        if census.provider == "github":
            merge = change.get("mergeCommit")
            oid = merge.get("oid") if isinstance(merge, dict) else None
            if isinstance(oid, str) and oid:
                keys[oid] = str(change.get("number"))
            continue
        ref = f"!{change.get('iid')}"
        for name in ("merge_commit_sha", "squash_commit_sha", "sha"):
            sha = change.get(name)
            if isinstance(sha, str) and sha:
                keys.setdefault(sha, ref)
    return keys


def _bots(fleet_config: FleetConfig | None) -> ConfirmedIdentities:
    if fleet_config is None:
        return ConfirmedIdentities()
    return ConfirmedIdentities.from_section(cast(Mapping[str, object], identities_section(fleet_config)))


def _github_lookup(repo: GithubRepo) -> Callable[[str], str | None]:
    def lookup(sha: str) -> str | None:
        got = gh_json(["api", f"repos/{repo.slug}/commits/{sha}/pulls"], cache=False)
        if not isinstance(got, list):
            raise GhUnavailable("gh_bad_json: a commit's pull requests were not a list")
        merged = [pr for pr in got if isinstance(pr, dict) and pr.get("merged_at")]
        return str(merged[0].get("number")) if merged else None
    return lookup


def _gitlab_lookup(project: GitlabProject) -> Callable[[str], str | None]:
    def lookup(sha: str) -> str | None:
        got = glab_api(project, f"projects/{project.encoded}/repository/commits/{sha}/merge_requests",
                       cache=False)
        if not isinstance(got, list):
            raise GhUnavailable("glab_bad_json: a commit's merge requests were not a list")
        merged = [mr for mr in got if isinstance(mr, dict) and mr.get("state") == "merged"]
        return f"!{merged[0].get('iid')}" if merged else None
    return lookup


def _code(e: GhUnavailable) -> str:
    code = e.reason.split(":", 1)[0].strip()
    return code if code.isidentifier() and code.islower() else "unavailable"


def _too_heavy(e: GhUnavailable) -> bool:
    return e.status in RETRY_STATUSES or e.reason.startswith(("gh_timeout", "glab_timeout"))


def _lookup_fn(census: MergedCensus) -> Callable[[str], str | None]:
    source: Any = census.source
    if isinstance(source, GithubRepo):
        return _github_lookup(source)
    if isinstance(source, GitlabProject):
        return _gitlab_lookup(source)
    raise _Stop("no_remote")


def commit_reconciliation(repo_root: Path, merged_census: CensusOrReason,
                          fleet_config: FleetConfig | None) -> CommitReconciliation | None:
    """The ``commit_reconciliation`` registry value (see the module docstring)."""
    if isinstance(merged_census, dict):
        return None  # no census: nothing to reconcile against
    census = merged_census
    if not census.complete:
        return CommitReconciliation(False, "census_incomplete", None)
    try:
        commits = local_commits(repo_root, census)
    except _Stop as e:
        return CommitReconciliation(False, e.code, None)
    keys, bots = _merge_keys(census), _bots(fleet_config)
    linked: list[tuple[str, str]] = []
    excluded: list[str] = []
    pending: list[str] = []
    for c in commits:
        if c.sha in keys:
            linked.append((c.sha, keys[c.sha]))
        elif bots.class_of(identity_keys(c.email, c.name)) == "bot":
            excluded.append(c.sha)
        else:
            pending.append(c.sha)
    partial = CommitReconciliation(False, "truncated", len(commits), excluded=tuple(excluded))
    if len(pending) > LOOKUP_CEILING:
        return partial
    lookups = 0
    unlinked: list[str] = []
    try:
        lookup = _lookup_fn(census)
        for sha in pending:
            ref: str | None = None
            for attempt in (0, 1):
                if lookups >= LOOKUP_CEILING:
                    raise _Stop("truncated")
                lookups += 1
                try:
                    ref = lookup(sha)
                    break
                except GhUnavailable as e:
                    if attempt or not _too_heavy(e):
                        raise _Stop("truncated" if _too_heavy(e) else _code(e)) from None
            if ref is None:
                unlinked.append(sha)
            else:
                linked.append((sha, ref))
    except _Stop as e:
        return CommitReconciliation(False, e.code, len(commits), excluded=tuple(excluded), lookups=lookups)
    return CommitReconciliation(True, None, len(commits), tuple(linked), tuple(unlinked),
                                tuple(excluded), lookups)


def reconciliation_fields(rec: CommitReconciliation) -> ReconciliationFields:
    """The counts the ``change_census`` block publishes: no SHA."""
    fields: ReconciliationFields = {
        "reconciliation_complete": rec.complete,
        "commit_count": rec.commit_count,
        "linked_commit_count": len(rec.linked) if rec.complete else None,
        "unlinked_commit_count": len(rec.unlinked) if rec.complete else None,
        "excluded_commit_count": None if rec.commit_count is None else len(rec.excluded),
        "commit_lookups": rec.lookups,
        "commit_lookup_ceiling": LOOKUP_CEILING,
    }
    if not rec.complete:
        fields["reconciliation_incomplete_reason"] = rec.reason or "unavailable"
    return fields
