"""Behavioural tests for skills/marathon/scripts/merge_gate.py (issue #1737).

Each test builds an invented repository in tmp_path: a bare `origin` with a
`main` branch and a PR head published at `refs/pull/<n>/head`, and a clone
that plays the integration checkout. `gh` is a stub that serves canned
answers and records every call, so nothing reaches GitHub and nothing real is
ever merged. The lint and regeneration commands are small Python scripts
committed to the fixture repository, so the tests run the same on Linux,
macOS and Windows.

The gate holds (exit 2) on a stale head, a conflict, a lint failure, a
regeneration diff, an open thread, a failing required check and closing
references that do not match the stated intent, and calls the merge endpoint
only when every step passes.
"""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "skills" / "marathon" / "scripts" / "merge_gate.py"

_spec = importlib.util.spec_from_file_location("merge_gate", SCRIPT)
assert _spec is not None and _spec.loader is not None
mg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mg)

PR = 7
OLD = "2026-01-01T10:00:00+00:00"
LATER = "2026-01-01T12:00:00+00:00"
GREEN_RUN_STARTED = "2026-01-01T11:00:00Z"

LINT = "import pathlib, sys\nsys.exit(1 if pathlib.Path('lint_fail').exists() else 0)\n"
REGEN = (
    "import pathlib\n"
    "src = pathlib.Path('source.txt').read_text()\n"
    "pathlib.Path('generated.txt').write_text(src.upper(), newline='\\n')\n"
)


def git(cwd: Path, *args: str, date: str = OLD) -> str:
    env = dict(os.environ, GIT_AUTHOR_DATE=date, GIT_COMMITTER_DATE=date)
    proc = subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True,
                          encoding="utf-8", errors="replace", check=True)
    return proc.stdout.strip()


def commit(cwd: Path, files: Dict[str, str], message: str, date: str = OLD) -> str:
    for name, text in files.items():
        (cwd / name).write_text(text, newline="\n")
    git(cwd, "add", "-A")
    git(cwd, "commit", "-q", "-m", message, date=date)
    return git(cwd, "rev-parse", "HEAD")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for key in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{key}_NAME", "Fixture")
        monkeypatch.setenv(f"GIT_{key}_EMAIL", "fixture@example.invalid")


class Fixture:
    """An origin, an integration clone and a PR head at refs/pull/<n>/head."""

    def __init__(self, root: Path) -> None:
        self.origin = root / "origin.git"
        self.work = root / "work"
        self.checkout = root / "checkout"
        git(root, "init", "-q", "--bare", "-b", "main", str(self.origin))
        git(root, "clone", "-q", str(self.origin), str(self.work))
        git(self.work, "checkout", "-q", "-b", "main")
        commit(self.work, {"lint.py": LINT, "regen.py": REGEN, "source.txt": "a\n",
                           "generated.txt": "A\n", "other.txt": "x\n"}, "base")
        git(self.work, "push", "-q", "origin", "main")
        git(root, "clone", "-q", str(self.origin), str(self.checkout))
        git(self.checkout, "remote", "set-url", "origin", str(self.origin))
        self.head = ""

    def pr(self, files: Dict[str, str]) -> str:
        git(self.work, "checkout", "-q", "-b", "feature", "main")
        self.head = commit(self.work, files, "feature")
        git(self.work, "push", "-q", "origin", f"HEAD:refs/pull/{PR}/head")
        git(self.work, "checkout", "-q", "main")
        return self.head

    def advance_main(self, files: Dict[str, str], date: str) -> None:
        commit(self.work, files, "main moves", date=date)
        git(self.work, "push", "-q", "origin", "main")


def ref(number: int, repo: str = "acme/widgets") -> Dict[str, Any]:
    owner, name = repo.split("/")
    return {"number": number, "url": f"https://github.com/{repo}/issues/{number}",
            "repository": {"name": name, "owner": {"login": owner}}}


class StubGh:
    """Canned `gh` answers; records every call. Never touches the network."""

    def __init__(self, head: str, **over: Any) -> None:
        self.calls: List[List[str]] = []
        self.pr = {"number": PR, "state": "OPEN", "title": "feat: Add a widget",
                   "headRefName": "feature", "headRefOid": head, "isCrossRepository": False,
                   "baseRefName": "main",
                   "closingIssuesReferences": [ref(12)],
                   "latestReviews": [{"state": "COMMENTED", "author": {"login": "claude"}}]}
        self.pr.update(over.pop("pr", {}))
        self.pr_later: Dict[str, Any] = over.pop("pr_later", {})
        self.views = 0
        self.reviews: List[Dict[str, Any]] = over.pop("reviews", [])
        self.suites: List[Dict[str, str]] = over.pop("suites", [{"created_at": GREEN_RUN_STARTED}])
        self.runs: Any = over.pop(
            "runs", [{"conclusion": "success", "status": "completed", "createdAt": GREEN_RUN_STARTED}])
        self.threads: List[Dict[str, Any]] = over.pop("threads", [{"isResolved": True}])
        self.checks: List[Dict[str, str]] = over.pop(
            "checks", [{"name": "tests", "bucket": "pass"}, {"name": "lint", "bucket": "skipping"}])
        self.merge_reply: Dict[str, Any] = over.pop("merge_reply", {"merged": True, "sha": "f" * 40})
        self.check_runs: List[Dict[str, Any]] = over.pop(
            "check_runs", [{"id": 1, "name": "claude-review", "status": "completed", "conclusion": "success"}])
        self.on_checks: Any = over.pop("on_checks", None)
        self.on_check_runs: Any = over.pop("on_check_runs", None)
        assert not over

    def __call__(self, args: List[str]) -> "mg.GhResult":
        self.calls.append(list(args))
        if args[:2] == ["pr", "view"]:
            self.views += 1
            return mg.GhResult(0, json.dumps(dict(self.pr, **self.pr_later) if self.views > 1 else self.pr))
        if args[:1] == ["api"] and any("/reviews" in a for a in args):
            return mg.GhResult(0, json.dumps([self.reviews]))
        if args[:1] == ["api"] and "/check-suites" in args[1]:
            return mg.GhResult(0, json.dumps({"check_suites": self.suites}))
        if args[:2] == ["run", "list"]:
            runs = self.runs
            if isinstance(runs, dict):
                runs = runs[args[args.index("--workflow") + 1]]
            return mg.GhResult(0, json.dumps(runs))
        if args[:2] == ["pr", "update-branch"]:
            return mg.GhResult(0, "")
        if args[:2] == ["api", "graphql"]:
            page = {"nodes": self.threads, "pageInfo": {"hasNextPage": False}}
            data = {"repository": {"pullRequest": {"reviewThreads": page}}}
            return mg.GhResult(0, json.dumps({"data": data}))
        if args[:2] == ["pr", "checks"]:
            if self.on_checks:
                self.on_checks()
            failing = any(c["bucket"] not in ("pass", "skipping") for c in self.checks)
            return mg.GhResult(1 if failing else 0, json.dumps(self.checks))
        if args[:1] == ["api"] and "/check-runs" in args[1]:
            if self.on_check_runs:
                self.on_check_runs(self)
            return mg.GhResult(0, json.dumps({"check_runs": self.check_runs}))
        if args[:2] == ["api", "-X"] and args[2] == "PUT":
            return mg.GhResult(0, json.dumps(self.merge_reply))
        if args[:2] == ["api", "-X"] and args[2] == "DELETE":
            return mg.GhResult(0, "")
        raise AssertionError(f"unexpected gh call: {args}")

    def merged(self) -> bool:
        return any(c[:3] == ["api", "-X", "PUT"] for c in self.calls)

    def deleted(self) -> bool:
        return any(c[:3] == ["api", "-X", "DELETE"] for c in self.calls)


def run_gate(fx: Fixture, gh: StubGh, *extra: str, closes: Optional[List[str]] = None) -> int:
    py = f'"{sys.executable}"'
    argv = [str(PR), "--repo", "acme/widgets", "--checkout", str(fx.checkout),
            "--lint-cmd", f"{py} lint.py", "--regen-cmd", f"{py} regen.py"]
    for n in (["12"] if closes is None else closes):
        argv += ["--closes", n]
    if not closes and closes is not None:
        argv.append("--no-closes")
    if "--review-check" not in extra:
        argv.append("--no-review-check")
    return int(mg.main([*argv, *extra], gh=gh))


@pytest.fixture
def fx(tmp_path: Path) -> Fixture:
    return Fixture(tmp_path)


def test_clean_pr_passes_and_merges_pinned_to_the_gated_head(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge", "--body", "Closes #12") == 0
    put = next(c for c in gh.calls if c[:3] == ["api", "-X", "PUT"])
    assert "repos/acme/widgets/pulls/7/merge" in put
    assert f"sha={head}" in put
    assert "commit_title=feat: Add a widget (#7)" in put
    assert gh.deleted()
    assert "MERGED #7" in capsys.readouterr().out


def test_without_merge_flag_the_gate_only_reports(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head)
    assert run_gate(fx, gh) == 0
    assert not gh.merged()
    assert "OK #7" in capsys.readouterr().out


def test_holds_when_main_changed_a_touched_file_after_the_green_run(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    fx.advance_main({"generated.txt": "A\n\n"}, date=LATER)
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert ["pr", "update-branch", "7", "--repo", "acme/widgets"] in gh.calls
    assert not gh.merged()
    out = capsys.readouterr().out
    assert "STALE #7" in out and "generated.txt" in out


def test_main_changing_an_untouched_file_is_still_fresh(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    fx.advance_main({"other.txt": "y\n"}, date=LATER)
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 0
    assert not any(c[:2] == ["pr", "update-branch"] for c in gh.calls)


def test_freshness_dates_from_the_earliest_of_several_test_workflows(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    # The same change the PR makes, so the merge stays clean and only freshness can hold.
    fx.advance_main({"source.txt": "b\n", "generated.txt": "B\n"}, date="2026-01-01T11:30:00+00:00")
    green = {"conclusion": "success", "status": "completed"}
    gh = StubGh(head, runs={"Tests": [dict(green, createdAt="2026-01-01T11:45:00Z")],
                            "Windows": [dict(green, createdAt=GREEN_RUN_STARTED)]})
    assert run_gate(fx, gh, "--merge", "--tests-workflow", "Tests", "--tests-workflow", "Windows") == 2
    assert not gh.merged()
    assert "STALE #7" in capsys.readouterr().out
    gh = StubGh(head, runs={"Tests": [dict(green, createdAt="2026-01-01T11:45:00Z")]})
    assert run_gate(fx, gh, "--tests-workflow", "Tests") == 0


def test_holds_without_a_green_test_run_on_the_head(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, runs=[{"conclusion": "failure", "status": "completed", "createdAt": GREEN_RUN_STARTED}])
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "no green" in capsys.readouterr().out


def test_holds_on_a_merge_conflict(fx: Fixture, capsys) -> None:
    head = fx.pr({"other.txt": "pr side\n"})
    fx.advance_main({"other.txt": "main side\n"}, date=OLD)
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    out = capsys.readouterr().out
    assert "CONFLICT" in out and "other.txt" in out


def test_holds_on_a_lint_failure(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n", "lint_fail": "1\n"})
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "lint failed" in capsys.readouterr().out


def test_holds_on_a_regen_diff(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n"})
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    out = capsys.readouterr().out
    assert "regen diff" in out and "generated.txt" in out


def test_holds_on_an_open_review_thread(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, threads=[{"isResolved": True}, {"isResolved": False}])
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "1 unresolved review thread" in capsys.readouterr().out


def test_holds_on_a_failing_required_check(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, checks=[{"name": "tests", "bucket": "fail"}, {"name": "lint", "bucket": "pass"}])
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "tests" in capsys.readouterr().out


def test_holds_on_a_pending_required_check(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, checks=[{"name": "tests", "bucket": "pending"}])
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()


def test_holds_when_no_required_check_is_reported(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, checks=[])
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()


def test_holds_when_closing_references_do_not_match(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"closingIssuesReferences": [ref(12), ref(13)]})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "#13" in capsys.readouterr().out


def test_a_part_of_pr_must_close_nothing(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge", closes=[]) == 2
    assert not gh.merged()
    gh = StubGh(head, pr={"closingIssuesReferences": []})
    assert run_gate(fx, gh, "--merge", closes=[]) == 0


def test_intent_for_closing_references_is_required(fx: Fixture) -> None:
    fx.pr({"source.txt": "b\n"})
    with pytest.raises(SystemExit):
        mg.main([str(PR), "--repo", "acme/widgets", "--checkout", str(fx.checkout),
                 "--no-review-check"], gh=StubGh(fx.head))


def test_intent_for_the_review_gate_is_required(fx: Fixture) -> None:
    fx.pr({"source.txt": "b\n"})
    base = [str(PR), "--repo", "acme/widgets", "--checkout", str(fx.checkout), "--closes", "12"]
    for extra in ([], ["--review-check", "claude-review"]):
        with pytest.raises(SystemExit):
            mg.main([*base, *extra], gh=StubGh(fx.head))


def test_holds_when_the_head_moved_since_github_reported_it(fx: Fixture, capsys) -> None:
    fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh("0" * 40)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "head moved" in capsys.readouterr().out


def test_holds_on_a_closed_pr(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"state": "MERGED"})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()


def test_a_refused_merge_keeps_the_branch(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, merge_reply={"message": "Head branch was modified"})
    assert run_gate(fx, gh, "--merge") == 3
    assert not gh.deleted()
    assert "NOT MERGED #7" in capsys.readouterr().out


def test_a_fork_head_branch_is_never_deleted(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"isCrossRepository": True})
    assert run_gate(fx, gh, "--merge", "--allow-fork") == 0
    assert gh.merged() and not gh.deleted()


def test_the_throwaway_worktree_is_removed_and_the_checkout_stays_clean(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n"})
    run_gate(fx, StubGh(head))
    assert git(fx.checkout, "status", "--porcelain") == ""
    assert len(git(fx.checkout, "worktree", "list").splitlines()) == 1


def test_a_second_gate_holds_while_one_is_running(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    lock = Path(git(fx.checkout, "rev-parse", "--absolute-git-dir")) / "merge-gate.lock"
    lock.write_text("12345\n")
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "another gate" in capsys.readouterr().out
    assert lock.exists()


def test_repository_defaults_to_the_origin_remote() -> None:
    assert mg.repo_from_url("git@github.com:acme/widgets.git") == "acme/widgets"
    assert mg.repo_from_url("https://github.com/acme/widgets") == "acme/widgets"
    assert mg.repo_from_url("/tmp/origin.git") is None


def test_holds_on_a_changes_requested_review(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"latestReviews": [{"state": "CHANGES_REQUESTED", "author": {"login": "claude"}}]})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "changes requested by claude" in capsys.readouterr().out


@pytest.fixture
def at(monkeypatch: pytest.MonkeyPatch):
    def set_now(stamp: str) -> None:
        monkeypatch.setattr(mg, "utcnow", lambda: mg.parse_time(stamp))
    return set_now


REVIEW = ("--review-check", "claude-review", "--review-wait", "20")


def test_holds_while_the_review_gate_runs_inside_its_wait(fx: Fixture, at, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    gh = StubGh(head, check_runs=[{"id": 1, "name": "claude-review", "status": "in_progress", "conclusion": None}])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 2
    assert not gh.merged()
    assert "claude-review" in capsys.readouterr().out


def test_holds_while_the_review_gate_has_no_run_yet(fx: Fixture, at) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    gh = StubGh(head, check_runs=[])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 2
    assert not gh.merged()


def test_a_green_or_skipped_review_gate_passes(fx: Fixture, at) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    for conclusion in ("success", "skipped"):
        gh = StubGh(head, check_runs=[{"id": 1, "name": "claude-review", "status": "completed", "conclusion": conclusion}])
        assert run_gate(fx, gh, "--merge", *REVIEW) == 0


def test_a_settled_red_or_expired_review_gate_merges_with_a_warning(fx: Fixture, at, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    gh = StubGh(head, check_runs=[{"id": 1, "name": "claude-review", "status": "completed", "conclusion": "failure"}])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 0
    assert "WARNING #7: claude-review" in capsys.readouterr().out
    at("2026-01-01T11:30:00Z")
    gh = StubGh(head, check_runs=[{"id": 1, "name": "claude-review", "status": "in_progress", "conclusion": None}])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 0
    out = capsys.readouterr().out
    assert "WARNING #7: claude-review" in out and head[:7] in out


def test_a_base_merge_after_the_green_run_is_stale_even_with_older_side_commits(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    git(fx.work, "checkout", "-q", "-b", "side", "main")
    commit(fx.work, {"source.txt": "b\n", "generated.txt": "B\n"}, "side change", date=OLD)
    git(fx.work, "checkout", "-q", "main")
    git(fx.work, "merge", "-q", "--no-ff", "-m", "merge side", "side", date=LATER)
    git(fx.work, "push", "-q", "origin", "main")
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "STALE #7" in capsys.readouterr().out


def test_holds_when_the_base_moves_during_the_gate(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, on_checks=lambda: fx.advance_main({"other.txt": "y\n"}, date=OLD))
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "base moved" in capsys.readouterr().out


def test_an_unexpected_gh_answer_is_a_hold_not_a_traceback(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, runs={"Tests": {"unexpected": "object"}})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "HOLD #7" in capsys.readouterr().out


def test_a_head_moved_hold_removes_the_fetched_ref(fx: Fixture) -> None:
    fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    assert run_gate(fx, StubGh("0" * 40)) == 2
    refs = subprocess.run(["git", "for-each-ref", "refs/merge-gate"], cwd=fx.checkout,
                          capture_output=True, encoding="utf-8", check=True).stdout
    assert refs == ""


def test_the_latest_review_gate_run_decides(fx: Fixture, at) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    gh = StubGh(head, check_runs=[
        {"id": 2, "name": "claude-review", "status": "in_progress", "conclusion": None},
        {"id": 1, "name": "claude-review", "status": "completed", "conclusion": "cancelled"}])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 2
    assert not gh.merged()


def test_the_review_wait_runs_from_the_push_not_the_green_run(fx: Fixture, at, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:25:00Z")
    gh = StubGh(head, runs=[{"conclusion": "success", "status": "completed", "createdAt": "2026-01-01T11:20:00Z"}],
                check_runs=[{"id": 1, "name": "claude-review", "status": "in_progress", "conclusion": None}])
    assert run_gate(fx, gh, "--merge", *REVIEW) == 0
    assert "WARNING #7: claude-review" in capsys.readouterr().out


def test_a_closing_reference_to_another_repository_is_a_hold(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"closingIssuesReferences": [ref(12, "acme/other")]})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "acme/other" in capsys.readouterr().out


def test_a_fork_pr_is_refused_without_allow_fork(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"isCrossRepository": True})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "fork" in capsys.readouterr().out


def test_a_head_pushed_during_the_gate_is_a_hold(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr_later={"headRefOid": "1" * 40})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "head moved" in capsys.readouterr().out


def test_a_review_posted_during_the_gate_is_read(fx: Fixture) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr_later={"latestReviews": [{"state": "CHANGES_REQUESTED", "author": {"login": "claude"}}]})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()


def test_a_changes_request_hidden_behind_a_later_comment_still_holds(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"reviewDecision": "CHANGES_REQUESTED"})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "changes requested" in capsys.readouterr().out


def test_a_negative_review_wait_is_refused(fx: Fixture) -> None:
    fx.pr({"source.txt": "b\n"})
    with pytest.raises(SystemExit):
        mg.main([str(PR), "--repo", "acme/widgets", "--checkout", str(fx.checkout), "--closes", "12",
                 "--review-check", "claude-review", "--review-wait", "-1"], gh=StubGh(fx.head))


def test_report_mode_never_updates_the_branch(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    fx.advance_main({"generated.txt": "A\n\n"}, date=LATER)
    gh = StubGh(head)
    assert run_gate(fx, gh) == 2
    assert not any(c[:2] == ["pr", "update-branch"] for c in gh.calls)
    assert "STALE #7" in capsys.readouterr().out


def test_a_touched_path_with_a_space_is_checked_for_freshness(fx: Fixture, capsys) -> None:
    head = fx.pr({"my notes.txt": "pr\n", "source.txt": "b\n", "generated.txt": "B\n"})
    fx.advance_main({"my notes.txt": "pr\n"}, date=LATER)
    gh = StubGh(head)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "my notes.txt" in capsys.readouterr().out


def test_a_changes_request_counts_without_a_review_rule(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    history = [{"id": 1, "state": "CHANGES_REQUESTED", "user": {"login": "claude"}},
               {"id": 2, "state": "COMMENTED", "user": {"login": "claude"}}]
    gh = StubGh(head, pr={"reviewDecision": None}, reviews=history)
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "changes requested by claude" in capsys.readouterr().out
    history.append({"id": 3, "state": "DISMISSED", "user": {"login": "claude"}})
    assert run_gate(fx, StubGh(head, pr={"reviewDecision": None}, reviews=history), "--merge") == 0


def test_holds_when_the_pr_targets_another_base(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"baseRefName": "release"})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "release" in capsys.readouterr().out


def test_holds_while_a_required_review_is_missing(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    gh = StubGh(head, pr={"reviewDecision": "REVIEW_REQUIRED"})
    assert run_gate(fx, gh, "--merge") == 2
    assert not gh.merged()
    assert "required review" in capsys.readouterr().out


def test_a_squash_message_that_closes_another_issue_is_a_hold(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    for body in ("then close #99", "Fixes: acme/widgets#99", "Resolved #12 and closes #99"):
        gh = StubGh(head)
        assert run_gate(fx, gh, "--merge", "--body", body) == 2
        assert not gh.merged()
        assert "#99" in capsys.readouterr().out
    assert run_gate(fx, StubGh(head), "--merge", "--body", "Closes #12\n\nSee #99.") == 0


def test_the_base_is_fetched_into_its_tracking_ref_whatever_the_refspec(fx: Fixture, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    git(fx.checkout, "config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
    fx.advance_main({"generated.txt": "A\n\n"}, date=LATER)
    assert run_gate(fx, StubGh(head), "--merge") == 2
    assert "STALE #7" in capsys.readouterr().out


def test_the_review_gate_run_is_asked_for_by_name(fx: Fixture, at) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")
    gh = StubGh(head)
    assert run_gate(fx, gh, *REVIEW) == 0
    assert any("check_name=claude-review" in a for c in gh.calls for a in c)


def test_a_thread_posted_as_the_review_gate_completes_is_seen(fx: Fixture, at, capsys) -> None:
    head = fx.pr({"source.txt": "b\n", "generated.txt": "B\n"})
    at("2026-01-01T11:10:00Z")

    def post_thread_and_review(gh: StubGh) -> None:
        # The reviewer posts, then its run completes: whatever is read after the run sees both.
        gh.threads = [{"isResolved": False}]

    gh = StubGh(head, on_check_runs=post_thread_and_review)
    assert run_gate(fx, gh, "--merge", *REVIEW) == 2
    assert not gh.merged()
    assert "unresolved review thread" in capsys.readouterr().out
