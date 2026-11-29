"""Tests for reconciling default-branch commits with census changes (lib/hosting/commit_reconcile.py, #1670).

The clone is a real git repository built in ``tmp_path`` with fixed commit dates; the census is
built directly as a ``MergedCensus``; ``gh`` and ``glab`` are stubbed at the process boundary
(``run_cli``). Every fixture is invented: the people are ``dev-one@example.com`` and
``dev-two@example.com``, the automation account ``release-bot@example.com``, the repository
``example-org/widgets``. Nothing reaches the network.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import lib.hosting.commit_reconcile as cr
import lib.hosting.gh_cli as gh_cli
import lib.hosting.gitlab_cli as gitlab_cli
import lib.hosting.merged_census as mc
import lib.hosting.merged_sample as ms
from lib.counts_only.content_free import counts_only_scans
from lib.fleet_config import parse_fleet_config
from lib.hosting.gh_cli import GithubRepo
from lib.hosting.gitlab_cli import GitlabProject
from lib.hosting.platform_cli import CliResult
from lib.run import signals

REPO = GithubRepo("example-org", "widgets")
PROJECT = GitlabProject("gitlab.example.com", "example-org/widgets")
PERIOD = mc.Period(date(2026, 7, 1), date(2026, 9, 30))
BOTS = parse_fleet_config('[identities]\nbots = ["release-bot@example.com"]\n')

RECONCILE_FIELDS = ("commit_count", "linked_commit_count", "unlinked_commit_count",
                    "bot_identity_unlinked_count")

# Variables that point git at another repository; a hook can set them around pytest.
_GIT_LOCATION = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX")


@pytest.fixture(autouse=True)
def _own_repositories(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _GIT_LOCATION:
        monkeypatch.delenv(name, raising=False)


def _env(**extra: str) -> dict[str, str]:
    return {**{k: v for k, v in os.environ.items() if k not in _GIT_LOCATION}, **extra}


def _git(repo: Path, *args: str, when: str = "2026-06-15T12:00:00Z",
         email: str = "dev-one@example.com") -> str:
    env = _env(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when, GIT_AUTHOR_NAME="Dev",
               GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME="Dev", GIT_COMMITTER_EMAIL=email)
    out = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                         encoding="utf-8", errors="replace", env=env, check=True)
    return out.stdout.strip()


def _commit(repo: Path, name: str, when: str, email: str = "dev-one@example.com") -> str:
    (repo / name).write_text(name, encoding="utf-8")
    _git(repo, "add", name, when=when, email=email)
    _git(repo, "commit", "-qm", f"change {name}", when=when, email=email)
    return _git(repo, "rev-parse", "HEAD")


class Clone:
    """The default branch: a base before the period, then a merge commit (change 901), a
    squash merge (902), a two-commit rebase merge (903), a direct push and a bot commit
    inside it, and one commit after it."""

    def __init__(self, root: Path) -> None:
        root.mkdir()
        self.root = root
        _git(root, "init", "-q", "-b", "main")
        self.base = _commit(root, "base", "2026-06-15T12:00:00Z")
        _git(root, "checkout", "-qb", "feature")
        self.feature = _commit(root, "feature", "2026-07-02T09:00:00Z", "dev-two@example.com")
        _git(root, "checkout", "-q", "main")
        _git(root, "merge", "-q", "--no-ff", "-m", "merge 901", "feature", when="2026-07-02T10:00:00Z")
        self.merge = _git(root, "rev-parse", "HEAD")
        self.squash = _commit(root, "squash", "2026-07-10T10:00:00Z")
        self.rebase_first = _commit(root, "rebase-a", "2026-08-01T10:00:00Z")
        self.rebase_last = _commit(root, "rebase-b", "2026-08-01T10:00:00Z")
        self.direct = _commit(root, "direct", "2026-08-15T10:00:00Z")
        self.bot = _commit(root, "bot", "2026-09-01T10:00:00Z", "release-bot@example.com")
        _commit(root, "later", "2026-10-05T10:00:00Z")


@pytest.fixture
def clone(tmp_path: Path) -> Clone:
    return Clone(tmp_path / "widgets")


def _pr(number: int, merge_sha: str, base: str = "main") -> dict[str, Any]:
    return {"number": number, "mergedAt": "2026-08-01T10:00:00Z", "baseRefName": base,
            "author": {"login": "dev-one"}, "mergedBy": {"login": "dev-two"},
            "reviews": [], "comments": [], "headRefOid": "0" * 40,
            "mergeCommit": {"oid": merge_sha}, "closingIssuesReferences": []}


def _census(clone: Clone, *, complete: bool = True,
            extra: tuple[dict[str, Any], ...] = ()) -> mc.MergedCensus:
    changes = (_pr(901, clone.merge), _pr(902, clone.squash), _pr(903, clone.rebase_last), *extra)
    return mc.MergedCensus("github", PERIOD, changes, (False,) * len(changes), complete,
                           None if complete else "truncated", 3, source=REPO)


class FakeGh:
    """``gh api repos/<slug>`` (default branch ``main``) and ``gh api
    repos/<slug>/commits/<sha>/pulls``: ``pulls`` maps a sha to its pull requests (none for any
    other); ``refuse`` maps a sha to the stderr line of each refusal in turn."""

    def __init__(self, pulls: dict[str, list[dict[str, Any]]],
                 refuse: dict[str, list[str]] | None = None) -> None:
        self.pulls = pulls
        self.refuse = {k: list(v) for k, v in (refuse or {}).items()}
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], timeout: int, cache: bool = True) -> CliResult:
        self.calls.append(cmd)
        assert cache is False, "a commit's pull requests carry logins: never cached"
        if cmd[1:] == ["api", "repos/example-org/widgets"]:
            return CliResult(0, json.dumps({"default_branch": "main"}), "")
        assert cmd[1] == "api" and cmd[2].startswith("repos/example-org/widgets/commits/")
        sha = cmd[2].split("/")[4]
        if self.refuse.get(sha):
            return CliResult(1, "", self.refuse[sha].pop(0) + "\n")
        return CliResult(0, json.dumps(self.pulls.get(sha, [])), "")

    @property
    def lookups(self) -> list[list[str]]:
        return [c for c in self.calls if "/commits/" in c[2]]


def _reconcile(monkeypatch: pytest.MonkeyPatch, clone: Clone, fake: FakeGh,
               census: mc.CensusOrReason | None = None) -> cr.CommitReconciliation | None:
    monkeypatch.setattr(gh_cli, "run_cli", fake)
    return cr.commit_reconciliation(clone.root, census if census is not None else _census(clone), BOTS)


def _merged(number: int, base: str = "main") -> dict[str, Any]:
    return {"number": number, "merged_at": "2026-08-01T10:00:01Z", "user": {"login": "dev-one"},
            "base": {"ref": base}}


# ---- GitHub -------------------------------------------------------------------------

def test_merge_squash_and_rebase_merges_link_and_a_direct_push_is_unlinked(monkeypatch, clone) -> None:
    fake = FakeGh({clone.rebase_first: [_merged(903)]})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and rec.complete and rec.reason is None
    assert rec.commit_count == 6  # merge, squash, two rebased, direct push, bot; the side branch is not first-parent
    assert dict(rec.linked) == {clone.merge: "901", clone.squash: "902",
                                clone.rebase_last: "903", clone.rebase_first: "903"}
    assert set(rec.unlinked) == {clone.direct, clone.bot}
    assert rec.bot_identity == (clone.bot,)
    assert clone.feature not in {*dict(rec.linked), *rec.unlinked}
    # the merge commit matched three commits; the rest were looked up, the bot's commit included
    assert sorted(c[2].split("/")[4] for c in fake.lookups) == sorted(
        [clone.rebase_first, clone.direct, clone.bot])
    block = cr.reconciliation_fields(rec)
    assert block["commit_count"] == 6 and block["linked_commit_count"] == 4
    assert block["unlinked_commit_count"] == 2 and block["bot_identity_unlinked_count"] == 1
    assert block["reconciliation_complete"] is True and "reconciliation_incomplete_reason" not in block
    # the default-branch read and three lookups
    assert block["commit_lookups"] == 4 and block["commit_lookup_ceiling"] == cr.LOOKUP_CEILING


def test_a_commit_linked_by_lookup_is_marked_apart_from_one_linked_by_merge_commit(monkeypatch, clone) -> None:
    # a merge-commit link rests on a SHA the census row holds; a lookup link on the platform's
    # commit-to-change association, which an auditor re-performs with another query (#1672)
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)]}))
    assert rec is not None and rec.complete
    assert rec.looked_up == (clone.rebase_first,)
    assert set(rec.looked_up) <= set(dict(rec.linked))
    assert "looked_up" not in json.dumps(cr.reconciliation_fields(rec))  # the published block is unchanged


def test_a_direct_push_under_a_bot_address_stays_unlinked(monkeypatch, clone) -> None:
    # anyone can commit as release-bot@example.com: the identity is looked up, never trusted
    fake = FakeGh({clone.rebase_first: [_merged(903)]})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and clone.bot in rec.unlinked and clone.bot in rec.bot_identity
    assert any(clone.bot in c[2] for c in fake.lookups)


def test_a_bot_commit_a_change_carried_links(monkeypatch, clone) -> None:
    census = _census(clone, extra=(_pr(905, "e" * 40),))
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)],
                                                 clone.bot: [_merged(905)]}), census)
    assert rec is not None and rec.complete and dict(rec.linked)[clone.bot] == "905"
    assert rec.unlinked == (clone.direct,) and rec.bot_identity == ()


def test_without_identities_a_bot_commit_is_unlinked_with_no_bot_identity(monkeypatch, clone) -> None:
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({clone.rebase_first: [_merged(903)]}))
    rec = cr.commit_reconciliation(clone.root, _census(clone), None)
    assert rec is not None and set(rec.unlinked) == {clone.direct, clone.bot} and rec.bot_identity == ()


def test_an_open_pull_request_holding_the_commit_does_not_link_it(monkeypatch, clone) -> None:
    opened = {"number": 950, "merged_at": None}
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)],
                                                 clone.direct: [opened]}))
    assert rec is not None and set(rec.unlinked) == {clone.direct, clone.bot}


def test_past_the_lookup_ceiling_unlinked_reads_null_truncated_and_no_lookup_is_made(monkeypatch, clone) -> None:
    monkeypatch.setattr(cr, "LOOKUP_CEILING", 3)  # the default-branch read, then three commits need a lookup
    fake = FakeGh({clone.rebase_first: [_merged(903)]})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and not rec.complete and rec.reason == "truncated"
    assert fake.lookups == []
    block = cr.reconciliation_fields(rec)
    assert block["unlinked_commit_count"] is None and block["linked_commit_count"] is None
    assert block["reconciliation_incomplete_reason"] == "truncated"
    assert block["bot_identity_unlinked_count"] is None
    assert block["commit_count"] == 6  # read locally


def test_a_refused_lookup_fails_closed_with_its_code(monkeypatch, clone) -> None:
    fake = FakeGh({}, refuse={clone.rebase_first: ["gh: Forbidden (HTTP 403)"]})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and rec.reason == "no_access"
    assert cr.reconciliation_fields(rec)["unlinked_commit_count"] is None


def test_a_gateway_error_is_read_again_once(monkeypatch, clone) -> None:
    fake = FakeGh({clone.rebase_first: [_merged(903)]},
                  refuse={clone.rebase_first: ["gh: Bad Gateway (HTTP 502)"]})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and rec.complete and set(rec.unlinked) == {clone.direct, clone.bot}
    assert rec.lookups == 5  # the default branch, the refused read, its retry, the push and the bot


def test_a_second_gateway_error_is_truncated(monkeypatch, clone) -> None:
    fake = FakeGh({}, refuse={clone.rebase_first: ["gh: Bad Gateway (HTTP 502)"] * 2})
    rec = _reconcile(monkeypatch, clone, fake)
    assert rec is not None and rec.reason == "truncated"


def test_an_incomplete_census_nulls_both_counts_and_reads_nothing(monkeypatch, clone) -> None:
    fake = FakeGh({})
    rec = _reconcile(monkeypatch, clone, fake, _census(clone, complete=False))
    assert rec is not None and rec.reason == "census_incomplete" and fake.calls == []
    block = cr.reconciliation_fields(rec)
    assert all(block[name] is None for name in RECONCILE_FIELDS)


def test_an_unavailable_census_has_no_reconciliation(monkeypatch, clone) -> None:
    assert _reconcile(monkeypatch, clone, FakeGh({}), gh_cli.unavailable("not_requested: x")) is None
    block = mc.change_census(gh_cli.unavailable("not_requested: x"), None, None)
    assert "unlinked_commit_count" not in block


def test_a_shallow_clone_fails_closed(monkeypatch, clone, tmp_path) -> None:
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "2", clone.root.as_uri(), str(shallow)],
                   check=True, capture_output=True, env=_env())
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({}))
    rec = cr.commit_reconciliation(shallow, _census(clone), BOTS)
    assert rec is not None and rec.reason == "shallow_clone"
    assert all(cr.reconciliation_fields(rec)[name] is None for name in RECONCILE_FIELDS)


def test_a_clone_with_no_default_branch_fails_closed(monkeypatch, clone, tmp_path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, "init", "-q", "-b", "trunk")
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({}))
    rec = cr.commit_reconciliation(empty, _census(clone), BOTS)
    assert rec is not None and rec.reason == "no_default_branch"


def test_the_platform_names_the_default_branch_not_a_stale_origin_head(monkeypatch, clone, tmp_path) -> None:
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", clone.root.as_uri(), str(copy)], check=True, capture_output=True,
                   env=_env())
    _git(copy, "update-ref", "refs/remotes/origin/trunk", clone.base)  # the new default, behind main
    fake = FakeGh({})
    monkeypatch.setattr(gh_cli, "run_cli", lambda cmd, timeout, cache=True: (
        CliResult(0, json.dumps({"default_branch": "trunk"}), "") if cmd[1:] == ["api", "repos/example-org/widgets"]
        else fake(cmd, timeout, cache)))
    rec = cr.commit_reconciliation(copy, _census(clone), BOTS)
    assert rec is not None and rec.complete and rec.commit_count == 0  # trunk has no commit in the period


def test_a_change_into_another_branch_links_no_commit(monkeypatch, clone) -> None:
    # the direct push is the merge commit of a pull request into develop, and a lookup finds only it
    census = _census(clone, extra=(_pr(904, clone.direct, base="develop"),))
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)],
                                                 clone.direct: [_merged(904, base="develop")]}), census)
    assert rec is not None and rec.complete and clone.direct in rec.unlinked


def test_a_lookup_links_only_a_change_in_the_census(monkeypatch, clone) -> None:
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)],
                                                 clone.direct: [_merged(990)]}))
    assert rec is not None and rec.complete and clone.direct in rec.unlinked


def test_the_remote_tracking_default_branch_is_read_first(monkeypatch, clone, tmp_path) -> None:
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", clone.root.as_uri(), str(copy)], check=True, capture_output=True, env=_env())
    _git(copy, "checkout", "-qb", "topic")
    _git(copy, "branch", "-qD", "main")
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({clone.rebase_first: [_merged(903)]}))
    rec = cr.commit_reconciliation(copy, _census(clone), BOTS)
    assert rec is not None and rec.complete and rec.commit_count == 6


def test_a_sole_remote_not_named_origin_is_read(monkeypatch, clone, tmp_path) -> None:
    copy = tmp_path / "copy"
    subprocess.run(["git", "clone", "-q", "-o", "upstream", clone.root.as_uri(), str(copy)], check=True,
                   capture_output=True, env=_env())
    _git(copy, "checkout", "-qb", "topic")
    _git(copy, "branch", "-qD", "main")  # only refs/remotes/upstream/main holds the history
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({clone.rebase_first: [_merged(903)]}))
    rec = cr.commit_reconciliation(copy, _census(clone), BOTS)
    assert rec is not None and rec.complete and rec.commit_count == 6


def test_a_local_branch_is_read_when_no_remote_tracks_the_default(monkeypatch, clone) -> None:
    _git(clone.root, "remote", "add", "one", "https://example.com/a.git")
    _git(clone.root, "remote", "add", "two", "https://example.com/b.git")  # two remotes, neither origin
    monkeypatch.setattr(gh_cli, "run_cli", FakeGh({clone.rebase_first: [_merged(903)]}))
    rec = cr.commit_reconciliation(clone.root, _census(clone), BOTS)
    assert rec is not None and rec.complete and rec.commit_count == 6


def test_the_change_census_block_carries_the_counts(monkeypatch, clone) -> None:
    rec = _reconcile(monkeypatch, clone, FakeGh({clone.rebase_first: [_merged(903)]}))
    # the approval counts probe each login's bot account: every one here is a person
    monkeypatch.setattr(gh_cli, "run_cli", lambda cmd, timeout, cache=True: CliResult(1, "", "gh: Not Found (HTTP 404)\n"))
    block = mc.change_census(_census(clone), None, rec)
    assert block["merged_count"] == 3 and block["unlinked_commit_count"] == 2
    assert block["bot_identity_unlinked_count"] == 1 and block["reconciliation_complete"] is True


# ---- GitLab -------------------------------------------------------------------------

class FakeGlab:
    """``glab api projects/<id>/repository/commits/<sha>/merge_requests``."""

    def __init__(self, mrs: dict[str, list[dict[str, Any]]]) -> None:
        self.mrs = mrs
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], timeout: int, cache: bool = True) -> CliResult:
        self.calls.append(cmd)
        assert cache is False
        path = cmd[-1]
        if path == "projects/example-org%2Fwidgets":
            return CliResult(0, json.dumps({"default_branch": "main"}), "")
        assert path.startswith("projects/example-org%2Fwidgets/repository/commits/"), path
        sha = path.split("/")[4]
        return CliResult(0, json.dumps(self.mrs.get(sha, [])), "")


def _mr(iid: int, *, merge: str | None, squash: str | None = None, head: str = "f" * 40) -> dict[str, Any]:
    return {"iid": iid, "merged_at": "2026-07-10T10:00:00Z", "author": {"username": "dev-one"},
            "target_branch": "main",
            "merge_commit_sha": merge, "squash_commit_sha": squash, "sha": head}


def test_a_squash_merged_gitlab_merge_request_is_no_finding(monkeypatch, clone) -> None:
    changes = (_mr(41, merge=clone.merge), _mr(42, merge=None, squash=clone.squash),
               _mr(43, merge=None, head=clone.rebase_last))
    census = mc.MergedCensus("gitlab", PERIOD, changes, (True,) * 3, True, None, 6, source=PROJECT)
    fake = FakeGlab({clone.rebase_first: [{"iid": 43, "state": "merged", "target_branch": "main"}],
                     clone.direct: [{"iid": 50, "state": "opened"}]})
    monkeypatch.setattr(gitlab_cli, "run_cli", fake)
    rec = cr.commit_reconciliation(clone.root, census, BOTS)
    assert rec is not None and rec.complete
    linked = dict(rec.linked)
    assert linked[clone.squash] == "!42" and linked[clone.merge] == "!41"
    assert linked[clone.rebase_last] == "!43" and linked[clone.rebase_first] == "!43"
    assert set(rec.unlinked) == {clone.direct, clone.bot} and rec.bot_identity == (clone.bot,)
    assert not any(clone.squash in c[-1] for c in fake.calls)


# ---- the runner ---------------------------------------------------------------------

def test_a_period_run_reconciles_and_counts_only_keeps_no_sha(monkeypatch, clone) -> None:
    pulls = {clone.rebase_first: [_merged(903)]}

    def fake(cmd: list[str], timeout: int, cache: bool = True) -> CliResult:
        if cmd[1] == "api" and ("/commits/" in cmd[2] or cmd[2] == "repos/example-org/widgets"):
            return FakeGh(pulls)(cmd, timeout, cache)
        if cmd[1] == "api":  # a bot probe: every login here is a person
            return CliResult(1, "", "gh: Not Found (HTTP 404)\n")
        fields = cmd[cmd.index("--json") + 1]
        rows = _census(clone).changes
        return CliResult(0, json.dumps([{"mergedAt": r["mergedAt"]} for r in rows]
                                       if fields == "mergedAt" else list(rows)), "")

    monkeypatch.setattr(gh_cli, "run_cli", fake)
    for module in (mc, ms):
        monkeypatch.setattr(module, "open_gitlab", lambda root: None)
        monkeypatch.setattr(module, "git_remote_url", lambda root: "https://github.com/example-org/widgets")
        monkeypatch.setattr(module, "open_github", lambda root: REPO)
    blocks = signals.collect(clone.root, ["change_census"], platform=True, period=PERIOD,
                             fleet_config=BOTS)
    block = blocks["change_census"]
    assert block["unlinked_commit_count"] == 2 and block["bot_identity_unlinked_count"] == 1
    assert block["linked_commit_count"] == 4
    text = json.dumps(counts_only_scans(blocks)) + json.dumps(blocks)
    for sha in (clone.merge, clone.direct, clone.bot, clone.rebase_first):
        assert sha not in text and sha[:12] not in text
    kept = counts_only_scans(blocks)["change_census"]
    assert kept["unlinked_commit_count"] == 2 and kept["reconciliation_complete"] is True


def test_census_reads_ask_for_the_merge_commit() -> None:
    assert "mergeCommit" in mc.CENSUS_FIELDS.split(",")
