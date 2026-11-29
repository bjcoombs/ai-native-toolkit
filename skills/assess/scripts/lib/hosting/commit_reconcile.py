"""Every default-branch commit in the census period, matched to the change it came through (#1670).

The census (``lib/hosting/merged_census.py``, #1668) lists the changes merged in an absolute
``--period``. This module proves the other direction: every commit that landed on the default
branch in the period came through one of them. It reads the first-parent commits of the
default branch from the local clone, matches each to a change, and fails closed.

Default branch. The platform names it (GitHub ``GET repos/<slug>`` ``default_branch``, GitLab
``projects/<id>`` ``default_branch``): a local ``origin/HEAD`` can still name a branch the
remote no longer uses. Its history is read from ``refs/remotes/<remote>/<name>``, where the
remote is the one the census read (``origin``, else the sole remote, as
``gh_cli.git_remote_url`` picks it), else a local branch of that name; with neither the read is ``no_default_branch`` (the checked-out branch is
never taken). The read is one call and counts toward the ceiling.

Commits. ``git log --first-parent`` over that ref. A commit is in the period when its
committer date, in UTC, falls on one of the period's days. A merge, squash or rebase merge
stamps the committer date at the merge, but a direct push keeps the date the commit was made:
a commit made before the period and pushed in it is out of ``commit_count``, neither linked
nor unlinked. Git cannot see a push time, so ``unlinked_commit_count`` 0 is no proof that no
commit was pushed directly. A shallow clone is ``shallow_clone``: the history in the period
may be cut. The clone is read as fetched, so fetch before a period that reaches the day of
the run.

Matching, in order, each commit once. Only census changes whose base is the default branch
count (GitHub ``baseRefName``, GitLab ``target_branch``): a change merged into another branch
that was then pushed to the default branch never links a commit.

1. Linked by merge commit, no call: GitHub ``mergeCommit.oid`` of such a change (the merge
   commit, the squash commit, or the last commit of a rebase merge); GitLab
   ``merge_commit_sha``, ``squash_commit_sha`` and, for a fast-forward merge, the head
   ``sha``.
2. Looked up, one REST call per commit (#1660 question 12): GitHub ``GET
   repos/<slug>/commits/<sha>/pulls``, GitLab
   ``projects/<id>/repository/commits/<sha>/merge_requests``. Linked only to a returned change
   that is merged, targets the default branch and is in the census; the earlier commits of a
   rebase merge link here. Anything else is unlinked: a direct push, or a commit only a change
   outside the period or the default branch holds.

Bot identities. A commit's author e-mail and name are whatever the person who made it set, so
an ``[identities] bots`` entry never excludes a commit unchecked: a direct push made under a
bot's address would otherwise read as clean. A bot's commit is looked up like any other; one a
change carried links, and one no change carried is unlinked. ``bot_identity_unlinked_count``
says how many of the unlinked commits carry a bot identity (``lib.agent_identity
.ConfirmedIdentities``), so a reader can tell merge-queue and housekeeping commits from a
person's push without the count ever hiding one.

Ceiling. At most ``LOOKUP_CEILING`` (500) calls, the default-branch read and retries included.
When more commits need a lookup than the calls left, none is made and the reconciliation is
``truncated``. A call refused with HTTP 502 or 504, or the CLI timeout, is read again once; a
second refusal is ``truncated``, any other refusal its code (``no_access``, ``not_found``,
``rate_limited``, ``gh_error``, ...).

Fails closed. An incomplete census is ``census_incomplete`` and nothing is read. On any
failure ``linked_commit_count``, ``unlinked_commit_count`` and ``bot_identity_unlinked_count``
read null; ``commit_count`` stays when the local read finished and reads null when it did not.

Value. ``commit_reconciliation`` is the private ``network=True`` registry entry (reads
``repo_root``, ``merged_census``, ``fleet_config``); its :class:`CommitReconciliation` holds
the linked (sha, change reference: ``"901"`` on GitHub, ``"!42"`` on GitLab) and unlinked
SHAs, the unlinked ones with a bot identity, and (``looked_up``) the linked ones a lookup
linked rather than a merge commit, for the evidence export, which counts the two kinds of
link apart (#1672): a merge-commit link rests on a SHA the census row holds, a lookup link
on the platform's commit-to-change association. None when the census is unavailable. The published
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
from lib.hosting.merged_sample import _too_heavy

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
    bot_identity: tuple[str, ...] = ()  # unlinked commits whose author is an [identities] bot
    lookups: int = 0
    looked_up: tuple[str, ...] = ()  # linked commits a lookup linked, not a merge commit


class ReconciliationFields(TypedDict, total=False):
    """The fields :func:`reconciliation_fields` adds to ``change_census``."""

    reconciliation_complete: bool
    reconciliation_incomplete_reason: str
    commit_count: int | None
    linked_commit_count: int | None
    unlinked_commit_count: int | None
    bot_identity_unlinked_count: int | None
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


class _Calls:
    """The calls one reconciliation makes against ``LOOKUP_CEILING``, each read again once on
    a gateway error or timeout."""

    def __init__(self) -> None:
        self.made = 0

    def call(self, read: Callable[[], Any]) -> Any:
        for attempt in (0, 1):
            if self.made >= LOOKUP_CEILING:
                raise _Stop("truncated")
            self.made += 1
            try:
                return read()
            except GhUnavailable as e:
                if attempt or not _too_heavy(e):
                    raise _Stop("truncated" if _too_heavy(e) else _code(e)) from None
        raise _Stop("truncated")  # not reached: the second attempt returns or raises


def _code(e: GhUnavailable) -> str:
    code = e.reason.split(":", 1)[0].strip()
    return code if code.isidentifier() and code.islower() else "unavailable"


def _platform_default(census: MergedCensus, calls: _Calls) -> str:
    """The default branch's name, as the platform reports it."""
    source = census.source
    if isinstance(source, GithubRepo):
        got = calls.call(lambda: gh_json(["api", f"repos/{source.slug}"], cache=False))
    elif isinstance(source, GitlabProject):
        got = calls.call(lambda: glab_api(source, f"projects/{source.encoded}", cache=False))
    else:
        raise _Stop("no_remote")
    name = got.get("default_branch") if isinstance(got, dict) else None
    if not isinstance(name, str) or not name:
        raise _Stop("no_default_branch")
    return name


def _remote_name(repo_root: Path) -> str | None:
    """The remote the census read: ``origin``, else the sole remote (``gh_cli.git_remote_url``)."""
    remotes = (_git(repo_root, "remote") or "").split()
    if "origin" in remotes:
        return "origin"
    return remotes[0] if len(remotes) == 1 else None


def _branch_ref(repo_root: Path, name: str) -> str:
    remote = _remote_name(repo_root)
    tracking = [f"refs/remotes/{remote}/{name}"] if remote else []
    for ref in (*tracking, f"refs/heads/{name}"):
        if _git(repo_root, "rev-parse", "--verify", "-q", f"{ref}^{{commit}}") is not None:
            return ref
    raise _Stop("no_default_branch")


def local_commits(repo_root: Path, census: MergedCensus, ref: str) -> list[LocalCommit]:
    """``ref``'s first-parent commits in the census period, newest first. Raises ``_Stop``
    with the reason code when the clone cannot answer."""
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


def _base(census: MergedCensus, change: dict[str, Any]) -> Any:
    return change.get("baseRefName" if census.provider == "github" else "target_branch")


def _reference(census: MergedCensus, change: dict[str, Any]) -> str:
    return str(change.get("number")) if census.provider == "github" else f"!{change.get('iid')}"


def _merge_keys(census: MergedCensus, default: str) -> dict[str, str]:
    """Each SHA a census change into the default branch landed as -> the change's reference."""
    keys: dict[str, str] = {}
    for change in census.changes:
        if _base(census, change) != default:
            continue
        if census.provider == "github":
            merge = change.get("mergeCommit")
            shas = [merge.get("oid") if isinstance(merge, dict) else None]
        else:
            shas = [change.get(n) for n in ("merge_commit_sha", "squash_commit_sha", "sha")]
        for sha in shas:
            if isinstance(sha, str) and sha:
                keys.setdefault(sha, _reference(census, change))
    return keys


def _bots(fleet_config: FleetConfig | None) -> ConfirmedIdentities:
    if fleet_config is None:
        return ConfirmedIdentities()
    return ConfirmedIdentities.from_section(cast(Mapping[str, object], identities_section(fleet_config)))


def _lookup(census: MergedCensus, sha: str, calls: _Calls, default: str,
            members: frozenset[str]) -> str | None:
    """The census change into the default branch that a lookup says carried ``sha``, or None."""
    source = census.source
    if isinstance(source, GithubRepo):
        got = calls.call(lambda: gh_json(["api", f"repos/{source.slug}/commits/{sha}/pulls"], cache=False))
        found = [str(pr.get("number")) for pr in got if isinstance(pr, dict) and pr.get("merged_at")
                 and isinstance(pr.get("base"), dict) and pr["base"].get("ref") == default] \
            if isinstance(got, list) else None
    elif isinstance(source, GitlabProject):
        got = calls.call(lambda: glab_api(
            source, f"projects/{source.encoded}/repository/commits/{sha}/merge_requests", cache=False))
        found = [f"!{mr.get('iid')}" for mr in got if isinstance(mr, dict) and mr.get("state") == "merged"
                 and mr.get("target_branch") == default] if isinstance(got, list) else None
    else:
        raise _Stop("no_remote")
    if found is None:
        raise _Stop("gh_bad_json" if census.provider == "github" else "glab_bad_json")
    return next((ref for ref in found if ref in members), None)


def commit_reconciliation(repo_root: Path, merged_census: CensusOrReason,
                          fleet_config: FleetConfig | None) -> CommitReconciliation | None:
    """The ``commit_reconciliation`` registry value (see the module docstring)."""
    if isinstance(merged_census, dict):
        return None  # no census: nothing to reconcile against
    census = merged_census
    if not census.complete:
        return CommitReconciliation(False, "census_incomplete", None)
    calls = _Calls()
    try:
        if (_git(repo_root, "rev-parse", "--is-shallow-repository") or "").strip() == "true":
            raise _Stop("shallow_clone")
        default = _platform_default(census, calls)
        commits = local_commits(repo_root, census, _branch_ref(repo_root, default))
    except _Stop as e:
        return CommitReconciliation(False, e.code, None, lookups=calls.made)
    keys, bots = _merge_keys(census, default), _bots(fleet_config)
    members = frozenset(_reference(census, c) for c in census.changes if _base(census, c) == default)
    linked: list[tuple[str, str]] = []
    pending: list[LocalCommit] = []
    for c in commits:
        if c.sha in keys:
            linked.append((c.sha, keys[c.sha]))
        else:
            pending.append(c)  # a bot identity is looked up too: an author address can be set by anyone
    if len(pending) > LOOKUP_CEILING - calls.made:
        return CommitReconciliation(False, "truncated", len(commits), lookups=calls.made)
    unlinked: list[str] = []
    bot_identity: list[str] = []
    looked_up: list[str] = []
    try:
        for c in pending:
            ref = _lookup(census, c.sha, calls, default, members)
            if ref is not None:
                linked.append((c.sha, ref))
                looked_up.append(c.sha)
                continue
            unlinked.append(c.sha)
            if bots.class_of(identity_keys(c.email, c.name)) == "bot":
                bot_identity.append(c.sha)
    except _Stop as e:
        return CommitReconciliation(False, e.code, len(commits), lookups=calls.made)
    return CommitReconciliation(True, None, len(commits), tuple(linked), tuple(unlinked),
                                tuple(bot_identity), calls.made, tuple(looked_up))


def reconciliation_fields(rec: CommitReconciliation) -> ReconciliationFields:
    """The counts the ``change_census`` block publishes: no SHA."""
    fields: ReconciliationFields = {
        "reconciliation_complete": rec.complete,
        "commit_count": rec.commit_count,
        "linked_commit_count": len(rec.linked) if rec.complete else None,
        "unlinked_commit_count": len(rec.unlinked) if rec.complete else None,
        "bot_identity_unlinked_count": len(rec.bot_identity) if rec.complete else None,
        "commit_lookups": rec.lookups,
        "commit_lookup_ceiling": LOOKUP_CEILING,
    }
    if not rec.complete:
        fields["reconciliation_incomplete_reason"] = rec.reason or "unavailable"
    return fields
