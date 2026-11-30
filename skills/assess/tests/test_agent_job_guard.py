"""A trusted-author guard on an agent job changes the hazard wording, not its count (#1753).

A job-level ``if:`` that lets only an OWNER, MEMBER or COLLABORATOR start the job is read as
``trusted_author_guard``; the job still counts in ``agent_job_write_access`` (maintainer
decision on #1753), the summary counts it again in ``agent_job_write_access_guarded`` and the
HAZARD line names it apart. Every fixture is invented.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

import pytest

import lib.scoring.level_tally as lt
from cumulative_gates_fixture import step3_signals
from lib.agents.agent_job_guard import trusted_author_guard
from lib.agents.agent_ops import scan_agent_ops
from lib.counts_only.content_free import counts_only
from lib.scoring.hazard_sources import hazard_where
from lib.scoring.headline import badge_lines

GUARD = "contains(fromJSON('[\"OWNER\",\"MEMBER\",\"COLLABORATOR\"]'), github.event.comment.author_association)"

COMMENT_JOB = """on:
  issue_comment:
    types: [created]
jobs:
  agent:
{if_line}    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: anthropics/claude-code-action@v1
        with:
          prompt: Do what the comment asks.
"""

OPENED_JOB = """on:
  issues:
    types: [opened]
jobs:
  triage:
    runs-on: ubuntu-latest
    permissions:
      issues: write
    steps:
      - run: claude -p "label this issue"
"""

GUARDED = ".github/workflows/guarded.yml"
UNGUARDED = ".github/workflows/unguarded.yml"
OPENED = ".github/workflows/opened.yml"


def _repo(git_repo, files: dict[str, str]) -> Path:
    repo, commit = git_repo
    for rel, text in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    commit("init")
    return repo


def _three(git_repo) -> Path:
    return _repo(git_repo, {GUARDED: COMMENT_JOB.format(if_line=f"    if: {GUARD}\n"),
                            UNGUARDED: COMMENT_JOB.format(if_line=""), OPENED: OPENED_JOB})


COMMENT = ["issue_comment"]


@pytest.mark.parametrize(("expr", "events"), [
    (GUARD, COMMENT),
    ("${{ " + GUARD + " }}", COMMENT),
    (GUARD, ["issue_comment", "workflow_dispatch"]),
    ("contains(fromJson('[\"OWNER\", \"MEMBER\"]'), github.event.issue.author_association)", ["issues"]),
    ("github.event.comment.author_association == 'OWNER' || github.event.comment.author_association == 'MEMBER'",
     COMMENT),
    ("'COLLABORATOR' == github.event.review.author_association", ["pull_request_review"]),
    ("github.event.pull_request.author_association == 'MEMBER'", ["pull_request_target"]),
    ("github.event.issue.pull_request && " + GUARD, COMMENT),
    ("(" + GUARD + ") && contains(github.event.comment.body, '@agent')", COMMENT),
    ("'" + GUARD.replace("'", "''") + "'", COMMENT),
    # expression property names are case-insensitive
    ("contains(fromJSON('[\"OWNER\"]'), GitHub.Event.Comment.Author_Association)", COMMENT),
    ("GitHub.Event.Comment.Author_Association == 'owner'", COMMENT),
])
def test_a_literal_trusted_allow_list_reads_guarded(expr: str, events: list[str]) -> None:
    assert trusted_author_guard(expr, events) is True


@pytest.mark.parametrize(("expr", "events"), [
    ("", COMMENT),
    (">-", COMMENT),
    (GUARD, None),
    (GUARD, ["workflow_dispatch"]),
    ("contains(fromJSON('[\"OWNER\",\"CONTRIBUTOR\"]'), github.event.comment.author_association)", COMMENT),
    ("contains(fromJSON('[]'), github.event.comment.author_association)", COMMENT),
    ("!" + GUARD, COMMENT),
    (GUARD + " || github.event_name == 'workflow_dispatch'", COMMENT),
    ("github.event.comment.author_association != 'NONE'", COMMENT),
    ("github.event.comment.author_association == 'OWNER' || github.actor == 'release-bot'", COMMENT),
    ("contains(fromJSON(vars.TRUSTED), github.event.comment.author_association)", COMMENT),
    ("contains(github.event.comment.body, '@agent')", COMMENT),
    ("contains(fromJSON('[\"OWNER\"]'), github.event.comment.user.login)", COMMENT),
    # the issue's or pull request's author, not the person who commented or reviewed
    ("contains(fromJSON('[\"OWNER\"]'), github.event.issue.author_association)", COMMENT),
    ("contains(fromJSON('[\"OWNER\"]'), github.event.issue.author_association)", ["issues", "issue_comment"]),
    ("github.event.pull_request.author_association == 'OWNER'", ["pull_request_review"]),
    ("github.event.issue.author_association == 'OWNER'", ["discussion"]),
    # under workflow_call github.event is the caller's payload, whatever its trigger
    ("github.event.issue.author_association == 'OWNER'", ["issues", "workflow_call"]),
    (GUARD, ["issue_comment", "workflow_call"]),
])
def test_anything_else_or_unparsed_reads_unguarded(expr: str, events: list[str] | None) -> None:
    assert trusted_author_guard(expr, events) is False


def test_a_guard_on_the_issue_author_of_a_comment_job_reads_unguarded(git_repo) -> None:
    issue_guard = GUARD.replace("comment.author_association", "issue.author_association")
    repo = _repo(git_repo, {GUARDED: COMMENT_JOB.format(if_line=f"    if: {issue_guard}\n")})
    (job,) = scan_agent_ops(repo)["agent_jobs"]
    assert job["trusted_author_guard"] is False


@pytest.mark.parametrize("if_line", [
    "    if: github.event.comment.author_association == 'OWNER'\n      || github.event_name == 'issue_comment'\n",
    f"    if: >-\n      {GUARD}\n",
])
def test_an_if_that_runs_onto_another_line_reads_unguarded(git_repo, if_line: str) -> None:
    (job,) = scan_agent_ops(_repo(git_repo, {GUARDED: COMMENT_JOB.format(if_line=if_line)}))["agent_jobs"]
    assert (job["scope"], job["trusted_author_guard"]) == ("write", False)


def test_a_guarded_job_still_counts_and_is_counted_apart(git_repo) -> None:
    block = scan_agent_ops(_three(git_repo))
    guards = {(j["path"], j["job"]): j["trusted_author_guard"] for j in block["agent_jobs"]}
    assert guards == {(GUARDED, "agent"): True, (UNGUARDED, "agent"): False, (OPENED, "triage"): False}
    summary = block["summary"]
    assert summary["agent_job_write_access"] == 3
    assert summary["agent_job_write_access_guarded"] == 1


def test_a_guard_on_the_caller_reaches_the_called_agent_job(git_repo) -> None:
    called = """on:
  workflow_call:
jobs:
  run:
    runs-on: ubuntu-latest
    steps:
      - uses: anthropics/claude-code-action@v1
"""
    caller = f"""on:
  issue_comment:
jobs:
  call:
    if: {GUARD}
    permissions:
      contents: write
    uses: ./.github/workflows/called.yml
"""
    block = scan_agent_ops(_repo(git_repo, {".github/workflows/called.yml": called, GUARDED: caller}))
    (job,) = block["agent_jobs"]
    assert (job["scope"], job["trusted_author_guard"]) == ("write", True)
    assert block["summary"]["agent_job_write_access_guarded"] == 1


def test_a_called_jobs_guard_is_read_against_its_callers_events(git_repo) -> None:
    issue_guard = GUARD.replace("comment.author_association", "issue.author_association")
    called = f"""on:
  issues:
  workflow_call:
jobs:
  run:
    if: {issue_guard}
    runs-on: ubuntu-latest
    permissions:
      contents: write
    steps:
      - uses: anthropics/claude-code-action@v1
"""
    caller = """on:
  issue_comment:
jobs:
  call:
    permissions:
      contents: write
    uses: ./.github/workflows/called.yml
"""
    block = scan_agent_ops(_repo(git_repo, {".github/workflows/called.yml": called, UNGUARDED: caller}))
    assert [(j["scope"], j["trusted_author_guard"]) for j in block["agent_jobs"]] == [("write", False)]
    assert block["summary"]["agent_job_write_access_guarded"] == 0


def test_the_guarded_count_is_null_beside_a_null_hazard(git_repo) -> None:
    summary = scan_agent_ops(_repo(git_repo, {"README.md": "no agents\n"}))["summary"]
    assert summary["agent_job_write_access_guarded"] is None
    assert summary["agent_job_write_access_guarded_reason"] == summary["agent_job_write_access_reason"]


def test_counts_only_keeps_the_guard_and_the_count(git_repo) -> None:
    out = counts_only({"agent_ops": scan_agent_ops(_three(git_repo))})["agent_ops"]
    assert sorted(j["trusted_author_guard"] for j in out["agent_jobs"]) == [False, False, True]
    assert out["summary"]["agent_job_write_access_guarded"] == 1


def test_the_hazard_line_names_the_guarded_job_apart(git_repo) -> None:
    block: Any = scan_agent_ops(_three(git_repo))
    where = hazard_where("agent-job-write-access.1", {"agent_ops": block})
    assert where == (f"{OPENED} job triage (write scopes: issues); {UNGUARDED} job agent "
                     "(write scopes: contents) and 1 more")
    guarded_only = {**block, "agent_jobs": [j for j in block["agent_jobs"] if j["trusted_author_guard"]]}
    assert hazard_where("agent-job-write-access.1", {"agent_ops": guarded_only}) == (
        f"{GUARDED} job agent (write scopes: contents; trusted-author guard)")
    level = lt.level_result(lt.default_model(), {**step3_signals(), "agent_ops": guarded_only})
    (line,) = [ln for ln in badge_lines(level) if ln.startswith("HAZARD: agent-job-write-access.1")]
    assert "trusted-author guard" in line


def test_the_hazard_why_never_says_nothing_stands_between_for_a_guarded_job() -> None:
    manifest = Path(__file__).resolve().parents[1] / "checks" / "core" / "agent_ops.toml"
    entries = tomllib.loads(manifest.read_text(encoding="utf-8"))["entries"]
    (row,) = [e for e in entries if e["id"] == "core.cond.agent-job-write-access.1.agent_job_write_access"]
    assert "nothing between the prompt and the write" not in row["why"]
    assert "trusted-author guard" in row["why"]
