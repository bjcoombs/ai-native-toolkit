"""End to end: the SOC 2 change-management evidence of #1660, Success Criteria 1 to 8 (#1672).

Two invented repositories, each a real git clone in ``tmp_path`` with fixed commit dates, read
through ``assess_signals.py --platform --period`` and ``assess_evidence.py``. ``gh`` is stubbed
at the process boundary (``run_cli``), so the census, the commit reconciliation, the branch
settings and the deployment environments go through their real modules. Nothing reaches the
network.

- ``example-org/payments-api`` (broken): an unprotected default branch and one change per
  deviation (self-merged unapproved, approved after merge, a bot's approval only, an approval
  of an older commit), a clean squash merge, a clean merge commit, a clean two-commit rebase
  merge, a direct push and a housekeeping commit made as ``release-bot@example.com``.
- ``example-org/ledger`` (clean): a protected branch and two clean changes.

The people are ``dev-one`` and ``dev-two``, the review app ``helper-app``.

Restated by the comments on #1672: a bot-identity commit is looked up like any other, so the
housekeeping commit no change carried is unlinked, counted again in
``bot_identity_unlinked_count``; Success Criterion 1's "``unlinked_commit_count`` 1" reads as
one unlinked commit without a bot identity. Success Criterion 2 and the profile half of 7
need the soc2 profile, which #1671 builds (now a framework lens, blocked by #1697 to #1699);
those parts are skipped here with that reason, and a guard over every shipped profile stands
in for the gate and ``blocks`` half of 7.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from test_approval_integrity import FixedBots
from test_assess_evidence import FakeGh
from test_change_controls import (_ruleset_rules, _gitlab, _gl_pages, GL_NAMESPACE, NOT_PROTECTED,
                                  PROTECTION as CC_PROTECTION, REFUSED, REPO as CC_REPO,
                                  RULES as CC_RULES)
from test_change_controls import _github as _cc_github
from test_change_controls import _protection
from test_commit_reconcile import _commit, _git, _own_repositories  # noqa: F401 - an autouse fixture

import assess_evidence
import assess_signals
import lib.hosting.change_controls as cc
import lib.hosting.commit_reconcile as cr
import lib.hosting.deploy_controls as dc
import lib.hosting.evidence_export as ev
import lib.hosting.merged_census as mc
import lib.hosting.merged_sample as ms
import lib.hosting.gh_cli as gh_cli
import lib.scoring.level_tally as lt
from lib.agent_identity import AuthorMatcher
from lib.hosting.gh_cli import GithubRepo
from lib.hosting.review_reality import summarize
from lib.profiles import non_default_ids, profile_names, resolve
from lib.scoring.level_signals import signal_path_validator

PERIOD = "2026-01-01..2026-06-30"
ACCOUNTS = ("dev-one", "dev-two", "helper-app", "release-bot")
TITLE, BODY, ISSUE = "Rotate settlement keys", "Refs #77", 8841
BOTS = '[identities]\nbots = ["release-bot@example.com"]\n'
DEV_TWO = {"login": "dev-two"}
HELPER = {"login": "helper-app", "is_bot": True}


def _hex(kind: str) -> str:
    return hashlib.sha1(kind.encode()).hexdigest()


def _pr(n: int, merge_sha: str, merged_at: str, *, approver: dict[str, Any] | None = DEV_TWO,
        approved_at: str | None = None, reviewed: str | None = None, merger: str = "dev-two") -> dict[str, Any]:
    head = _hex(f"head-{n}")
    reviews = [] if approver is None else [
        {"author": approver, "state": "APPROVED", "submittedAt": approved_at or merged_at.replace("T12", "T09"),
         "commit": {"oid": reviewed or head}, "body": "Looks fine to dev-one"}]
    return {"number": n, "title": f"{TITLE} {n}", "body": BODY, "mergedAt": merged_at,
            "createdAt": merged_at.replace("T12", "T08"), "author": {"login": "dev-one"},
            "mergedBy": {"login": merger}, "reviews": reviews, "comments": [],
            "reviewDecision": "APPROVED", "headRefOid": head, "baseRefName": "main",
            "mergeCommit": {"oid": merge_sha}, "closingIssuesReferences": [{"number": ISSUE + n}]}


def _pulls(n: int) -> list[dict[str, Any]]:
    return [{"number": n, "merged_at": "2026-05-01T12:00:00Z", "user": {"login": "dev-one"},
             "base": {"ref": "main"}}]


class Repo:
    """A clone, the census it holds (newest first) and the ``gh api`` pages it answers."""

    def __init__(self, root: Path, slug: str) -> None:
        root.mkdir()
        self.root, self.slug = root, slug
        _git(root, "init", "-q", "-b", "main")
        _commit(root, "base", "2025-12-15T12:00:00Z")
        self.prs: list[dict[str, Any]] = []
        self.lookups: dict[str, list[dict[str, Any]]] = {}
        self.repo = GithubRepo(*slug.split("/"))

    def merge(self, n: int, when: str, **kw: Any) -> str:
        """A merge commit (``--no-ff``) of a one-commit branch."""
        _git(self.root, "checkout", "-qb", f"topic-{n}")
        _commit(self.root, f"topic-{n}", when.replace("T12", "T09"), "dev-two@example.com")
        _git(self.root, "checkout", "-q", "main")
        _git(self.root, "merge", "-q", "--no-ff", "-m", f"merge {n}", f"topic-{n}", when=when)
        sha = _git(self.root, "rev-parse", "HEAD")
        self.prs.insert(0, _pr(n, sha, when, **kw))
        return sha

    def squash(self, n: int, when: str, **kw: Any) -> str:
        sha = _commit(self.root, f"squash-{n}", when)
        self.prs.insert(0, _pr(n, sha, when, **kw))
        return sha

    def rebase(self, n: int, when: str) -> tuple[str, str]:
        """Two commits; the change's merge commit is the last, so the first links by lookup."""
        first = _commit(self.root, f"rebase-{n}-a", when)
        last = _commit(self.root, f"rebase-{n}-b", when)
        self.prs.insert(0, _pr(n, last, when))
        self.lookups[first] = _pulls(n)
        return first, last

    def push(self, name: str, when: str, email: str = "dev-one@example.com") -> str:
        sha = _commit(self.root, name, when, email)
        self.lookups[sha] = []
        return sha

    def pages(self, protection: Any) -> dict[str, Any]:
        api = f"repos/{self.slug}"
        pages: dict[str, Any] = {
            api: {"default_branch": "main"},
            f"{api}/rules/branches/main?per_page=100&page=1": [],
            f"{api}/branches/main/protection": protection,
            f"{api}/environments?per_page=100&page=1": {"environments": [
                {"name": "production", "protection_rules": [
                    {"type": "required_reviewers", "prevent_self_review": True}]}]},
        }
        pages.update({f"{api}/commits/{sha}/pulls": found for sha, found in self.lookups.items()})
        return pages


class Broken:
    def __init__(self, root: Path) -> None:
        r = self.repo = Repo(root, "example-org/payments-api")
        self.clean_merge = r.merge(101, "2026-01-10T12:00:00Z")
        self.self_merged = r.squash(102, "2026-02-10T12:00:00Z", approver=None, merger="dev-one")
        self.after_merge = r.squash(103, "2026-03-10T12:00:00Z", approved_at="2026-03-11T09:00:00Z")
        self.bot_only = r.squash(104, "2026-03-20T12:00:00Z", approver=HELPER)
        self.stale = r.squash(105, "2026-04-10T12:00:00Z", reviewed=_hex("older-105"))
        self.squashed = r.squash(106, "2026-04-20T12:00:00Z")
        self.rebase_first, self.rebase_last = r.rebase(107, "2026-05-01T12:00:00Z")
        self.direct = r.push("direct", "2026-05-15T12:00:00Z")
        self.housekeeping = r.push("housekeeping", "2026-06-01T12:00:00Z", "release-bot@example.com")
        _commit(r.root, "later", "2026-07-05T12:00:00Z")  # after the period
        self.protection = "gh: Branch not protected (HTTP 404)\n"


class Clean:
    def __init__(self, root: Path) -> None:
        r = self.repo = Repo(root, "example-org/ledger")
        r.merge(201, "2026-02-01T12:00:00Z")
        r.squash(202, "2026-03-01T12:00:00Z")
        self.protection = _protection()


def _platform(monkeypatch: pytest.MonkeyPatch, fixture: Broken | Clean, fail_last: str | None = None) -> FakeGh:
    repo = fixture.repo
    fake = FakeGh(repo.prs, repo.pages(fixture.protection), fail_last=fail_last)
    monkeypatch.setattr(gh_cli, "run_cli", fake)
    url = f"https://github.com/{repo.slug}"
    for module in (mc, ms, cc, dc, ev):
        monkeypatch.setattr(module, "open_gitlab", lambda root: None)
    for module in (mc, ms, ev):
        monkeypatch.setattr(module, "git_remote_url", lambda root: url)
    for module in (mc, ms, cc, dc):
        monkeypatch.setattr(module, "open_github", lambda root: repo.repo)
    return fake


@pytest.fixture
def broken(tmp_path: Path) -> Broken:
    return Broken(tmp_path / "payments-api")


@pytest.fixture
def clean(tmp_path: Path) -> Clean:
    return Clean(tmp_path / "ledger")


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "fleet.toml"
    path.write_text(BOTS, encoding="utf-8")
    return path


def _signals(tmp_path: Path, fixture: Broken | Clean, *extra: str, period: str | None = PERIOD) -> dict[str, Any]:
    out = tmp_path / f"signals-{len(list(tmp_path.glob('signals-*')))}.json"
    argv = [str(fixture.repo.root), "--out", str(out), "--platform", "--jobs", "1",
            "--scans", "change_census,change_controls,deploy_controls", "--fleet-config", str(_config(tmp_path)),
            *(["--period", period] if period else []), *extra]
    assert assess_signals.main(argv) == 0
    scans: dict[str, Any] = json.loads(out.read_text(encoding="utf-8"))["scans"]
    return scans


def _export(tmp_path: Path, fixture: Broken | Clean, period: str = PERIOD, name: str = "evidence") -> tuple[int, Path]:
    out = tmp_path / name
    code = assess_evidence.main([str(fixture.repo.root), "--period", period, "--out", str(out),
                                 "--fleet-config", str(_config(tmp_path))])
    return code, out


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _manifest(out: Path) -> dict[str, Any]:
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


# ---- Success Criterion 1: each deviation counts once -----------------------------------

def test_sc1_the_broken_fixture_counts_each_deviation_once(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    scans = _signals(tmp_path, broken)
    census = scans["change_census"]
    assert census["population_complete"] is True and census["merged_count"] == 7
    for count in ("self_merged_unapproved_count", "approved_after_merge_count",
                  "bot_only_approval_count", "stale_approval_count"):
        assert census[count] == 1, count
    assert census["reconciliation_complete"] is True
    assert census["unlinked_commit_count"] == 2  # the direct push and the housekeeping commit
    assert census["bot_identity_unlinked_count"] == 1
    assert census["unlinked_commit_count"] - census["bot_identity_unlinked_count"] == 1
    [branch] = scans["change_controls"]["branches"]
    assert branch["pr_required"] is False and branch["force_push_blocked"] is False


def test_sc1_the_squash_merged_change_is_no_finding(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    code, out = _export(tmp_path, broken)
    assert code == 0
    [row] = [r for r in _jsonl(out / "changes.jsonl") if r["merge_sha"] == broken.squashed]
    deviations = ("self_approved", "bot_only_approval", "stale_approval", "approved_after_merge",
                  "merged_by_author", "self_merged_unapproved", "bot_authored")
    assert not any(row[f] for f in deviations) and row["independent_approval"] is True
    assert broken.squashed not in {r["sha"] for r in _jsonl(out / "unlinked_commits.jsonl")}


# ---- #1672: the reconciliation in the export -------------------------------------------

def test_unlinked_commits_lists_the_direct_push_and_the_bot_identity_commit(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    code, out = _export(tmp_path, broken)
    assert code == 0
    rows = _jsonl(out / "unlinked_commits.jsonl")
    assert rows == sorted([{"bot_identity": False, "sha": broken.direct},
                           {"bot_identity": True, "sha": broken.housekeeping}], key=lambda r: r["sha"])
    text = (out / "unlinked_commits.jsonl").read_text(encoding="utf-8")
    assert all(line == json.dumps(json.loads(line), sort_keys=True, separators=(",", ":"))
               for line in text.splitlines())


def test_the_manifest_carries_the_reconciliation_counts_and_completeness(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    _, out = _export(tmp_path, broken)
    m = _manifest(out)
    rec = m["reconciliation"]
    assert rec["reconciliation_complete"] is True and rec["incomplete_reason"] is None
    assert rec["commit_count"] == 10  # seven merged changes (the rebase twice), the push, the bot's
    # a lookup link is marked apart from a merge-commit link
    assert rec["linked_by_merge_commit_count"] == 7 and rec["linked_by_lookup_count"] == 1
    assert rec["unlinked_commit_count"] == 2 and rec["bot_identity_unlinked_count"] == 1
    assert rec["commit_lookups"] == 4 and rec["commit_lookup_ceiling"] == 500  # default branch + 3
    assert "not proof" in rec["limit"] and "pushed directly" in rec["limit"]
    assert ("commit_reconciliation", "push_time_not_recorded") in {
        (lim["source"], lim["reason"]) for lim in m["known_limitations"]}
    assert m["files"]["unlinked_commits.jsonl"]["rows"] == 2
    digest = hashlib.sha256((out / "unlinked_commits.jsonl").read_bytes()).hexdigest()
    assert m["files"]["unlinked_commits.jsonl"]["sha256"] == digest
    assert any("/commits/<sha>/pulls" in q for q in m["queries"])
    assert any(q.startswith("git log --first-parent") for q in m["queries"])


def test_the_clean_fixture_lists_no_unlinked_commit(monkeypatch, tmp_path, clean) -> None:
    _platform(monkeypatch, clean)
    code, out = _export(tmp_path, clean)
    assert code == 0
    assert (out / "unlinked_commits.jsonl").read_text(encoding="utf-8") == ""
    rec = _manifest(out)["reconciliation"]
    assert rec["unlinked_commit_count"] == 0 and rec["linked_by_merge_commit_count"] == 2
    assert "not proof" in rec["limit"]  # 0 still proves no absence of a direct push


def test_a_truncated_lookup_is_a_known_limitation_and_no_list(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    _, out = _export(tmp_path, broken)
    assert (out / "unlinked_commits.jsonl").exists()
    monkeypatch.setattr(cr, "LOOKUP_CEILING", 2)
    code, out = _export(tmp_path, broken)  # the same directory: the earlier list must not survive
    assert code == 1
    m = _manifest(out)
    assert m["reconciliation"]["reconciliation_complete"] is False
    assert m["reconciliation"]["incomplete_reason"] == "truncated"
    assert m["reconciliation"]["unlinked_commit_count"] is None
    assert ("commit_reconciliation", "truncated") in {(lim["source"], lim["reason"]) for lim in m["known_limitations"]}
    assert not (out / "unlinked_commits.jsonl").exists() and "unlinked_commits.jsonl" not in m["files"]
    assert (out / "changes.jsonl").exists()  # the population is complete without the reconciliation


# ---- Success Criterion 2: the soc2 profile ---------------------------------------------

@pytest.mark.skip(reason="needs the soc2 profile: #1671, a framework lens blocked by #1697, #1698 and #1699")
def test_sc2_the_soc2_profile_reads_unmet_on_broken_and_complete_on_clean() -> None:
    raise AssertionError("not reached")


# ---- Success Criterion 3: a census stopped by a 502 ------------------------------------

def test_sc3_a_census_stopped_on_its_last_page_reads_incomplete_and_nulls_every_count(
        monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken, fail_last="502")
    census = _signals(tmp_path, broken)["change_census"]
    assert census["population_complete"] is False and census["incomplete_reason"] == "truncated"
    for name in ("merged_count", "unlinked_change_count", "self_merged_unapproved_count",
                 "bot_only_approval_count", "stale_approval_count", "approved_after_merge_count",
                 "unlinked_commit_count", "bot_identity_unlinked_count", "linked_commit_count"):
        assert census[name] is None, name
    assert census["reconciliation_incomplete_reason"] == "census_incomplete"
    code, out = _export(tmp_path, broken)
    assert code == 1
    m = _manifest(out)
    assert m["completeness"]["population_complete"] is False
    assert m["reconciliation"]["incomplete_reason"] == "census_incomplete"
    assert not (out / "changes.jsonl").exists() and not (out / "unlinked_commits.jsonl").exists()


# ---- Success Criterion 4: refused and unreadable settings are null, never unmet -------

def test_sc4_a_refused_protection_read_is_null_with_a_reason(monkeypatch, tmp_path) -> None:
    _cc_github(monkeypatch, {CC_REPO: {"default_branch": "main"}, CC_RULES: REFUSED, CC_PROTECTION: REFUSED})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["pr_required"] is None and entry["pr_required_reason"] == "no_access"
    assert entry["enforce_admins"] is None and entry["enforce_admins_reason"] == "no_access"


def test_sc4_a_ruleset_without_bypass_actors_reads_bypass_null(monkeypatch, tmp_path) -> None:
    _cc_github(monkeypatch, {CC_REPO: {"default_branch": "main"}, CC_RULES: _ruleset_rules(),
                             CC_PROTECTION: NOT_PROTECTED, f"{CC_REPO}/rulesets/42": {"id": 42}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["bypass_defined"] is None and entry["bypass_defined_reason"] == "not_reported"


def test_sc4_gitlab_free_reads_approvals_not_enforceable(monkeypatch, tmp_path) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_NAMESPACE: {"plan": "free"}}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] is None
    assert entry["required_approvals_reason"] == "tier_not_enforceable"


# ---- Success Criterion 5: overlapping periods ------------------------------------------

def test_sc5_two_overlapping_periods_give_byte_identical_rows(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    _, first = _export(tmp_path, broken, "2026-01-01..2026-05-31", "first")
    _, second = _export(tmp_path, broken, "2026-03-01..2026-06-30", "second")
    shared: dict[str, set[str]] = {}
    for name, key in (("changes.jsonl", "merge_sha"), ("unlinked_commits.jsonl", "sha")):
        a = {json.loads(line)[key]: line for line in (first / name).read_text(encoding="utf-8").splitlines()}
        b = {json.loads(line)[key]: line for line in (second / name).read_text(encoding="utf-8").splitlines()}
        shared[name] = set(a) & set(b)
        assert set(a) != set(b) and all(a[k] == b[k] for k in shared[name]), name
    assert shared["changes.jsonl"] == {broken.after_merge, broken.bot_only, broken.stale, broken.squashed,
                                       broken.rebase_last}
    assert shared["unlinked_commits.jsonl"] == {broken.direct}


# ---- Success Criterion 6: the default run is unchanged ---------------------------------

def test_sc6_the_new_blocks_leave_the_default_level_byte_identical(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    scans = _signals(tmp_path, broken)
    model = lt.default_model()
    with_blocks = lt.level_result(model, {k: scans[k] for k in ("change_census", "change_controls",
                                                                 "deploy_controls")})
    assert json.dumps(with_blocks, sort_keys=True) == json.dumps(lt.level_result(model, {}), sort_keys=True)


def test_sc6_without_a_period_no_census_call_is_made(monkeypatch, tmp_path, broken) -> None:
    fake = _platform(monkeypatch, broken)
    scans = _signals(tmp_path, broken, period=None)
    assert "change_census" not in scans
    assert not any(c[1:3] == ["pr", "list"] for c in fake.calls)
    assert not any("/commits/" in c[2] for c in fake.calls if c[1] == "api")


def test_sc6_approved_share_still_counts_a_bots_approval(broken) -> None:
    # six of seven changes carry an APPROVED review by someone other than the author, the
    # review app's among them; without it the share would read 5 of 7 (#1660 question 4)
    block = summarize(broken.repo.prs, True, FixedBots({"helper-app": True}), matcher=AuthorMatcher())
    assert block["approved_share"] == round(6 / 7, 3)
    assert block["bot_only_approval_count"] == 1


# ---- Success Criterion 7: no percentage; profile rows never gate -----------------------

def test_sc7_the_export_holds_no_percentage(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    _, out = _export(tmp_path, broken)
    for name in ("manifest.json", "unlinked_commits.jsonl", "changes.jsonl"):
        assert "%" not in (out / name).read_text(encoding="utf-8"), name


@pytest.mark.parametrize("name", profile_names())
def test_sc7_no_profile_row_gates_a_step_and_no_profile_hazard_blocks(name: str) -> None:
    model = resolve(name, None, signal_path_validator()).model
    extra = {cid.rpartition(".")[0] for cid in non_default_ids(model)}
    gated = {gate["row"] for step in model["steps"] for gate in step.get("gates", [])}
    assert not extra & gated
    for row in model["rows"]:
        if row["id"] in extra:
            assert not any("blocks" in level for level in row["levels"]), row["id"]


@pytest.mark.skip(reason="the soc2 report lines need the soc2 profile: #1671")
def test_sc7_the_soc2_report_lines_hold_no_percentage() -> None:
    raise AssertionError("not reached")


# ---- Success Criterion 8: counts-only holds no login, title or issue number ------------

def test_sc8_counts_only_of_a_period_run_holds_no_login_title_or_issue(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    scans = _signals(tmp_path, broken, "--counts-only")
    text = json.dumps(scans)
    assert scans["change_census"]["unlinked_commit_count"] == 2
    for needle in (*ACCOUNTS, TITLE, BODY, "Looks fine", *(str(ISSUE + n) for n in range(101, 108))):
        assert needle not in text, needle
    for sha in (broken.direct, broken.housekeeping, broken.squashed):
        assert sha[:12] not in text


def test_the_export_holds_no_login_or_name(monkeypatch, tmp_path, broken) -> None:
    _platform(monkeypatch, broken)
    _, out = _export(tmp_path, broken)
    for name in ev.EXPORT_FILES:
        text = (out / name).read_text(encoding="utf-8")
        for needle in (*ACCOUNTS, "example.com", TITLE, BODY, str(ISSUE + 101)):
            assert needle not in text, (needle, name)
    # the stated exception (references/identities.md): the repository, once, as the subject
    text = "".join((out / name).read_text(encoding="utf-8") for name in ev.EXPORT_FILES)
    assert text.count("example-org") == 1
    assert _manifest(out)["source_system"]["repository"] == "example-org/payments-api"

