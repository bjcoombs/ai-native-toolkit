"""`/issues <number>` picks one single-item mode for one issue (#1714).

`skills/issues/scripts/single_item.py` reads the issue and its pull requests
through `gh` and prints the mode: cleanup when a PR has merged, review when a
PR is open, implement otherwise, or stop for an issue that is not a work unit.
Every test replays invented `gh` output for issue 1234 of `acme/widgets`, so
no test touches the network.
"""
import importlib.util
import json
import re
import shlex
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "skills" / "issues" / "scripts" / "single_item.py"
SCRIPT_LINE = 'python3 "<skill-dir>/scripts/single_item.py"'
REFERENCE = REPO / "skills" / "issues" / "references" / "single-item.md"
SKILL = REPO / "skills" / "issues" / "SKILL.md"
FIXTURE_REPO = "acme/widgets"

_spec = importlib.util.spec_from_file_location("single_item", SCRIPT)
assert _spec and _spec.loader
si = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(si)


def _pr(number: int, state: str, branch: str) -> Dict[str, Any]:
    merged = "2026-11-20T10:00:00Z" if state == "MERGED" else None
    return {"number": number, "state": state, "headRefName": branch, "mergedAt": merged}


def _ref(number: int, owner: str = "acme", name: str = "widgets") -> Dict[str, Any]:
    return {"number": number, "repository": {"name": name, "owner": {"login": owner}}}


class FakeGh:
    """Serves invented `gh` output and records every call."""

    def __init__(
        self,
        prs: Sequence[Dict[str, Any]] = (),
        state: str = "OPEN",
        title: str = "Widgets: add a dry-run flag",
        sub_issues: int = 0,
        closed_by: Sequence[int] = (),
        linked: Optional[Dict[int, Dict[str, Any]]] = None,
        foreign: Sequence[Dict[str, Any]] = (),
    ) -> None:
        self.prs = list(prs)
        self.issue = {
            "number": 1234,
            "title": title,
            "state": state,
            "subIssuesSummary": {"total": sub_issues, "completed": 0, "percentCompleted": 0},
            "closedByPullRequestsReferences": [_ref(n) for n in closed_by] + list(foreign),
        }
        self.linked = linked or {}
        self.calls: List[List[str]] = []

    def __call__(self, args: Sequence[str]) -> str:
        self.calls.append(list(args))
        if args[:2] == ["issue", "view"]:
            return json.dumps(self.issue)
        if args[:2] == ["pr", "list"]:
            return json.dumps(self.prs)
        if args[:2] == ["pr", "view"]:
            return json.dumps(self.linked[int(args[2])])
        raise AssertionError(f"unexpected gh call: {args}")


def _resolve(gh: FakeGh) -> Dict[str, Any]:
    return dict(si.resolve(FIXTURE_REPO, 1234, gh))


def test_merged_pr_selects_cleanup() -> None:
    gh = FakeGh(prs=[_pr(88, "MERGED", "issue-1234--dry-run")], state="CLOSED")
    out = _resolve(gh)
    assert out["mode"] == "cleanup"
    assert out["pr"] == 88
    assert out["branch"] == "issue-1234--dry-run"
    assert out["worktree"] == "worktree/issues/1234--dry-run"


def test_open_pr_selects_review() -> None:
    gh = FakeGh(prs=[_pr(90, "OPEN", "issue-1234--dry-run")])
    out = _resolve(gh)
    assert out["mode"] == "review"
    assert out["pr"] == 90
    assert out["worktree"] == "worktree/issues/1234--dry-run"


def test_no_pr_selects_implement_with_a_branch_from_the_title() -> None:
    gh = FakeGh(prs=[_pr(70, "MERGED", "issue-12345--other"), _pr(71, "OPEN", "issue-123--other")])
    out = _resolve(gh)
    assert out["mode"] == "implement"
    assert out["pr"] is None
    assert out["branch"] == "issue-1234--widgets-add-a-dry-run-flag"
    assert out["worktree"] == "worktree/issues/1234--widgets-add-a-dry-run-flag"


def test_an_open_follow_up_wins_over_a_merged_pr() -> None:
    gh = FakeGh(prs=[_pr(88, "MERGED", "issue-1234--dry-run"), _pr(95, "OPEN", "issue-1234--dry-run-docs")])
    out = _resolve(gh)
    assert out["mode"] == "review"
    assert out["pr"] == 95


def test_a_closed_unmerged_pr_does_not_count() -> None:
    gh = FakeGh(prs=[_pr(60, "CLOSED", "issue-1234--abandoned")])
    assert _resolve(gh)["mode"] == "implement"


def test_a_pr_on_a_combined_branch_is_found_through_its_closing_reference() -> None:
    gh = FakeGh(closed_by=[77], linked={77: _pr(77, "MERGED", "issue-1200--combined")}, state="CLOSED")
    out = _resolve(gh)
    assert out["mode"] == "cleanup"
    assert out["pr"] == 77
    assert out["worktree"] == "worktree/issues/1200--combined"


def test_a_decomposed_parent_stops() -> None:
    gh = FakeGh(sub_issues=3)
    out = _resolve(gh)
    assert out["mode"] == "stop"
    assert "parent" in out["reason"]


def test_a_closed_issue_with_no_merged_pr_stops() -> None:
    gh = FakeGh(state="CLOSED")
    out = _resolve(gh)
    assert out["mode"] == "stop"
    assert "closed" in out["reason"]


def test_every_gh_call_only_reads() -> None:
    gh = FakeGh(closed_by=[77], linked={77: _pr(77, "OPEN", "issue-1234--x")})
    _resolve(gh)
    assert gh.calls
    for call in gh.calls:
        assert call[:2] in (["issue", "view"], ["pr", "list"], ["pr", "view"]), call
        assert "--repo" in call and FIXTURE_REPO in call


@pytest.mark.parametrize("bad", [["abc"], ["0"], ["-5"], []])
def test_main_refuses_a_non_number(bad: List[str], capsys: pytest.CaptureFixture[str]) -> None:
    assert si.main(["--repo", FIXTURE_REPO, *bad], runner=FakeGh()) == 2


def _reference() -> str:
    return REFERENCE.read_text(encoding="utf-8")


def _command() -> List[str]:
    lines = [ln for ln in _reference().splitlines() if ln.startswith(SCRIPT_LINE)]
    assert len(lines) == 1, "the reference runs single_item.py on exactly one line"
    return shlex.split(lines[0].split("#", 1)[0])


@pytest.mark.parametrize(
    "prs,state,mode",
    [
        ([_pr(88, "MERGED", "issue-1234--dry-run")], "CLOSED", "cleanup"),
        ([_pr(90, "OPEN", "issue-1234--dry-run")], "OPEN", "review"),
        ([], "OPEN", "implement"),
    ],
)
def test_issues_1234_runs_each_mode_through_the_reference_command(
    prs: List[Dict[str, Any]], state: str, mode: str, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = _command()
    assert argv[0] == "python3"
    values = {"$ORG/$REPO": FIXTURE_REPO, "<N>": "1234"}
    args = [values.get(a, a) for a in argv[2:]]
    assert si.main(args, runner=FakeGh(prs=prs, state=state)) == 0
    assert json.loads(capsys.readouterr().out)["mode"] == mode


def test_reference_has_a_section_per_mode() -> None:
    headings = re.findall(r"^## (.+)$", _reference(), re.MULTILINE)
    for mode in ("Cleanup", "Review", "Implement", "Stop"):
        assert any(h.startswith(mode) for h in headings), f"no `## {mode}` section"


def test_review_and_implement_drive_the_pr_through_pr_review_merge() -> None:
    text = _reference()
    assert "pr-review-merge" in text.split("## Review", 1)[1].split("\n## ", 1)[0]
    implement = text.split("## Implement", 1)[1].split("\n## ", 1)[0]
    assert "Closes #<N>" in implement
    assert "<!-- triage:clarified-scope -->" in implement


def test_skill_routes_a_bare_number_to_the_reference() -> None:
    routing = SKILL.read_text(encoding="utf-8").split("## Routing", 1)[1].split("\n## ", 1)[0]
    # The route comes before the label routing runs, and the script path is the
    # substituted ${CLAUDE_SKILL_DIR} token: a reference file is not substituted.
    first = routing.split("```bash", 1)[0]
    assert "references/single-item.md" in first
    assert "${CLAUDE_SKILL_DIR}/scripts/single_item.py" in first
    assert "CLAUDE_PLUGIN_ROOT" not in _reference() and "$ARGUMENTS" not in _reference()


def test_the_pr_lookup_searches_by_branch_rather_than_reading_a_recent_window() -> None:
    gh = FakeGh()
    _resolve(gh)
    listing = [c for c in gh.calls if c[:2] == ["pr", "list"]]
    assert listing and all("--search" in c for c in listing)
    assert all(c[c.index("--search") + 1] == "head:issue-1234--" for c in listing)


def test_a_closing_pr_from_another_repository_is_ignored() -> None:
    gh = FakeGh(foreign=[_ref(5, owner="other", name="fork")])
    assert _resolve(gh)["mode"] == "implement"
    assert not [c for c in gh.calls if c[:2] == ["pr", "view"]]


def test_a_hand_named_branch_gets_no_worktree_so_cleanup_touches_no_local_branch() -> None:
    gh = FakeGh(closed_by=[81], linked={81: _pr(81, "MERGED", "main")}, state="CLOSED")
    out = _resolve(gh)
    assert out["mode"] == "cleanup"
    assert out["branch"] == "main"
    assert out["worktree"] is None


def test_the_branch_search_reads_up_to_the_search_cap() -> None:
    gh = FakeGh()
    _resolve(gh)
    listing = [c for c in gh.calls if c[:2] == ["pr", "list"]][0]
    assert listing[listing.index("--limit") + 1] == "1000"


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    assert si.main(["--help"], runner=FakeGh()) == 0


def test_every_gh_call_in_the_reference_names_the_repository() -> None:
    calls = re.findall(r"`(gh [^`]+)`", _reference())
    assert calls
    for call in calls:
        assert '--repo "$ORG/$REPO"' in call, call


def test_the_reference_sets_the_repository_in_the_same_block_as_the_script() -> None:
    block = _reference().split("```bash", 1)[1].split("```", 1)[0]
    assert "ORG=" in block and "REPO=" in block


def test_cleanup_removes_a_branch_only_when_the_script_named_a_worktree() -> None:
    cleanup = _reference().split("## Cleanup", 1)[1].split("\n## ", 1)[0]
    assert "`worktree` is `null`" in cleanup
    # The fallback worktree Review creates for a null worktree is removed too.
    review = _reference().split("## Review", 1)[1].split("\n## ", 1)[0]
    assert "worktree/issues/<N>--review" in review
    assert "worktree/issues/<N>--review" in cleanup
