"""lib/hosting/change_controls.py: the change_controls block (#1665).

Every read is stubbed: ``open_github``, ``open_gitlab``, ``gh_api`` and ``glab_api`` are
replaced on every module the collector reads through (it reuses the reads of
``review_reality``, ``config_drift`` and ``gitlab_cli``), so no test reaches the network.
Fixtures are invented.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

import lib.hosting.change_controls as cc
import lib.hosting.config_drift as config_drift
import lib.hosting.gitlab_cli as gitlab_cli
import lib.hosting.review_reality as review_reality
import lib.manifest.check_manifest as cm
import lib.scoring.level_tally as lt
from lib.counts_only.content_free import counts_only
from lib.hosting.gh_cli import GhUnavailable, GithubRepo
from lib.hosting.gitlab_cli import GitlabProject

REPO = "repos/acme/widget"
RULES = f"{REPO}/rules/branches/main?per_page=100&page=1"
PROTECTION = f"{REPO}/branches/main/protection"
BRANCH = f"{REPO}/branches/main"
# What a caller without admin access gets from the protection read, protected or not.
HIDDEN = GhUnavailable(f"not_found: `gh api {PROTECTION}` (gh: Not Found (HTTP 404))")
NO_CLASSIC = {"protected": True, "protection": {"enabled": False}}
NOT_PROTECTED = GhUnavailable(f"not_found: `gh api {PROTECTION}` (gh: Branch not protected (HTTP 404))")
REFUSED = GhUnavailable("no_access: `gh api ...` was refused (gh: Resource not accessible (HTTP 403))")
PLAN_GATE = GhUnavailable("no_access: `gh api ...` was refused (gh: Upgrade to GitHub Pro or make "
                          "this repository public to enable this feature. (HTTP 403))")
FIELDS = ("pr_required", "required_approvals", "last_push_approval", "dismiss_stale_reviews",
          "required_status_checks", "force_push_blocked", "deletion_blocked", "enforce_admins",
          "bypass_defined", "bypass_actor_count")

GL = GitlabProject(host="gitlab.example.com", path="grp/app")
GL_PROJECT = "projects/grp%2Fapp"
GL_PROTECTED = "projects/grp%2Fapp/protected_branches?per_page=100"
GL_RULES = "projects/grp%2Fapp/approval_rules?per_page=100"
GL_APPROVALS = "projects/grp%2Fapp/approvals"
GL_NAMESPACE = "namespaces/grp"
GL_META = {"default_branch": "main", "namespace": {"kind": "group", "full_path": "grp"}}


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
            raise GhUnavailable(f"not_found: `gh api {path}` (HTTP 404)")
        return got
    for module in (cc, review_reality, config_drift):
        monkeypatch.setattr(module, "gh_api", api)
    # The CODEOWNERS read of a configured branch (#1750) goes through gh_json, uncached.
    monkeypatch.setattr(cc, "gh_json", lambda args, timeout=20, cache=True: api(args[1]))
    return calls


def _gitlab(monkeypatch: pytest.MonkeyPatch, pages: dict[str, Any]) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(cc, "open_gitlab", lambda root: GL)

    def no_github(root: Path) -> GithubRepo:
        raise AssertionError("a GitLab remote never reads GitHub")
    monkeypatch.setattr(cc, "open_github", no_github)

    def api(project: GitlabProject, path: str, cache: bool = True) -> Any:
        calls.append(path)
        got = pages.get(path)
        if isinstance(got, GhUnavailable):
            raise got
        if got is None:
            raise GhUnavailable(f"not_found: `glab api {path}` (HTTP 404)")
        return got
    for module in (cc, gitlab_cli, review_reality):
        monkeypatch.setattr(module, "glab_api", api)
    return calls


def _config(root: Path, text: str) -> Path:
    (root / ".assess").mkdir(exist_ok=True)
    (root / ".assess" / "config.toml").write_text(text, encoding="utf-8")
    return root


def _values(entry: Any) -> dict[str, Any]:
    return {k: entry[k] for k in FIELDS}


def _reasons(entry: Any) -> dict[str, Any]:
    return {k: entry.get(f"{k}_reason") for k in FIELDS if entry[k] is None}


def _protection() -> dict[str, Any]:
    return {
        "required_pull_request_reviews": {
            "required_approving_review_count": 2, "dismiss_stale_reviews": True,
            "require_last_push_approval": True,
            "bypass_pull_request_allowances": {"users": [{"id": 7}], "teams": [], "apps": []}},
        "required_status_checks": {"strict": True, "contexts": ["build", "lint"],
                                   "checks": [{"context": "build", "app_id": 1}]},
        "enforce_admins": {"enabled": True},
        "allow_force_pushes": {"enabled": False},
        "allow_deletions": {"enabled": False},
    }


def _ruleset_rules(ruleset_id: int = 42) -> list[dict[str, Any]]:
    source = {"ruleset_source_type": "Repository", "ruleset_source": "acme/widget",
              "ruleset_id": ruleset_id}
    return [
        {"type": "pull_request", **source,
         "parameters": {"required_approving_review_count": 1, "dismiss_stale_reviews_on_push": False,
                        "require_last_push_approval": False}},
        {"type": "required_status_checks", **source,
         "parameters": {"required_status_checks": [{"context": "build"}, {"context": "test"}]}},
        {"type": "non_fast_forward", **source},
        {"type": "deletion", **source},
    ]


# --- GitHub ------------------------------------------------------------------------------


def test_a_protected_branch_reads_true(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: _protection()})
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is True and block["provider"] == "github"
    assert block["configured"] is False
    [entry] = block["branches"]
    assert entry["name"] == "main" and entry["default"] is True
    assert _values(entry) == {
        "pr_required": True, "required_approvals": 2, "last_push_approval": True,
        "dismiss_stale_reviews": True, "required_status_checks": 2, "force_push_blocked": True,
        "deletion_blocked": True, "enforce_admins": True, "bypass_defined": True,
        "bypass_actor_count": 1}
    assert _reasons(entry) == {}


def test_an_unprotected_branch_reads_false(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: NOT_PROTECTED})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert _values(entry) == {
        "pr_required": False, "required_approvals": 0, "last_push_approval": False,
        "dismiss_stale_reviews": False, "required_status_checks": 0, "force_push_blocked": False,
        "deletion_blocked": False, "enforce_admins": False, "bypass_defined": False,
        "bypass_actor_count": 0}


def test_a_ruleset_alone_binds_administrators(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(),
                          PROTECTION: NOT_PROTECTED, f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": []}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["enforce_admins"] is True and entry["bypass_defined"] is False


def test_classic_protection_that_exempts_administrators_defines_a_bypass(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prot = {**_protection(), "enforce_admins": {"enabled": False}}
    prot["required_pull_request_reviews"] = {"required_approving_review_count": 1}
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: prot})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["enforce_admins"] is False and entry["bypass_defined"] is True
    assert entry["bypass_actor_count"] == 0  # administrators are a role, not a listed actor


def test_classic_exemption_with_a_ruleset_reads_null(tmp_path: Path,
                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    prot = {**_protection(), "enforce_admins": {"enabled": False}}
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(), PROTECTION: prot,
                          f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": []}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["enforce_admins"] is None and entry["enforce_admins_reason"] == "mixed_sources"
    assert entry["bypass_defined"] is True  # the classic allowance names one user
    prot["required_pull_request_reviews"] = {"required_approving_review_count": 1}
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["bypass_defined"] is None and entry["bypass_defined_reason"] == "mixed_sources"


def test_every_rules_page_is_read_and_a_full_list_is_truncated(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    full = [{"type": "deletion", "ruleset_id": 1}] * cc.PAGE
    page2 = RULES.replace("&page=1", "&page=2")
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: full, page2: _ruleset_rules(),
                          PROTECTION: NOT_PROTECTED, f"{REPO}/rulesets/1": {"bypass_actors": []},
                          f"{REPO}/rulesets/42": {"bypass_actors": []}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_status_checks"] == 2 and entry["pr_required"] is True
    pages = {RULES.replace("&page=1", f"&page={n}"): full for n in range(1, cc.MAX_PAGES + 1)}
    _github(monkeypatch, {REPO: {"default_branch": "main"}, **pages, PROTECTION: NOT_PROTECTED})
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is False and block["reason"].startswith("truncated:")


def test_a_refused_read_is_null_with_a_reason_never_false(tmp_path: Path,
                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: REFUSED, PROTECTION: REFUSED})
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is True
    [entry] = block["branches"]
    assert all(v is None for v in _values(entry).values())
    assert set(_reasons(entry).values()) == {"no_access"}


def test_a_plan_gate_is_null_with_its_own_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: PLAN_GATE})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["enforce_admins"] is None and entry["enforce_admins_reason"] == "plan_gated"
    assert entry["pr_required"] is None and entry["pr_required_reason"] == "plan_gated"


def test_a_ruleset_rule_decides_a_flag_the_refused_protection_cannot(tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(),
                          PROTECTION: REFUSED, f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": []}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["pr_required"] is True and entry["force_push_blocked"] is True
    assert entry["deletion_blocked"] is True
    # A count needs both sources: the protection could add approvals or checks.
    assert entry["required_approvals"] is None and entry["required_approvals_reason"] == "no_access"
    assert entry["required_status_checks"] is None
    assert entry["last_push_approval"] is None and entry["enforce_admins"] is None


def _hidden(monkeypatch: pytest.MonkeyPatch, branch: Any, rules: Any = None) -> list[str]:
    return _github(monkeypatch, {
        REPO: {"default_branch": "main"}, RULES: _ruleset_rules() if rules is None else rules,
        PROTECTION: HIDDEN, BRANCH: branch, f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": []}})


def test_a_hidden_protection_read_with_no_classic_protection_counts_the_rules(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hidden(monkeypatch, NO_CLASSIC)
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert _values(entry) == {
        "pr_required": True, "required_approvals": 1, "last_push_approval": False,
        "dismiss_stale_reviews": False, "required_status_checks": 2, "force_push_blocked": True,
        "deletion_blocked": True, "enforce_admins": True, "bypass_defined": False,
        "bypass_actor_count": 0}
    assert _reasons(entry) == {}


@pytest.mark.parametrize("branch", [
    {"protected": True, "protection": {"enabled": True}},
    {"protected": True},
    {"protected": True, "protection": {}},
    {"protected": True, "protection": {"enabled": None}},
    [],
    GhUnavailable("not_found: `gh api ...` (gh: Branch not found (HTTP 404))"),
    REFUSED,
], ids=["enabled", "no_protection", "no_enabled", "null_enabled", "not_a_dict", "404", "403"])
def test_a_branch_read_that_does_not_rule_out_classic_protection_keeps_the_null(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, branch: Any) -> None:
    _hidden(monkeypatch, branch)
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["pr_required"] is True
    for field in ("required_approvals", "required_status_checks", "enforce_admins",
                  "dismiss_stale_reviews", "last_push_approval"):
        assert entry[field] is None and entry[f"{field}_reason"] == "not_found", field


def test_another_failure_of_the_branch_read_makes_the_block_unavailable(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hidden(monkeypatch, GhUnavailable("gh_timeout: `gh api ...`"))
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is False and block["reason"].startswith("gh_timeout")


def test_only_a_404_protection_read_asks_the_branch(tmp_path: Path,
                                                    monkeypatch: pytest.MonkeyPatch) -> None:
    for refusal in (REFUSED, PLAN_GATE, NOT_PROTECTED):
        calls = _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [],
                                      PROTECTION: refusal, BRANCH: NO_CLASSIC})
        cc.scan_change_controls(tmp_path)
        assert BRANCH not in calls


@pytest.mark.parametrize(("branch", "expected"), [
    (NO_CLASSIC, False),
    ({"protected": True, "protection": {"enabled": True}}, None),
    (REFUSED, None),
    (GhUnavailable("gh_timeout: `gh api ...`"), None),
])
def test_review_reality_reads_a_hidden_protection_read(monkeypatch: pytest.MonkeyPatch,
                                                       branch: Any, expected: bool | None) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, f"{REPO}/rules/branches/main": [],
                          PROTECTION: HIDDEN, BRANCH: branch})
    assert review_reality.branch_rules("acme/widget") == (expected, False)


def test_rulesets_and_protection_combine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(),
                          PROTECTION: _protection(),
                          f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": [
                              {"actor_type": "Team", "bypass_mode": "always"},
                              {"actor_type": "Integration", "bypass_mode": "pull_request"}]}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] == 2  # the stricter of 1 (ruleset) and 2 (protection)
    assert entry["required_status_checks"] == 3  # build, lint and test, each once
    assert entry["bypass_actor_count"] == 3 and entry["bypass_defined"] is True


def test_a_ruleset_without_bypass_actors_reads_bypass_null(tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    # GitHub sends bypass_actors only to a caller with write access to the ruleset.
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(),
                          PROTECTION: NOT_PROTECTED, f"{REPO}/rulesets/42": {"id": 42, "name": "x"}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["bypass_defined"] is None and entry["bypass_defined_reason"] == "not_reported"
    assert entry["bypass_actor_count"] is None
    assert entry["required_approvals"] == 1 and entry["required_status_checks"] == 2


def test_a_refused_ruleset_read_reads_bypass_null(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(),
                          PROTECTION: NOT_PROTECTED, f"{REPO}/rulesets/42": REFUSED})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["bypass_defined"] is None and entry["bypass_defined_reason"] == "no_access"


def test_a_known_bypass_actor_decides_bypass_defined(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rules = _ruleset_rules(42) + [{**_ruleset_rules(43)[2]}]
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: rules, PROTECTION: NOT_PROTECTED,
                          f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": [{"actor_type": "Team"}]},
                          f"{REPO}/rulesets/43": {"id": 43}})
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["bypass_defined"] is True
    assert entry["bypass_actor_count"] is None and entry["bypass_actor_count_reason"] == "not_reported"


def test_configured_branches_follow_the_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    release = f"{REPO}/rules/branches/release%2F1.x?per_page=100&page=1"
    calls = _github(monkeypatch, {
        REPO: {"default_branch": "main"}, RULES: _ruleset_rules(), PROTECTION: NOT_PROTECTED,
        release: _ruleset_rules(), f"{REPO}/branches/release%2F1.x/protection": NOT_PROTECTED,
        f"{REPO}/rulesets/42": {"id": 42, "bypass_actors": []}})
    root = _config(tmp_path, '[change_controls]\nenvironments = ["live"]\n'
                             'branches = ["release/1.x", "main", " "]\n')
    block = cc.scan_change_controls(root)
    assert block["configured"] is True
    assert [(b["name"], b["default"]) for b in block["branches"]] == [("main", True), ("release/1.x", False)]
    assert calls.count(f"{REPO}/rulesets/42") == 1  # one read per ruleset, however many branches


@pytest.mark.parametrize("text", ["[change_controls]\nbranches = []\n",
                                  '[change_controls]\nbranches = "release"\n',
                                  "change_controls = 1\n"])
def test_an_empty_or_malformed_branch_list_reads_the_default_only(tmp_path: Path,
                                                                  monkeypatch: pytest.MonkeyPatch,
                                                                  text: str) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: NOT_PROTECTED})
    block = cc.scan_change_controls(_config(tmp_path, text))
    assert block["configured"] is False and [b["name"] for b in block["branches"]] == ["main"]


def test_another_failure_makes_the_block_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [],
                          PROTECTION: GhUnavailable("rate_limited: still rate limited")})
    assert cc.scan_change_controls(tmp_path) == {"available": False,
                                                 "reason": "rate_limited: still rate limited"}


def test_a_refused_repository_read_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: REFUSED})
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is False and block["reason"].startswith("no_access:")


def test_no_remote_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cc, "open_gitlab", lambda root: None)

    def refuse(root: Path) -> GithubRepo:
        raise GhUnavailable("no_remote: no github.com remote to compare against")
    monkeypatch.setattr(cc, "open_github", refuse)
    assert cc.scan_change_controls(tmp_path)["reason"].startswith("no_remote:")


@pytest.mark.parametrize("rules", [{"type": "pull_request"}, [None], "x"])
def test_malformed_rules_are_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, rules: Any) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: rules, PROTECTION: NOT_PROTECTED})
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is False and block["reason"].startswith("gh_bad_json:")


def test_review_reality_still_reads_the_shared_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    """The rules read is shared, and review_reality keeps its unpaged read and reads a refusal
    as unknown."""
    unpaged = f"{REPO}/rules/branches/main"
    _github(monkeypatch, {REPO: {"default_branch": "main"}, unpaged: REFUSED, PROTECTION: NOT_PROTECTED})
    assert review_reality.branch_rules("acme/widget") == (None, None)
    _github(monkeypatch, {REPO: {"default_branch": "main"}, unpaged: _ruleset_rules(),
                          PROTECTION: NOT_PROTECTED})
    assert review_reality.branch_rules("acme/widget") == (True, False)


# --- GitLab ------------------------------------------------------------------------------


def _gl_rule(name: str = "main", push: list[dict[str, Any]] | None = None,
             force: bool = False) -> dict[str, Any]:
    return {"name": name, "push_access_levels": push if push is not None else [{"access_level": 0}],
            "merge_access_levels": [{"access_level": 40}], "allow_force_push": force}


def _gl_pages(**over: Any) -> dict[str, Any]:
    pages: dict[str, Any] = {
        GL_PROJECT: GL_META, GL_NAMESPACE: {"plan": "premium"}, GL_PROTECTED: [_gl_rule()],
        GL_RULES: [{"rule_type": "regular", "approvals_required": 2, "protected_branches": [{"name": "main"}]},
                   {"rule_type": "report_approver", "approvals_required": 5, "protected_branches": []}],
        GL_APPROVALS: {"reset_approvals_on_push": True, "merge_requests_disable_committers_approval": True}}
    return {**pages, **over}


def test_gitlab_protected_branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages())
    block = cc.scan_change_controls(tmp_path)
    assert block["available"] is True and block["provider"] == "gitlab"
    [entry] = block["branches"]
    assert entry["name"] == "main" and entry["default"] is True
    assert _values(entry) == {
        "pr_required": True, "required_approvals": 2, "last_push_approval": None,
        "dismiss_stale_reviews": True, "required_status_checks": None, "force_push_blocked": True,
        "deletion_blocked": True, "enforce_admins": None, "bypass_defined": False,
        "bypass_actor_count": 0}
    assert _reasons(entry) == {"required_status_checks": "not_supported", "enforce_admins": "not_supported",
                               "last_push_approval": "not_equivalent"}


@pytest.mark.parametrize("committers_barred", [True, False])
def test_gitlab_never_reads_the_committer_setting_as_last_push_approval(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, committers_barred: bool) -> None:
    settings = {"reset_approvals_on_push": True,
                "merge_requests_disable_committers_approval": committers_barred}
    _gitlab(monkeypatch, _gl_pages(**{GL_APPROVALS: settings}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["last_push_approval"] is None and entry["last_push_approval_reason"] == "not_equivalent"


def test_gitlab_unprotected_branch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rules = [{"rule_type": "regular", "approvals_required": 1, "applies_to_all_protected_branches": True}]
    _gitlab(monkeypatch, _gl_pages(**{GL_PROTECTED: [_gl_rule("release-*")], GL_RULES: rules}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert (entry["pr_required"], entry["force_push_blocked"], entry["deletion_blocked"]) == (False, False, False)
    assert entry["required_approvals"] == 0  # the rule covers protected branches only
    assert entry["bypass_defined"] is False


def test_gitlab_named_push_grant_is_a_bypass_actor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    push = [{"access_level": 0}, {"access_level": 40, "user_id": 9}]
    _gitlab(monkeypatch, _gl_pages(**{GL_PROTECTED: [_gl_rule(push=push, force=True)]}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["pr_required"] is True and entry["force_push_blocked"] is False
    assert entry["bypass_actor_count"] == 1 and entry["bypass_defined"] is True


def test_gitlab_developers_who_may_push_need_no_merge_request(tmp_path: Path,
                                                              monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_PROTECTED: [_gl_rule(push=[{"access_level": 30}])]}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["pr_required"] is False and entry["deletion_blocked"] is True


def test_gitlab_free_reads_the_approval_fields_not_enforceable(tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _gitlab(monkeypatch, _gl_pages(**{GL_NAMESPACE: {"plan": "free"}}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    for field in ("required_approvals", "last_push_approval", "dismiss_stale_reviews"):
        assert entry[field] is None and entry[f"{field}_reason"] == "tier_not_enforceable", field
    assert entry["pr_required"] is True and entry["force_push_blocked"] is True
    assert GL_RULES not in calls and GL_APPROVALS not in calls


def test_gitlab_unknown_plan_still_reads_the_approval_rules(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_NAMESPACE: REFUSED}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] == 2


def test_gitlab_refused_protection_is_null_with_reason(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_PROTECTED: GhUnavailable("not_found: `glab api ...` (HTTP 404)")}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    for field in ("pr_required", "force_push_blocked", "deletion_blocked", "bypass_defined",
                  "bypass_actor_count"):
        assert entry[field] is None and entry[f"{field}_reason"] == "not_found", field


def test_gitlab_refused_protection_names_its_reason_for_approval_coverage(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rules = [{"rule_type": "regular", "approvals_required": 1, "applies_to_all_protected_branches": True}]
    _gitlab(monkeypatch, _gl_pages(**{GL_PROTECTED: REFUSED, GL_RULES: rules}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] is None and entry["required_approvals_reason"] == "no_access"


def test_gitlab_every_approval_rules_page_is_read_and_a_full_list_is_null(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    filler = [{"rule_type": "regular", "approvals_required": 0, "protected_branches": []}] * cc.PAGE
    covering = [{"rule_type": "regular", "approvals_required": 3, "protected_branches": [{"name": "main"}]}]
    calls = _gitlab(monkeypatch, _gl_pages(**{GL_RULES: filler, f"{GL_RULES}&page=2": covering}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] == 3 and f"{GL_RULES}&page=2" in calls
    pages = {GL_RULES if n == 1 else f"{GL_RULES}&page={n}": filler for n in range(1, cc.MAX_PAGES + 1)}
    _gitlab(monkeypatch, _gl_pages(**pages))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    assert entry["required_approvals"] is None and entry["required_approvals_reason"] == "truncated"
    assert entry["pr_required"] is True  # the cap nulls only the field it decides


def test_gitlab_refused_approval_reads_are_null_with_reason(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_RULES: REFUSED, GL_APPROVALS: REFUSED}))
    [entry] = cc.scan_change_controls(tmp_path)["branches"]
    for field in ("required_approvals", "dismiss_stale_reviews"):
        assert entry[field] is None and entry[f"{field}_reason"] == "no_access", field
    assert entry["last_push_approval_reason"] == "not_equivalent"
    assert entry["pr_required"] is True


def test_gitlab_other_failure_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_RULES: GhUnavailable("glab_timeout: no answer")}))
    assert cc.scan_change_controls(tmp_path)["reason"].startswith("glab_timeout:")


def test_gitlab_refused_project_read_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _gitlab(monkeypatch, _gl_pages(**{GL_PROJECT: REFUSED}))
    assert cc.scan_change_controls(tmp_path)["available"] is False


# --- registration, privacy and the level -------------------------------------------------


def test_the_collector_runs_on_the_platform_pass() -> None:
    import lib.run.signals as signals

    assert "change_controls" in signals.PLATFORM_SCANS
    collector = next(c for c in cm.collectors(cm.core_manifest()) if c["id"] == "core.change_controls")
    assert collector.get("network") is True and collector.get("platform_pass") is True


def test_an_offline_run_reads_network(tmp_path: Path) -> None:
    import lib.run.signals as signals

    block = signals.collect(tmp_path, ["change_controls"])["change_controls"]
    assert block["available"] is False and block["reason"].startswith("network")


def test_counts_only_keeps_every_setting_and_drops_the_name(tmp_path: Path,
                                                            monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: _ruleset_rules(), PROTECTION: REFUSED,
                          f"{REPO}/rulesets/42": {"id": 42}})
    block = cc.scan_change_controls(tmp_path)
    out = counts_only({"change_controls": block})["change_controls"]
    assert out["available"] is True and out["provider"] == "github" and out["configured"] is False
    [kept], [entry] = out["branches"], block["branches"]
    assert "name" not in kept and kept["default"] is True
    for field in FIELDS:
        assert kept[field] == entry[field], field  # type: ignore[literal-required]
        if entry[field] is None:  # type: ignore[literal-required]
            assert kept[f"{field}_reason"] == entry[f"{field}_reason"], field  # type: ignore[literal-required]


def test_the_block_leaves_the_default_level_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _github(monkeypatch, {REPO: {"default_branch": "main"}, RULES: [], PROTECTION: _protection()})
    model = lt.default_model()
    assert lt.level_result(model, {"change_controls": cc.scan_change_controls(tmp_path)}) == \
        lt.level_result(model, {})
