"""Tests for the outside-tracker evidence scan (issue #1710)."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from lib.counts_only.content_free import counts_only_scans
from lib.hosting.merged_sample import PR_FIELDS, MergedSample
from lib.run.scan_registry import SCANS
from lib.run.signals import PLATFORM_SCANS, collect
from lib.tracker_evidence import (
    MAX_FAMILIES,
    NOT_KEYS,
    change_keys,
    count_keys,
    merge_branch,
    scan_tracker_evidence,
    tracker_kinds,
)

AUTHOR = "Pat Example"
EMAIL = "pat@example.invalid"

SUBJECTS = [
    "ABC-101 Add the invoice export",
    "Fix rounding in totals (ABC-102)",
    "Merge pull request #7 from someorg/feature/abc-103-retry-queue",
    "Merge branch 'bugfix/ABC-104-timeouts' into 'main'",
    "Tidy the readme",
    "XYZ-9 one-off key that never recurs",
]
NOISE_SUBJECTS = [
    "Read files as UTF-8 by default",
    "Pin the SHA-256 digest of the base image",
    "Patch CVE-2024-1234 in the parser",
    "Store dates as ISO-8601",
    "Bump to python-3.12 and node-18.2",
    "Close issue-17 and issue-18 notes",
]


def _git(repo: Path, *args: str) -> str:
    env = {"GIT_AUTHOR_NAME": AUTHOR, "GIT_AUTHOR_EMAIL": EMAIL, "GIT_COMMITTER_NAME": AUTHOR,
           "GIT_COMMITTER_EMAIL": EMAIL, "GIT_AUTHOR_DATE": "2026-11-20T10:00:00Z",
           "GIT_COMMITTER_DATE": "2026-11-20T10:00:00Z", "PATH": __import__("os").environ["PATH"],
           "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(repo)}
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=env).stdout


def _repo(tmp_path: Path, files: dict[str, str], subjects: list[str]) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "Initial commit")
    for subject in subjects:
        _git(repo, "commit", "-q", "--allow-empty", "-m", subject)
    return repo


JIRA_FILES = {"pyproject.toml": '[project]\nname = "svc"\ndependencies = ["jira>=3"]\n',
              "src/app.py": "print('hi')\n"}


@pytest.fixture
def jira_repo(tmp_path: Path) -> Path:
    return _repo(tmp_path, JIRA_FILES, SUBJECTS)


def _scan(repo: Path, sample: object | None = None) -> dict:
    from lib.agents.agent_building import scan_agent_building
    if sample is None:
        sample = {"available": False, "reason": "network: reads GitHub or GitLab"}
    return dict(scan_tracker_evidence(repo, "6mo", scan_agent_building(repo), sample))


# -- key matching ---------------------------------------------------------------------------


def test_change_keys_reads_subject_keys_and_case_folds_branch_names() -> None:
    assert change_keys("ABC-12 Add a thing", None) == {"ABC"}
    assert change_keys("Merge thing", "feature/abc-12-retry") == {"ABC"}
    assert change_keys("lowercase abc-12 in a subject is no key", None) == set()
    assert change_keys("Two keys ABC-1 and DEF-22", None) == {"ABC", "DEF"}


@pytest.mark.parametrize("text", ["UTF-8", "SHA-256", "ISO-8601", "RFC-7231", "CVE-2024-1234",
                                  "python-3.12", "NODE-18.2", "issue-17", "fix-3", "v-2", "A-1"])
def test_standards_versions_and_branch_words_are_not_keys(text: str) -> None:
    assert change_keys(text, text) == set()


def test_bot_branches_long_numbers_and_go_keys() -> None:
    assert change_keys(None, "renovate/actions-checkout-4.x") == set()
    assert change_keys(None, "dependabot/npm/abc-1") == set()
    assert change_keys(None, "topic/checkout-4.x") == set()
    assert change_keys("ABC-12345678 large tracker", None) == {"ABC"}
    assert change_keys("GO-42 a Jira project named GO", None) == {"GO"}
    assert change_keys("Build with go-1.22", "go-1.22") == set()


def test_the_denylist_names_the_standards() -> None:
    assert {"UTF", "SHA", "ISO", "RFC", "CVE"} <= NOT_KEYS


@pytest.mark.parametrize("subject, branch", [
    ("Merge pull request #7 from someorg/feature/abc-1-x", "feature/abc-1-x"),
    ("Merge branch 'bugfix/ABC-4' into 'main'", "bugfix/ABC-4"),
    ("Merge branch 'topic'", "topic"),
    ("Merge remote-tracking branch 'origin/abc-9'", "origin/abc-9"),
    ("Add a thing", None),
])
def test_merge_branch_reads_the_branch_a_merge_subject_carries(subject: str, branch: str | None) -> None:
    assert merge_branch(subject) == branch


def test_a_family_counts_only_when_it_recurs_across_two_changes() -> None:
    counted = count_keys([{"ABC"}, {"ABC", "XYZ"}, set(), {"QQ"}], tracker="jira")
    assert counted == (1 + 1, [{"family": "ABC", "changes": 2, "tracker": "jira"}])


def test_families_are_capped_and_ordered_by_changes() -> None:
    keys = [{f"K{i:02d}"} for i in range(MAX_FAMILIES + 5) for _ in range(2)] + [{"ZZ"}] * 3
    with_key, families = count_keys(keys, tracker="unattributed")
    assert with_key == len(keys)
    assert len(families) == MAX_FAMILIES and families[0] == {"family": "ZZ", "changes": 3,
                                                             "tracker": "unattributed"}


# -- tracker kinds ---------------------------------------------------------------------------


def test_tracker_kinds_read_sdk_config_ci_and_mcp_evidence(tmp_path: Path) -> None:
    files = {
        ".acli/config.yml": "site: x\n",
        ".linear/config.json": "{}\n",
        ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      - uses: atlassian/gajira-login@v3\n",
        ".gitlab-ci.yml": "notify:\n  script:\n    - curl https://api.linear.app/graphql\n",
        ".mcp.json": json.dumps({"mcpServers": {"atlassian": {"url": "https://example.invalid/mcp"}}}),
    }
    repo = _repo(tmp_path, files, [])
    kinds = tracker_kinds(repo, {"available": True, "issue_trackers": ["jira", "github"]})
    assert kinds == [{"kind": "jira", "evidence": ["ci", "config", "mcp", "sdk"]},
                     {"kind": "linear", "evidence": ["ci", "config"]}]


def test_commented_ci_steps_and_unrelated_mcp_paths_are_not_evidence(tmp_path: Path) -> None:
    files = {
        ".github/workflows/ci.yml": "jobs:\n  t:\n    steps:\n      # - uses: atlassian/gajira-create@v3\n"
                                    "      - run: make test\n",
        ".mcp.json": json.dumps({"mcpServers": {"files": {
            "command": "npx", "args": ["server-filesystem", "/workspace/nonlinear-models",
                                       "/data/linear-models", "/srv/jira_exports"]}}}),
    }
    assert tracker_kinds(_repo(tmp_path, files, []), {"available": False}) == []


def test_an_mcp_server_is_matched_on_its_package_or_url(tmp_path: Path) -> None:
    files = {".mcp.json": json.dumps({"mcpServers": {
        "tickets": {"command": "npx", "args": ["-y", "@linear/mcp-server"]},
        "work": {"url": "https://mcp.atlassian.com/v1/sse"}}})}
    kinds = tracker_kinds(_repo(tmp_path, files, []), {"available": False})
    assert kinds == [{"kind": "jira", "evidence": ["mcp"]}, {"kind": "linear", "evidence": ["mcp"]}]


def test_an_untracked_config_file_and_a_git_host_tracker_are_not_evidence(tmp_path: Path) -> None:
    repo = _repo(tmp_path, {"README.md": "hi\n"}, [])
    (repo / ".jira.yml").write_text("project: X\n", encoding="utf-8")
    assert tracker_kinds(repo, {"available": True, "issue_trackers": ["gitlab"]}) == []


# -- the block -------------------------------------------------------------------------------


def test_jira_fixture_reports_jira_and_the_keyed_change_count_offline(jira_repo: Path) -> None:
    block = _scan(jira_repo)
    assert block["available"] is True
    assert block["trackers"] == [{"kind": "jira", "evidence": ["sdk"]}]
    history = block["history"]
    assert history["source"] == "git_history"
    assert history["changes_read"] == len(SUBJECTS) + 1
    assert history["changes_with_key"] == 4
    assert history["families"] == [{"family": "ABC", "changes": 4, "tracker": "jira"}]
    assert history["capped"] is False
    assert block["platform"] == {"source": "platform", "changes_read": None, "changes_with_key": None,
                                 "capped": False, "families": [], "reason": "network"}


def test_noise_only_fixture_reports_no_key_family(tmp_path: Path) -> None:
    block = _scan(_repo(tmp_path, {"README.md": "x\n"}, NOISE_SUBJECTS * 2))
    assert block["history"]["changes_with_key"] == 0
    assert block["history"]["families"] == []
    assert block["trackers"] == []


def test_a_family_with_no_tracker_evidence_reads_unattributed(tmp_path: Path) -> None:
    block = _scan(_repo(tmp_path, {"README.md": "x\n"}, SUBJECTS))
    assert block["history"]["families"][0]["tracker"] == "unattributed"


def test_two_tracker_kinds_leave_families_unattributed(tmp_path: Path) -> None:
    files = {**JIRA_FILES, ".linear/config.json": "{}\n"}
    block = _scan(_repo(tmp_path, files, SUBJECTS))
    assert [t["kind"] for t in block["trackers"]] == ["jira", "linear"]
    assert block["history"]["families"][0]["tracker"] == "unattributed"


def test_history_cap_is_reported(jira_repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.tracker_evidence as te
    monkeypatch.setattr(te, "HISTORY_CAP", 3)
    history = _scan(jira_repo)["history"]
    assert history["changes_read"] == 3 and history["capped"] is True


def test_outside_a_git_checkout_the_block_is_unavailable(tmp_path: Path) -> None:
    block = dict(scan_tracker_evidence(tmp_path, "6mo", {"available": False, "reason": "x"},
                                       {"available": False, "reason": "no_remote: none"}))
    assert block["available"] is False and block["reason"].startswith("not_a_repo:")
    assert block["history"]["changes_read"] is None and block["history"]["reason"] == "not_a_repo"


def test_a_repository_with_no_commits_reads_no_commits(tmp_path: Path) -> None:
    repo = tmp_path / "empty"
    repo.mkdir()
    _git(repo, "init", "-q")
    block = _scan(repo)
    assert block["available"] is True
    assert block["history"]["changes_read"] is None and block["history"]["reason"] == "no_commits"


def test_a_shallow_clone_reads_history_as_not_measured(jira_repo: Path, tmp_path: Path) -> None:
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "2", jira_repo.as_uri(), str(shallow)],
                   check=True, capture_output=True)
    history = _scan(shallow)["history"]
    assert history["changes_read"] is None and history["reason"] == "shallow_clone"


def _sample(provider: str, changes: list[dict]) -> MergedSample:
    return MergedSample(provider, tuple(changes), None)  # type: ignore[arg-type]


def test_platform_counts_read_titles_and_head_branches_from_the_sample(jira_repo: Path) -> None:
    github = _sample("github", [
        {"title": "ABC-201 Ship it", "headRefName": "main-work", "author": {"login": "pat"}},
        {"title": "Small fix", "headRefName": "feature/abc-202-fix"},
        {"title": "Docs only", "headRefName": "docs"},
    ])
    platform = _scan(jira_repo, github)["platform"]
    assert platform == {"source": "platform", "changes_read": 3, "changes_with_key": 2, "capped": False,
                        "families": [{"family": "ABC", "changes": 2, "tracker": "jira"}]}
    gitlab = _sample("gitlab", [{"title": "Thing", "source_branch": "abc-1"},
                                {"title": "ABC-2 other", "source_branch": "x"}])
    assert _scan(jira_repo, gitlab)["platform"]["changes_with_key"] == 2


def test_an_unread_sample_reads_null_with_its_reason_code(jira_repo: Path) -> None:
    platform = _scan(jira_repo, {"available": False, "reason": "no_remote: no GitHub or GitLab remote"})
    assert platform["platform"]["changes_read"] is None
    assert platform["platform"]["reason"] == "no_remote"


def test_the_sample_reads_title_and_head_branch() -> None:
    assert {"title", "headRefName"} <= set(PR_FIELDS.split(","))


# -- privacy ---------------------------------------------------------------------------------


def test_no_subject_branch_or_author_reaches_the_block_or_counts_only(jira_repo: Path) -> None:
    sample = _sample("github", [{"title": "ABC-301 Secret launch plan", "headRefName": "abc-302-plan",
                                 "author": {"login": "pat-example"}},
                                {"title": "ABC-303 again", "headRefName": "zzz"}])
    block = _scan(jira_repo, sample)
    full = json.dumps(block)
    counts = json.dumps(counts_only_scans({"tracker_evidence": block}))
    texts = [*SUBJECTS, "feature/abc-103-retry-queue", "bugfix/ABC-104-timeouts", AUTHOR, EMAIL,
             "Secret launch plan", "abc-302-plan", "pat-example", "Tidy the readme"]
    for text in texts:
        assert text not in full and text not in counts, text
    assert "ABC" in full  # child 2 matches instruction files on the family
    assert "ABC" not in counts


def test_counts_only_keeps_every_count_and_token(jira_repo: Path) -> None:
    block = _scan(jira_repo)
    kept = counts_only_scans({"tracker_evidence": block})["tracker_evidence"]
    assert kept["available"] is True
    assert kept["trackers"] == [{"kind": "jira", "evidence": ["sdk"]}]
    for part in ("history", "platform"):
        want = {k: v for k, v in block[part].items() if k != "families"}
        got = {k: v for k, v in kept[part].items() if k != "families"}
        assert got == want, part
    assert kept["history"]["families"] == [{"changes": 4, "tracker": "jira"}]


# -- registry and headless -------------------------------------------------------------------


def test_registered_after_agent_building_and_the_sample() -> None:
    keys = [s.key for s in SCANS]
    spec = next(s for s in SCANS if s.key == "tracker_evidence")
    assert keys.index("agent_building") < keys.index("tracker_evidence")
    assert keys.index("merged_sample") < keys.index("tracker_evidence")
    assert not spec.network and "merged_sample" in spec.reads
    assert "tracker_evidence" in PLATFORM_SCANS


def test_headless_run_reports_offline_counts_and_null_platform_counts(jira_repo: Path) -> None:
    subprocess.run(["git", "-C", str(jira_repo), "remote", "add", "origin",
                    "https://github.com/someorg/svc.git"], check=True)
    block = collect(jira_repo, ["tracker_evidence"])["tracker_evidence"]
    assert block["history"]["changes_with_key"] == 4
    assert block["trackers"] == [{"kind": "jira", "evidence": ["sdk"]}]
    assert block["platform"]["changes_read"] is None
    assert block["platform"]["reason"] == "network"


def test_the_catalog_lists_offline_once_for_a_nested_network_reason() -> None:
    from lib.manifest import check_manifest as cm
    from lib.report.catalog import _reasons
    collector = next(c for c in cm.collectors(cm.core_manifest()) if c["id"] == "core.tracker_evidence")
    codes = [r["code"] for r in _reasons("tracker_evidence", collector, "registered")]
    assert codes.count("offline") == 1 and "network" in codes
