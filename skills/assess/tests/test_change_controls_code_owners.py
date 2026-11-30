"""Code owner review in change_controls (#1750): the setting, the CODEOWNERS check, the finding.

A branch rule can require code owner review while no CODEOWNERS file names an owner; GitHub
then has no one to ask, so the rule requires nothing. ``code_owner_review`` reads the setting
from the rules and classic protection, ``code_owners_present`` whether a CODEOWNERS file on the
branch names an owner, and ``lib/report/change_controls_report.py`` turns the pair into one
report line. Every read is stubbed; fixtures are invented.
"""
from __future__ import annotations

import base64
import subprocess
from pathlib import Path
from typing import Any

import pytest

import lib.hosting.change_controls as cc
import lib.hosting.config_drift as config_drift
import lib.hosting.gitlab_cli as gitlab_cli
import lib.hosting.review_reality as review_reality
from assess_report import render_report
from lib.counts_only.content_free import counts_only
from lib.docs.ownership_parser import names_an_owner
from lib.hosting.gh_cli import GhUnavailable, GithubRepo
from lib.hosting.gitlab_cli import GitlabProject
from lib.report.change_controls_report import code_owner_finding

REPO = "repos/acme/widget"
RULES = f"{REPO}/rules/branches/main?per_page=100&page=1"
PROTECTION = f"{REPO}/branches/main/protection"
RELEASE_RULES = f"{REPO}/rules/branches/release%2F1.x?per_page=100&page=1"
RELEASE_PROTECTION = f"{REPO}/branches/release%2F1.x/protection"
NOT_PROTECTED = GhUnavailable(f"not_found: `gh api {PROTECTION}` (gh: Branch not protected (HTTP 404))")
REFUSED = GhUnavailable("no_access: `gh api ...` was refused (gh: Resource not accessible (HTTP 403))")
OWNERS = "# who reviews what\n* @owner-team\n"


def _pull_rule(code_owner: Any = True) -> list[dict[str, Any]]:
    params: dict[str, Any] = {"required_approving_review_count": 1}
    if code_owner is not None:
        params["require_code_owner_review"] = code_owner
    return [{"type": "pull_request", "ruleset_source_type": "Repository",
             "ruleset_source": "acme/widget", "ruleset_id": 42, "parameters": params}]


def _contents(rel: str, ref: str = "release%2F1.x") -> str:
    return f"{REPO}/contents/{rel}?ref={ref}"


def _file(text: str) -> dict[str, Any]:
    return {"type": "file", "encoding": "base64",
            "content": base64.b64encode(text.encode()).decode()}


def _github(monkeypatch: pytest.MonkeyPatch, pages: dict[str, Any]) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(cc, "open_gitlab", lambda root: None)
    monkeypatch.setattr(cc, "open_github", lambda root: GithubRepo("acme", "widget"))

    def api(path: str) -> Any:
        calls.append(path)
        got = pages.get(path)
        if isinstance(got, GhUnavailable):
            raise got
        if got is None:
            raise GhUnavailable(f"not_found: `gh api {path}` (gh: Not Found (HTTP 404))")
        return got

    def json_read(args: list[str], timeout: int = 20, cache: bool = True) -> Any:
        assert args[0] == "api" and cache is False  # the file names logins: never cached
        return api(args[1])
    for module in (cc, review_reality, config_drift):
        monkeypatch.setattr(module, "gh_api", api)
    monkeypatch.setattr(cc, "gh_json", json_read)
    return calls


def _main(monkeypatch: pytest.MonkeyPatch, rules: Any, protection: Any = NOT_PROTECTED) -> list[str]:
    return _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: rules,
                                 PROTECTION: protection, f"{REPO}/rulesets/42": {"bypass_actors": []}})


def _on(root: Path, branch: str = "main") -> Path:
    """Make ``root`` a repository checked out on ``branch``."""
    subprocess.run(["git", "init", "-q", "-b", branch, str(root)], check=True,
                   capture_output=True, encoding="utf-8", errors="replace")
    return root


def _codeowners(root: Path, text: str, rel: str = "CODEOWNERS") -> Path:
    if not (root / ".git").exists():
        _on(root)
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")
    return root


# --- the setting ---------------------------------------------------------------------------


def test_a_rule_requiring_code_owner_review_reads_true(tmp_path: Path,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, _pull_rule(True))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["code_owner_review"] is True


def test_classic_protection_requiring_code_owner_reviews_reads_true(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, [], {"required_pull_request_reviews": {"require_code_owner_reviews": True}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["code_owner_review"] is True


def test_neither_source_requiring_it_reads_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, _pull_rule(False), {"required_pull_request_reviews": {
        "require_code_owner_reviews": False}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["code_owner_review"] is False and "code_owner_review_reason" not in entry


def test_an_unreadable_setting_is_null_never_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, REFUSED, NOT_PROTECTED)
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["code_owner_review"] is None and entry["code_owner_review_reason"] == "no_access"


# --- the CODEOWNERS file ---------------------------------------------------------------------


@pytest.mark.parametrize("text, named", [
    (OWNERS, True), ("docs/ owner@example.com\n", True), ("/src/ @acme/core-team # core\n", True),
    ("", False), ("# nobody yet\n\n", False), ("*\n/docs/\n", False), ("* # @commented-out\n", False),
    ("/docs/\\#notes @owner-team\n", True), ("\\#draft/ # @commented-out\n", False),
    ("\\#draft/ @owner-team\n", False)])
def test_a_codeowners_file_names_an_owner(text: str, named: bool) -> None:
    assert names_an_owner(text) is named


@pytest.mark.parametrize("rel", ["CODEOWNERS", ".github/CODEOWNERS", "docs/CODEOWNERS"])
def test_the_default_branch_reads_the_local_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 rel: str) -> None:
    calls = _main(monkeypatch, _pull_rule())
    [entry] = cc.scan_change_controls(_codeowners(tmp_path, OWNERS, rel))["branches"]
    assert entry["code_owners_present"] is True
    assert not any("/contents/" in c for c in calls)


def test_a_checkout_on_another_branch_reads_the_default_through_the_api(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _codeowners(_on(tmp_path, "feature"), "*\n")  # this branch's file says nothing of main
    calls = _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _pull_rule(),
                                  PROTECTION: NOT_PROTECTED, f"{REPO}/rulesets/42": {"bypass_actors": []},
                                  _contents(".github/CODEOWNERS", "main"): _file(OWNERS)})
    [entry] = cc.scan_change_controls(root)["branches"]
    assert entry["code_owners_present"] is True
    assert _contents("CODEOWNERS", "main") in calls


def test_a_file_naming_no_owner_is_not_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, _pull_rule())
    [entry] = cc.scan_change_controls(_codeowners(tmp_path, "# owners to come\n*\n"))["branches"]
    assert entry["code_owners_present"] is False


def _release(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, files: dict[str, Any]) -> dict[str, Any]:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: NOT_PROTECTED,
                          RELEASE_RULES: _pull_rule(), RELEASE_PROTECTION: NOT_PROTECTED,
                          f"{REPO}/rulesets/42": {"bypass_actors": []}, **files})
    (tmp_path / ".assess").mkdir()
    (tmp_path / ".assess" / "config.toml").write_text('[change_controls]\nbranches = ["release/1.x"]\n',
                                                      encoding="utf-8")
    _codeowners(tmp_path, OWNERS)  # the checkout's file says nothing about another branch
    block = cc.scan_change_controls(tmp_path)
    main, release = block["branches"]
    assert main["code_owners_present"] is True
    return dict(release)


def test_a_configured_branch_reads_its_file_through_the_contents_api(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(monkeypatch, tmp_path, {_contents(".github/CODEOWNERS"): _file(OWNERS)})
    assert release["code_owner_review"] is True and release["code_owners_present"] is True


def test_a_configured_branch_with_no_file_is_not_present(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(monkeypatch, tmp_path, {})
    assert release["code_owners_present"] is False and "code_owners_present_reason" not in release


def test_an_entry_that_is_not_a_file_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(monkeypatch, tmp_path, {
        _contents(".github/CODEOWNERS"): {"type": "symlink", "target": "../CODEOWNERS"},
        _contents("docs/CODEOWNERS"): _file(OWNERS)})
    assert release["code_owners_present"] is True


def test_any_file_naming_an_owner_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = _release(monkeypatch, tmp_path, {_contents("CODEOWNERS"): _file("*\n"),
                                               _contents("docs/CODEOWNERS"): _file(OWNERS)})
    assert release["code_owners_present"] is True


@pytest.mark.parametrize("got, reason", [
    (REFUSED, "no_access"),
    (GhUnavailable("gh_timeout: `gh api ...` did not answer"), "gh_timeout"),
    (GhUnavailable("not_found: `gh api ...` (gh: No commit found for the ref release/1.x (HTTP 404))"),
     "not_found"),
    ({"type": "file", "encoding": "none", "content": ""}, "not_reported"),
    ({"type": "file", "encoding": "base64", "content": "@@not base64@@"}, "not_reported")])
def test_an_unread_file_is_null_never_absent(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                             got: Any, reason: str) -> None:
    release = _release(monkeypatch, tmp_path, {_contents("CODEOWNERS"): got})
    assert release["code_owners_present"] is None and release["code_owners_present_reason"] == reason


def test_gitlab_reads_both_fields_not_supported(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = GitlabProject(host="gitlab.example.com", path="grp/app")
    monkeypatch.setattr(cc, "open_gitlab", lambda root: project)
    pages: dict[str, Any] = {"projects/grp%2Fapp": {"default_branch": "main"},
                             "projects/grp%2Fapp/protected_branches?per_page=100": [],
                             "projects/grp%2Fapp/approval_rules?per_page=100": [],
                             "projects/grp%2Fapp/approvals": {"reset_approvals_on_push": True}}

    def api(proj: GitlabProject, path: str, cache: bool = True) -> Any:
        if path not in pages:
            raise GhUnavailable(f"not_found: `glab api {path}` (HTTP 404)")
        return pages[path]
    for module in (cc, gitlab_cli, review_reality):
        monkeypatch.setattr(module, "glab_api", api)
    [entry] = cc.scan_change_controls(_codeowners(tmp_path, OWNERS))["branches"]
    for field in ("code_owner_review", "code_owners_present"):
        assert entry[field] is None and entry[f"{field}_reason"] == "not_supported"  # type: ignore[literal-required]


def test_counts_only_keeps_both_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _main(monkeypatch, _pull_rule())
    out = counts_only({"change_controls": cc.scan_change_controls(tmp_path)})["change_controls"]
    [kept] = out["branches"]
    assert kept["code_owner_review"] is True and kept["code_owners_present"] is False


# --- the finding -----------------------------------------------------------------------------


def _finding(monkeypatch: pytest.MonkeyPatch, root: Path, rules: Any) -> str:
    _main(monkeypatch, rules)
    if not (root / ".git").exists():
        _on(root)
    return code_owner_finding(cc.scan_change_controls(root))


def test_required_review_with_no_codeowners_is_a_finding(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    line = _finding(monkeypatch, tmp_path, _pull_rule())
    assert "`main`" in line and "code owner review" in line.lower() and "CODEOWNERS" in line


def test_a_codeowners_file_naming_an_owner_is_no_finding(tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    root = _codeowners(tmp_path, "* @owner-team\n")
    assert _finding(monkeypatch, root, _pull_rule()) == ""


def test_an_unreadable_setting_is_no_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _finding(monkeypatch, tmp_path, REFUSED) == ""


def test_review_not_required_is_no_finding(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert _finding(monkeypatch, tmp_path, _pull_rule(False)) == ""


@pytest.mark.parametrize("block", [None, {"available": False, "reason": "network"},
                                   {"available": True, "branches": [{"name": "main", "code_owner_review": True,
                                                                     "code_owners_present": None}]}])
def test_an_unread_block_or_file_is_no_finding(block: Any) -> None:
    assert code_owner_finding(block) == ""


def test_every_branch_is_named_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    block = {"available": True, "branches": [
        {"name": "main", "code_owner_review": True, "code_owners_present": False},
        {"name": "release/1.x", "code_owner_review": True, "code_owners_present": False},
        {"name": "next", "code_owner_review": True, "code_owners_present": True}]}
    line = code_owner_finding(block)
    assert "`main`" in line and "`release/1.x`" in line and "`next`" not in line


def test_the_deterministic_report_carries_the_finding() -> None:
    ctx: dict[str, Any] = {"change_controls": {"available": True, "provider": "github", "branches": [
        {"name": "main", "default": True, "code_owner_review": True, "code_owners_present": False}]}}
    report = render_report(ctx, "widget")
    assert code_owner_finding(ctx["change_controls"]) in report
    assert code_owner_finding(ctx["change_controls"]) != ""
    assert "No cross-practice findings recorded" not in report
