"""The behaviour block never measures the tool's own ``.assess/`` outputs (#1783).

A repository that commits its ``.assess/`` directory beside code would
otherwise feed every run's own artifacts into co-change pairs, containment and
the static-vs-history disagreement rows, so each committed run adds coupling
evidence about itself. The fixtures are invented git histories.
"""
from __future__ import annotations

import json
from pathlib import Path

import lib.keyhole.keyhole_signals as ks
from lib.run.run_scope import Scope

_NO_DEAD_CODE = {"available": False, "candidate_count": 0, "candidates": [], "tools": []}
_NO_OBSERVABILITY = {"rung": None, "reachable": {"present": False}}
_EMPTY_STATS = {"ccn": {}, "files_scored": 0, "top_complex": [], "top_hotspots": [], "top_large": []}
_STRUCTURE = {"available": True, "modularity_q": 0.6, "front_door_ratio": 0.95}


def _write(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _commit_runs_beside_code(repo: Path, commit, prefix: str = "") -> None:
    """Four commits that each touch code and the committed ``.assess/`` outputs."""
    for i in range(4):
        _write(repo, f"{prefix}app/core.py", f"x = {i}\n")
        _write(repo, f"{prefix}lib/util.py", f"y = {i}\n")
        _write(repo, f"{prefix}.assess/hotspots/run.json", f'{{"run": {i}}}\n')
        _write(repo, f"{prefix}.assess/report.md", f"run {i}\n")
        commit(f"change {i}")


def _behaviour(repo: Path, scope: Scope | None = None) -> dict:
    result = ks.integrate(
        repo_root=repo,
        complexity_stats=_EMPTY_STATS,
        doc_staleness={"available": False, "docs": []},
        dead_code=_NO_DEAD_CODE,
        observability=_NO_OBSERVABILITY,
        structure=_STRUCTURE,
        scope=scope,
    )
    return result["behaviour"]


def test_a_whole_repo_run_carries_no_assess_path_in_the_behaviour_block(git_repo) -> None:
    repo, commit = git_repo
    _commit_runs_beside_code(repo, commit)

    behaviour = _behaviour(repo)

    assert behaviour["available"] is True
    assert behaviour["change_coupling_pairs"], "the code files still co-change"
    assert ".assess" not in json.dumps(behaviour)


def test_a_scoped_run_carries_no_assess_path_in_the_behaviour_block(git_repo) -> None:
    repo, commit = git_repo
    _commit_runs_beside_code(repo, commit, prefix="svc/")

    behaviour = _behaviour(repo, scope=Scope.of(repo, Path("svc")))

    assert behaviour["available"] is True
    assert behaviour["change_coupling_pairs"], "the scoped code files still co-change"
    assert ".assess" not in json.dumps(behaviour)


def test_passed_in_commit_sets_drop_assess_paths_and_keep_the_commit_count() -> None:
    commit_sets = [
        {Path("app/core.py"), Path(".assess/hotspots/run.json")},
        {Path(".assess/report.md")},
        {Path("svc/.assess/run-context.json"), Path("svc/a.py")},
        {Path("docs/assessment.md")},
    ]

    prepared, _ = ks._prepare_commit_sets(
        Path("/nonexistent"), None, commit_sets, ks.RenameMap({}, complete=True), None,
    )

    assert prepared == [
        {Path("app/core.py")}, set(), {Path("svc/a.py")}, {Path("docs/assessment.md")},
    ]
