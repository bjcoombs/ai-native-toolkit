"""The evidence export (scripts/assess_evidence.py, lib/hosting/evidence_export.py, #1669).

``gh`` and ``glab`` are stubbed at the process boundary (``run_cli`` in ``lib.hosting.gh_cli``
and ``lib.hosting.gitlab_cli``), so the census, the branch settings and the deployment
environments go through their real modules. Every fixture is invented: the people are
``dev-one`` and ``dev-two``, the review app ``helper-app``, the repository
``example-org/widgets``. Nothing reaches the network.

The export stores commit SHAs and boolean flags, never a login or a name (maintainer's
decision on #1660, 2026-11-28; ``references/identities.md``): the guards below fail on any
login-shaped field and on any fixture account found anywhere in the export.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from test_commit_reconcile import _commit, _git, _own_repositories  # noqa: F401 - an autouse fixture

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import assess_evidence
import lib.hosting.change_controls as cc
import lib.hosting.deploy_controls as dc
import lib.hosting.evidence_export as ev
import lib.hosting.gh_cli as gh_cli
import lib.hosting.gitlab_cli as gitlab_cli
import lib.hosting.merged_census as mc
from lib.counts_only.content_free import counts_only_scans
from lib.hosting.approval_integrity import COUNT_FIELDS
from lib.hosting.gh_cli import GithubRepo
from lib.hosting.gitlab_cli import GitlabProject
from lib.hosting.platform_cli import CliResult
from lib.run import signals

REPO = GithubRepo("example-org", "widgets")
PROJECT = GitlabProject("gitlab.example.com", "example-org/widgets")
PERIOD = mc.Period(date(2026, 7, 1), date(2026, 9, 30))
_END = datetime(2026, 9, 30, 20, tzinfo=timezone.utc)
ACCOUNTS = ("dev-one", "dev-two", "helper-app")
DEV_TWO = {"login": "dev-two"}
HELPER = {"login": "helper-app", "is_bot": True}
WHEN = datetime(2026, 10, 1, 9, 30, tzinfo=timezone.utc)
GENERATION = {"toolkit_version": "9.9.9", "toolkit_commit": "c" * 40,
              "model": "default", "model_version": "default-2026.11.24"}
SHA = re.compile(r"^[0-9a-f]{40}$")
IDENTITY_KEY = re.compile(r"(login|user(name)?|e?mail|author|reviewer|approver|merged_by|merger"
                          r"|actor|owner|committer|creator|assignee)s?$", re.I)


def _stamp(i: int) -> str:
    return (_END - timedelta(hours=8 * i)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha(kind: str, i: int) -> str:
    return hashlib.sha1(f"{kind}-{i}".encode()).hexdigest()


def _pr(i: int, *, approver: dict[str, Any] | None = None, merger: str = "dev-two",
        approved_at: str | None = None, reviewed: str | None = None,
        linked: bool = True, author: Any = "dev-one") -> dict[str, Any]:
    head = _sha("head", i)
    reviews = [] if approver is None else [
        {"author": approver, "state": "APPROVED", "submittedAt": approved_at or _stamp(i + 1),
         "commit": {"oid": reviewed or head}, "body": "Looks fine to dev-one"}]
    return {"number": 900 + i, "title": f"Change title {i}", "body": "Refs #77",
            "mergedAt": _stamp(i), "createdAt": _stamp(i + 2),
            "author": author if isinstance(author, dict) else {"login": author}, "mergedBy": {"login": merger},
            "reviews": reviews, "comments": [], "reviewDecision": "APPROVED",
            "headRefOid": head, "mergeCommit": {"oid": _sha("merge", i)},
            "closingIssuesReferences": [{"number": 5000 + i}] if linked else []}


def _broken() -> list[dict[str, Any]]:
    """One change per deviation, then a clean one, newest first."""
    return [
        _pr(0, approver=DEV_TWO),                                 # clean
        _pr(1, approver=None, merger="dev-one"),                  # self-merged, unapproved
        _pr(2, approver=DEV_TWO, approved_at=_stamp(1)),          # approved after the merge
        _pr(3, approver=HELPER),                                  # a bot's approval only
        _pr(4, approver=DEV_TWO, reviewed=_sha("older", 4)),      # approved an older commit
        _pr(5, approver=DEV_TWO, linked=False),                   # closes no issue
        _pr(6, approver=DEV_TWO, author=HELPER),                 # a bot authored it
    ]


def _bounds(span: str) -> tuple[str, str]:
    lo, _, hi = span.removeprefix("merged:").partition("..")
    return lo, hi + "T23:59:59Z" if len(hi) == 10 else hi


SLUG = "repos/example-org/widgets"
FORBIDDEN = "gh: Resource not accessible by integration (HTTP 403)\n"


def _pages(protection: Any = None) -> dict[str, Any]:
    return {
        SLUG: {"default_branch": "main"},
        f"{SLUG}/rules/branches/main?per_page=100&page=1": [],
        f"{SLUG}/branches/main/protection": protection if protection is not None else FORBIDDEN,
        f"{SLUG}/environments?per_page=100&page=1": {"environments": [
            {"name": "production", "protection_rules": [
                {"type": "required_reviewers", "prevent_self_review": True}]}]},
    }


class FakeGh:
    """``gh pr list`` over ``prs`` (``fail_last``: the heavy page holding the oldest change
    gets that HTTP status) and ``gh api`` over ``pages``; a bot probe is a 404 (a person)."""

    def __init__(self, prs: list[dict[str, Any]], pages: dict[str, Any] | None = None,
                 fail_last: str | None = None) -> None:
        self.prs = prs
        self.pages = _pages() if pages is None else pages
        self.fail_last = fail_last
        self.calls: list[list[str]] = []

    def __call__(self, cmd: list[str], timeout: int, cache: bool = True) -> CliResult:
        self.calls.append(cmd)
        if cmd[1:3] == ["auth", "status"]:
            return CliResult(0, "", "")
        if cmd[1] == "api":
            got = self.pages.get(cmd[2])
            if got is None:
                return CliResult(1, "", "gh: Not Found (HTTP 404)\n")
            if isinstance(got, str):
                return CliResult(1, "", got)
            return CliResult(0, json.dumps(got), "")
        fields = cmd[cmd.index("--json") + 1]
        limit = int(cmd[cmd.index("--limit") + 1])
        lo, hi = _bounds(cmd[cmd.index("--search") + 1].split()[0])
        hits = [pr for pr in self.prs if lo <= pr["mergedAt"] <= hi]
        heavy = fields != "mergedAt"
        if heavy and self.fail_last and any(pr is self.prs[-1] for pr in hits):
            return CliResult(1, "", f"HTTP {self.fail_last}: Bad Gateway (https://api.github.com/graphql)\n")
        rows = [pr if heavy else {"mergedAt": pr["mergedAt"]} for pr in hits[:limit]]
        return CliResult(0, json.dumps(rows), "")


def _github(monkeypatch: pytest.MonkeyPatch, fake: FakeGh) -> None:
    monkeypatch.setattr(gh_cli, "run_cli", fake)
    for module in (mc, cc, dc, ev):
        monkeypatch.setattr(module, "open_gitlab", lambda root: None)
    for module in (mc, ev):
        monkeypatch.setattr(module, "git_remote_url", lambda root: "https://github.com/example-org/widgets")
    for module in (mc, cc, dc):
        monkeypatch.setattr(module, "open_github", lambda root: REPO)


def _git_target(tmp_path: Path) -> Path:
    """A clone whose one ``main`` commit predates every period here: nothing to reconcile."""
    target = tmp_path / "target"
    target.mkdir()
    _git(target, "init", "-q", "-b", "main")
    _commit(target, "base", "2026-01-02T12:00:00Z")
    return target


def _export(tmp_path: Path, period: mc.Period = PERIOD, name: str = "out") -> Path:
    target = tmp_path / "target"
    target.mkdir(exist_ok=True)
    out = tmp_path / name
    ev.export_evidence(target, period, out, generation=GENERATION, now=WHEN)
    return out


def _rows(out: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (out / "changes.jsonl").read_text(encoding="utf-8").splitlines()]


def _manifest(out: Path) -> dict[str, Any]:
    return json.loads((out / "manifest.json").read_text(encoding="utf-8"))


def _by_head(out: Path) -> dict[str, dict[str, Any]]:
    return {row["head_sha"]: row for row in _rows(out)}


# ---- changes.jsonl ------------------------------------------------------------------

def test_each_row_holds_the_change_shas_and_one_flag_per_deviation(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    rows = _by_head(_export(tmp_path))
    assert len(rows) == 7
    clean = rows[_sha("head", 0)]
    assert clean == {"head_sha": _sha("head", 0), "merge_sha": _sha("merge", 0),
                     "independent_approval": True, "self_approved": False,
                     "bot_only_approval": False, "stale_approval": False,
                     "approved_after_merge": False, "merged_by_author": False,
                     "self_merged_unapproved": False, "bot_authored": False, "linked_issue": True}
    assert rows[_sha("head", 1)]["self_merged_unapproved"] is True
    assert rows[_sha("head", 1)]["merged_by_author"] is True
    assert rows[_sha("head", 1)]["independent_approval"] is False
    assert rows[_sha("head", 2)]["approved_after_merge"] is True
    assert rows[_sha("head", 3)]["bot_only_approval"] is True
    assert rows[_sha("head", 3)]["independent_approval"] is False
    assert rows[_sha("head", 4)]["stale_approval"] is True
    assert rows[_sha("head", 5)]["linked_issue"] is False
    assert rows[_sha("head", 6)]["bot_authored"] is True


def test_the_flags_add_up_to_the_census_counts(monkeypatch, tmp_path) -> None:
    fake = FakeGh(_broken())
    _github(monkeypatch, fake)
    rows = _rows(_export(tmp_path))
    block = mc.change_census(mc.merged_census(tmp_path, PERIOD), None)
    pairs = {"independent_approval_count": "independent_approval",
             "bot_only_approval_count": "bot_only_approval",
             "stale_approval_count": "stale_approval",
             "approved_after_merge_count": "approved_after_merge",
             "self_merged_unapproved_count": "self_merged_unapproved",
             "bot_authored_count": "bot_authored"}
    for count, flag in pairs.items():
        assert block[count] == sum(row[flag] is True for row in rows), count  # type: ignore[literal-required]
    assert block["unlinked_change_count"] == sum(row["linked_issue"] is False for row in rows)
    assert set(pairs) | {"no_independent_approval_count"} == set(COUNT_FIELDS)


def test_rows_are_sorted_and_serialised_canonically(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    lines = (_export(tmp_path) / "changes.jsonl").read_text(encoding="utf-8").splitlines()
    assert lines == sorted(lines, key=lambda line: (json.loads(line)["merge_sha"], json.loads(line)["head_sha"]))
    assert all(line == json.dumps(json.loads(line), sort_keys=True, separators=(",", ":"))
               for line in lines)


def test_two_overlapping_periods_give_byte_identical_rows_for_shared_changes(monkeypatch, tmp_path) -> None:
    prs = [_pr(i, approver=DEV_TWO if i % 3 else None, merger="dev-one" if i % 4 == 0 else "dev-two")
           for i in range(60)]
    _github(monkeypatch, FakeGh(prs))
    first = _export(tmp_path, mc.Period(date(2026, 9, 1), date(2026, 9, 30)), "first")
    second = _export(tmp_path, mc.Period(date(2026, 9, 15), date(2026, 10, 15)), "second")
    lines_a = set((first / "changes.jsonl").read_text(encoding="utf-8").splitlines())
    lines_b = set((second / "changes.jsonl").read_text(encoding="utf-8").splitlines())
    heads_a = {json.loads(line)["head_sha"]: line for line in lines_a}
    heads_b = {json.loads(line)["head_sha"]: line for line in lines_b}
    shared = set(heads_a) & set(heads_b)
    assert len(shared) > 10 and set(heads_a) != set(heads_b)
    assert all(heads_a[h] == heads_b[h] for h in shared)


# ---- no login or name anywhere --------------------------------------------------------

def _walk(value: Any, path: str = "") -> list[tuple[str, str, Any]]:
    """Every (path, key, value) pair in a JSON value."""
    found: list[tuple[str, str, Any]] = []
    if isinstance(value, dict):
        for key, inner in value.items():
            found.append((path, key, inner))
            found += _walk(inner, f"{path}.{key}")
    elif isinstance(value, list):
        for inner in value:
            found += _walk(inner, f"{path}[]")
    return found


def _export_documents(out: Path) -> list[Any]:
    docs: list[Any] = [_manifest(out), json.loads((out / "controls.json").read_text(encoding="utf-8"))]
    for name in ("changes.jsonl", "unlinked_commits.jsonl"):
        if (out / name).exists():
            docs += [json.loads(line) for line in (out / name).read_text(encoding="utf-8").splitlines()]
    return docs


def _assert_no_identity(out: Path, subject: str = "example-org/widgets") -> None:
    owner = subject.partition("/")[0]
    docs = _export_documents(out)
    for doc in docs:
        for path, key, value in _walk(doc):
            assert not (IDENTITY_KEY.search(key) and isinstance(value, str)), \
                f"login-shaped field {path}.{key} = {value!r}"
    # the one stated exception (references/identities.md): the manifest names the repository,
    # owner/name, as the subject of the evidence in source_system.repository, and nowhere else
    manifest = json.loads(json.dumps(docs[0]))
    if isinstance(manifest.get("source_system"), dict):
        manifest["source_system"].pop("repository", None)
    for doc in [manifest, *docs[1:]]:
        assert owner not in json.dumps(doc), f"the repository owner outside source_system.repository: {doc!r}"
    for name in ev.EXPORT_FILES:
        if (out / name).exists():
            text = (out / name).read_text(encoding="utf-8")
            for account in ACCOUNTS:
                assert account not in text, f"{account} in {name}"
            for needle in ("Change title", "Refs #77", "5000", "Looks fine"):
                assert needle not in text, f"{needle!r} in {name}"


def test_no_login_shaped_field_or_account_appears_in_the_export(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    out = _export(tmp_path)
    _assert_no_identity(out)
    for row in _rows(out):
        assert set(row) == set(ev.ROW_FIELDS)
        for key, value in row.items():
            assert value is None or isinstance(value, bool) or SHA.match(value), (key, value)


def test_the_identity_guard_fails_on_a_login_field(tmp_path) -> None:
    """The guard bites: a row with a merger login fails it."""
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.json").write_text("{}", encoding="utf-8")
    (out / "controls.json").write_text("{}", encoding="utf-8")
    (out / "changes.jsonl").write_text(json.dumps({"head_sha": "a" * 40, "merged_by": "dev-two"}) + "\n",
                                       encoding="utf-8")
    with pytest.raises(AssertionError):
        _assert_no_identity(out)


def test_the_repository_is_named_once_as_the_subject_of_the_evidence(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    out = _export(tmp_path)
    assert _manifest(out)["source_system"]["repository"] == "example-org/widgets"
    text = "".join((out / name).read_text(encoding="utf-8") for name in ev.EXPORT_FILES if (out / name).exists())
    assert text.count("example-org") == 1


def test_the_identity_guard_fails_on_the_owner_outside_the_subject_field(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "manifest.json").write_text(json.dumps({"source_system": {"repository": "example-org/widgets"},
                                                   "queries": ["gh api repos/example-org/widgets"]}),
                                       encoding="utf-8")
    (out / "controls.json").write_text("{}", encoding="utf-8")
    with pytest.raises(AssertionError, match="repository owner"):
        _assert_no_identity(out)


def test_identities_reference_governs_the_export() -> None:
    doc = (Path(__file__).resolve().parents[1] / "references" / "identities.md").read_text(encoding="utf-8")
    assert "assess_evidence.py" in doc and "changes.jsonl" in doc


# ---- controls.json and manifest.json -------------------------------------------------

def test_controls_holds_the_change_and_deploy_controls_blocks(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    controls = json.loads((_export(tmp_path) / "controls.json").read_text(encoding="utf-8"))
    assert set(controls) == {"change_controls", "deploy_controls"}
    assert controls["change_controls"]["branches"][0]["name"] == "main"
    assert controls["deploy_controls"]["production_environments"] == 1
    assert controls["deploy_controls"]["unreviewed_count"] == 0


def test_the_manifest_names_source_method_parameters_completeness_and_refused_reads(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))  # the branch protection read is refused (HTTP 403)
    out = _export(tmp_path)
    m = _manifest(out)
    assert m["describes"] == "population for the auditor to sample"
    assert m["source_system"] == {"provider": "github", "host": "github.com",
                                  "repository": "example-org/widgets",
                                  "api": m["source_system"]["api"]}
    assert "gh" in m["source_system"]["api"]
    assert m["generation_method"]["toolkit_version"] == "9.9.9"
    assert m["generation_method"]["toolkit_commit"] == "c" * 40
    assert m["generation_method"]["model_version"] == "default-2026.11.24"
    assert m["generated_by"] == "skills/assess/scripts/assess_evidence.py"
    assert m["generated_at"] == "2026-10-01T09:30:00Z"
    params = m["parameters"]
    assert params["period_start"] == "2026-07-01" and params["period_end"] == "2026-09-30"
    assert params["branches"] == ["main"]
    assert params["environments"] == {"names": ["prod", "production"], "configured": False}
    assert re.fullmatch(r"sha256:[0-9a-f]{64}", params["identities_digest"])
    assert m["completeness"]["population_complete"] is True
    assert m["completeness"]["change_count"] == 7
    refused = {(lim["source"], lim["reason"]) for lim in m["known_limitations"]}
    assert ("change_controls.branches[main].enforce_admins", "no_access") in refused
    assert ("change_controls.branches[main].pr_required", "no_access") in refused
    assert all(lim["reason"] and " " not in lim["reason"] for lim in m["known_limitations"])
    assert m["files"]["changes.jsonl"]["rows"] == 7
    digest = hashlib.sha256((out / "changes.jsonl").read_bytes()).hexdigest()
    assert m["files"]["changes.jsonl"]["sha256"] == digest
    assert m["queries"] and all("%" not in q for q in m["queries"])


def test_the_identities_digest_follows_the_config_and_holds_no_account(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    plain = _manifest(_export(tmp_path, name="plain"))["parameters"]["identities_digest"]
    (tmp_path / "target" / ".assess").mkdir()
    (tmp_path / "target" / ".assess" / "config.toml").write_text(
        '[identities]\nbots = ["helper-app"]\n', encoding="utf-8")
    out = _export(tmp_path, name="confirmed")
    assert _manifest(out)["parameters"]["identities_digest"] != plain
    _assert_no_identity(out)


def test_an_incomplete_census_writes_the_manifest_with_its_reason_and_no_rows(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    out = _export(tmp_path)
    assert (out / "changes.jsonl").exists()
    _github(monkeypatch, FakeGh([_pr(i, approver=DEV_TWO) for i in range(30)], fail_last="502"))
    out = _export(tmp_path)  # the same directory: the earlier rows must not survive
    m = _manifest(out)
    assert m["completeness"]["population_complete"] is False
    assert m["completeness"]["incomplete_reason"] == "truncated"
    assert m["completeness"]["change_count"] is None
    assert not (out / "changes.jsonl").exists() and "changes.jsonl" not in m["files"]
    assert ("change_census", "truncated") in {(lim["source"], lim["reason"]) for lim in m["known_limitations"]}


def test_no_remote_is_an_incomplete_export_with_a_reason_code(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    for module in (mc, ev):
        monkeypatch.setattr(module, "git_remote_url", lambda root: None)
    m = _manifest(_export(tmp_path))
    assert m["completeness"]["population_complete"] is False
    assert m["completeness"]["incomplete_reason"] == "no_remote"


def test_the_export_holds_no_percentage_and_never_says_the_sample(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    out = _export(tmp_path)
    assert "%" not in (out / "manifest.json").read_text(encoding="utf-8")
    for name in ev.EXPORT_FILES:
        if (out / name).exists():  # a plain directory, not a clone: no unlinked_commits.jsonl
            assert "the sample" not in (out / name).read_text(encoding="utf-8").lower()


# ---- GitLab -------------------------------------------------------------------------

def _mr(i: int, *, squash: bool = False) -> dict[str, Any]:
    return {"iid": 40 + i, "title": f"MR title {i}", "description": "See #77",
            "merged_at": _stamp(i), "author": {"username": "dev-one"},
            "merge_user": {"username": "dev-two"}, "sha": _sha("head", i),
            "merge_commit_sha": None if squash else _sha("merge", i),
            "squash_commit_sha": _sha("squash", i) if squash else None}


class FakeGlab:
    def __init__(self, mrs: list[dict[str, Any]]) -> None:
        self.mrs = mrs

    def __call__(self, cmd: list[str], timeout: int, cache: bool = True) -> CliResult:
        url = urlsplit(cmd[-1])
        if url.path.endswith("/approvals") and "merge_requests/" in url.path:
            return CliResult(0, json.dumps({"approved_by": [
                {"user": {"username": "dev-two"}, "approved_at": "2026-07-01T00:00:00Z"}]}), "")
        if url.path.endswith("/closes_issues"):
            return CliResult(0, json.dumps([{"iid": 3}]), "")
        if url.path.endswith("/merge_requests"):
            query = parse_qs(url.query)
            size, page = int(query["per_page"][0]), int(query["page"][0])
            return CliResult(0, json.dumps(self.mrs[(page - 1) * size:page * size]), "")
        return CliResult(1, "", "glab: 403 Forbidden (HTTP 403)\n")


def test_gitlab_rows_take_the_squash_commit_and_read_stale_as_unknown(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(gitlab_cli, "run_cli", FakeGlab([_mr(0), _mr(1, squash=True)]))
    for module in (mc, cc, dc, ev):
        monkeypatch.setattr(module, "open_gitlab", lambda root: PROJECT)
    for module in (mc, ev):
        monkeypatch.setattr(module, "git_remote_url", lambda root: "https://gitlab.example.com/example-org/widgets")
    out = _export(tmp_path)
    rows = _by_head(out)
    assert rows[_sha("head", 0)]["merge_sha"] == _sha("merge", 0)
    assert rows[_sha("head", 1)]["merge_sha"] == _sha("squash", 1)
    assert all(row["stale_approval"] is None for row in rows.values())
    assert all(row["independent_approval"] is True for row in rows.values())
    m = _manifest(out)
    assert m["source_system"]["provider"] == "gitlab"
    assert m["source_system"]["host"] == "gitlab.example.com"
    assert m["source_system"]["repository"] == "example-org/widgets"
    assert ("changes.jsonl.stale_approval", "not_supported") in {
        (lim["source"], lim["reason"]) for lim in m["known_limitations"]}
    assert "%" not in (out / "manifest.json").read_text(encoding="utf-8")
    _assert_no_identity(out)


# ---- the run context and counts-only output ----------------------------------------

def test_the_run_context_and_counts_only_carry_none_of_the_export_text(monkeypatch, tmp_path) -> None:
    _github(monkeypatch, FakeGh(_broken()))
    out = _export(tmp_path)
    blocks = signals.collect(tmp_path / "target", ["change_census", "change_controls", "deploy_controls"],
                             platform=True, period=PERIOD)
    run_context = json.dumps(blocks)
    counts_only = json.dumps(counts_only_scans(blocks))
    shas = {value for row in _rows(out) for value in row.values() if isinstance(value, str)}
    assert shas
    for text in (run_context, counts_only):
        assert not any(sha in text for sha in shas)
        assert ev.POPULATION_WORDS not in text
        assert not any(account in text for account in ACCOUNTS)


def test_the_census_reads_the_merge_commit() -> None:
    assert "mergeCommit" in mc.CENSUS_FIELDS.split(",")


# ---- the command line --------------------------------------------------------------

def test_out_inside_the_target_is_refused(tmp_path, capsys) -> None:
    target = tmp_path / "target"
    target.mkdir()
    code = assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30",
                                 "--out", str(target / "evidence")])
    assert code == 2 and "inside the target" in capsys.readouterr().err
    assert not (target / "evidence").exists()


def test_a_malformed_period_is_refused(tmp_path, capsys) -> None:
    target = tmp_path / "target"
    target.mkdir()
    code = assess_evidence.main([str(target), "--period", "6mo", "--out", str(tmp_path / "out")])
    assert code == 2 and "--period" in capsys.readouterr().err


def test_the_command_writes_four_files_and_exits_by_completeness(monkeypatch, tmp_path) -> None:
    target = _git_target(tmp_path)
    _github(monkeypatch, FakeGh(_broken()))
    code = assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30", "--out", str(tmp_path / "ok")])
    assert code == 0
    assert sorted(p.name for p in (tmp_path / "ok").iterdir()) == sorted(ev.EXPORT_FILES)
    m = _manifest(tmp_path / "ok")
    assert m["generation_method"]["model"] == "default"
    assert m["generation_method"]["model_version"].startswith("default-")
    _github(monkeypatch, FakeGh([_pr(i, approver=DEV_TWO) for i in range(30)], fail_last="502"))
    code = assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30", "--out", str(tmp_path / "bad")])
    assert code == 1 and (tmp_path / "bad" / "manifest.json").exists()


def test_an_incomplete_reconciliation_exits_one_and_keeps_the_population(monkeypatch, tmp_path, capsys) -> None:
    target = tmp_path / "target"
    target.mkdir()  # not a clone: no default branch to read
    _github(monkeypatch, FakeGh(_broken()))
    code = assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30", "--out", str(tmp_path / "out")])
    assert code == 1 and "commit reconciliation incomplete (no_default_branch)" in capsys.readouterr().err
    m = _manifest(tmp_path / "out")
    assert m["completeness"]["population_complete"] is True and (tmp_path / "out" / "changes.jsonl").exists()
    assert m["reconciliation"]["reconciliation_complete"] is False
    assert not (tmp_path / "out" / "unlinked_commits.jsonl").exists()


def test_the_command_names_a_profile_and_its_version(monkeypatch, tmp_path) -> None:
    target = _git_target(tmp_path)
    _github(monkeypatch, FakeGh(_broken()))
    code = assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30",
                                 "--out", str(tmp_path / "out"), "--profile", "handover"])
    assert code == 0
    method = _manifest(tmp_path / "out")["generation_method"]
    assert method["model"] == "handover" and method["model_version"].startswith("profile-handover-")
    assert assess_evidence.main([str(target), "--period", "2026-07-01..2026-09-30",
                                 "--out", str(tmp_path / "x"), "--profile", "no-such"]) == 2
