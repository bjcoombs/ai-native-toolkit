"""Each HAZARD line names where its hazard was found (#1790).

A met hazard's entry in the level result carries ``where``, worded from that hazard's own block
(``lib/scoring/hazard_sources.py``), and the headline's HAZARD line names it. Counts-only output
drops it. Every fixture is invented: workflow, job and file names exist only here.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import lib.scoring.level_tally as lt
from cumulative_gates_fixture import step3_signals
from lib.ci.ci_hazards import scan_ci_hazards
from lib.counts_only.content_free import counts_only
from lib.scoring.hazard_sources import hazard_where
from lib.scoring.headline import badge_lines

REVIEW = ".github/workflows/review-bot.yml"


def _job(path: str, job: str, scopes: list[str], split: bool = False) -> dict[str, Any]:
    return {"path": path, "job": job, "scope": "write", "write_scopes": scopes, "split": split, "spend_cap": False}


def _agent_ops(jobs: list[dict[str, Any]], **summary: Any) -> dict[str, Any]:
    exposed = sum(not j["split"] for j in jobs)
    return {"available": True, "agent_jobs": jobs, "agent_instruction_rewrite_files": [],
            "summary": {"agent_job_write_access": exposed, **summary}}


def _level(**blocks: Any) -> lt.LevelResult:
    return lt.level_result(lt.default_model(), {**step3_signals(), **blocks})


def _hazard(level: lt.LevelResult, cid: str) -> dict[str, Any]:
    return next(dict(h) for h in level.get("hazards", []) if h["id"] == cid)


def test_a_write_scoped_agent_job_is_named_on_its_hazard_line() -> None:
    level = _level(agent_ops=_agent_ops([_job(REVIEW, "review", ["issues", "pull-requests"])]))
    hazard = _hazard(level, "agent-job-write-access.1")
    assert hazard["where"] == f"{REVIEW} job review (write scopes: issues, pull-requests)"
    (line,) = [ln for ln in badge_lines(level) if ln.startswith("HAZARD: agent-job-write-access.1")]
    assert line.startswith(f"HAZARD: agent-job-write-access.1 (found in {REVIEW} job review "
                           "(write scopes: issues, pull-requests)). Fix: ")


def test_a_split_or_read_only_job_is_not_named() -> None:
    jobs = [_job(REVIEW, "review", ["contents"]), _job(".github/workflows/triage.yml", "triage", ["issues"], split=True),
            {**_job(".github/workflows/read.yml", "read", []), "scope": "read_only"}]
    assert hazard_where("agent-job-write-access.1", {"agent_ops": _agent_ops(jobs)}) == (
        f"{REVIEW} job review (write scopes: contents)")


def test_the_named_sources_are_capped_with_a_count_of_the_rest() -> None:
    jobs = [_job(f".github/workflows/agent-{n}.yml", "run", ["contents"]) for n in range(5)]
    assert hazard_where("agent-job-write-access.1", {"agent_ops": _agent_ops(jobs)}) == (
        ".github/workflows/agent-0.yml job run (write scopes: contents); "
        ".github/workflows/agent-1.yml job run (write scopes: contents) and 3 more")


def test_a_job_outside_every_job_names_its_file_only() -> None:
    assert hazard_where("agent-job-write-access.1", {"agent_ops": _agent_ops([_job(REVIEW, "", ["write-all"])])}) == (
        f"{REVIEW} (write scopes: write-all)")


def test_the_instruction_rewrite_hazard_names_its_workflow_files() -> None:
    block = {**_agent_ops([]), "agent_instruction_rewrite_files": [REVIEW]}
    assert hazard_where("agent-rewrites-instructions.1", {"agent_ops": block}) == REVIEW


def test_the_ci_hazards_name_their_own_files() -> None:
    block = {"skip_label_files": [".github/workflows/checks.yml"], "test_failure_files": ["Jenkinsfile"],
             "unchecked_instruction_files": ["AGENTS.md"]}
    assert hazard_where("ci-skip-label.1", {"ci_hazards": block}) == ".github/workflows/checks.yml"
    assert hazard_where("ci-test-failures-ignored.1", {"ci_hazards": block}) == "Jenkinsfile"
    assert hazard_where("ci-instructions-unchecked.1", {"ci_hazards": block}) == "AGENTS.md"


def test_no_located_source_leaves_the_line_as_it_was() -> None:
    assert hazard_where("agent-job-write-access.1", {"agent_ops": {"summary": {"agent_job_write_access": 1}}}) == ""
    assert hazard_where("agent-job-write-access.1", {}) == ""
    assert hazard_where("unknown-row.1", {"agent_ops": _agent_ops([_job(REVIEW, "review", ["issues"])])}) == ""
    level = _level(agent_ops={"available": True, "summary": {"agent_job_write_access": 1}})
    assert "where" not in _hazard(level, "agent-job-write-access.1")
    (line,) = [ln for ln in badge_lines(level) if ln.startswith("HAZARD: agent-job-write-access.1")]
    assert line.startswith("HAZARD: agent-job-write-access.1. Fix: ")


def test_a_gate_hazard_names_its_source_before_the_gate(tmp_path: Path) -> None:
    level = _level(ci_hazards={"available": True, "skip_labels": 1, "test_failures_ignored": 0, "instructions_unchecked": 0,
                               "skip_label_files": [".github/workflows/checks.yml"]})
    (line,) = [ln for ln in badge_lines(level) if ln.startswith("HAZARD: ci-skip-label.1")]
    assert line.startswith("HAZARD: ci-skip-label.1 (found in .github/workflows/checks.yml) undermines the ")


def test_counts_only_keeps_no_path() -> None:
    level = _level(agent_ops=_agent_ops([_job(REVIEW, "review", ["issues"])]))
    kept = counts_only({"level": level})["level"]["hazards"]
    assert kept == [{"id": "agent-job-write-access.1"}]
    assert REVIEW not in repr(counts_only({"level": level}))


def _write(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


SKIPPED = """name: checks
on:
  pull_request:
jobs:
  test:
    if: ${{ !contains(github.event.pull_request.labels.*.name, 'skip-ci') }}
    runs-on: ubuntu-latest
    steps:
      - run: mvn test
"""


def test_the_ci_scan_keeps_each_hazards_files_apart(tmp_path: Path) -> None:
    repo = _write(tmp_path, {".github/workflows/checks.yml": SKIPPED,
                             "Jenkinsfile": "sh 'mvn -Dmaven.test.failure.ignore=true test'\n"})
    block = scan_ci_hazards(repo)
    assert block["skip_label_files"] == [".github/workflows/checks.yml"]
    assert block["test_failure_files"] == ["Jenkinsfile"]
    assert block["ci_hazard_files"] == [".github/workflows/checks.yml", "Jenkinsfile"]
