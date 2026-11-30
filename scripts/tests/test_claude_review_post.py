"""scripts/claude_review_post.py: the no-model job that posts the AI review (issue #1796).

The posting job is the only code in `.github/workflows/claude-review.yml`
that holds a write token. It runs here against a recorded `gh api` with no
network. The review it applies was written by a model that read untrusted
text, so the tests pin what it refuses: an approval, a comment off the diff,
and a thread that is not the reviewer's own.
"""
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

import pytest

import claude_review_post as crp

HEAD = "b" * 40
REPO = "acme/widgets"
PATCH = "@@ -1,3 +1,4 @@\n line one\n-old\n+new\n+added\n line four\n"
OURS = {"login": "github-actions[bot]"}


def review(event: str = "COMMENT", comments: Optional[List[Dict[str, Any]]] = None,
           resolve: Optional[List[str]] = None, summary: str = "## Claude Code Review\n\nAll good.") -> Dict[str, Any]:
    return {"summary": summary, "event": event, "comments": comments or [], "resolve_threads": resolve or []}


def thread(tid: str, login: str, body: str, resolved: bool = False) -> Dict[str, Any]:
    return {"id": tid, "isResolved": resolved, "comments": {"nodes": [{"author": {"login": login}, "body": body}]}}


class FakeGh:
    def __init__(self, issue: Optional[List[Dict[str, Any]]] = None,
                 threads: Optional[List[Dict[str, Any]]] = None) -> None:
        self.files = [{"filename": "src/app.py", "patch": PATCH}]
        self.issue = issue or []
        self.threads = threads or []
        self.writes: List[Tuple[List[str], Dict[str, Any]]] = []

    def __call__(self, args: Sequence[str], payload: Optional[str]) -> str:
        if args[0] == "--paginate":
            if args[1].endswith("/files"):
                return json.dumps(self.files)
            if args[1].endswith("/comments"):
                return json.dumps(self.issue)
            raise AssertionError(args)
        if args[0] == "graphql" and "resolveReviewThread" not in (payload or ""):
            nodes = {"nodes": self.threads, "pageInfo": {"hasNextPage": False, "endCursor": None}}
            return json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": nodes}}}})
        self.writes.append((list(args), json.loads(payload or "{}")))
        return "{}"

    def calls(self, needle: str) -> List[Dict[str, Any]]:
        return [p for a, p in self.writes if any(needle in x for x in a) or needle in json.dumps(p)]


def run(r: Dict[str, Any], gh: FakeGh) -> crp.Outcome:
    return crp.post(r, REPO, 7, HEAD, run=gh)


def test_a_clean_review_creates_the_summary_and_no_review() -> None:
    gh = FakeGh()
    out = run(review(), gh)
    (args, body), = gh.writes
    assert args[:3] == ["--method", "POST", "repos/acme/widgets/issues/7/comments"]
    assert body["body"].startswith(crp.SUMMARY_MARKER + "\n## Claude Code Review")
    assert out["review_event"] is None


def test_the_summary_is_edited_in_place() -> None:
    gh = FakeGh(issue=[{"id": 55, "user": OURS, "body": crp.SUMMARY_MARKER + "\nold"}])
    run(review(), gh)
    (args, _), = gh.writes
    assert args[:3] == ["--method", "PATCH", "repos/acme/widgets/issues/comments/55"]


def test_another_authors_summary_is_never_edited() -> None:
    gh = FakeGh(issue=[{"id": 55, "user": {"login": "mallory"}, "body": crp.SUMMARY_MARKER + "\n## Claude Code Review"}])
    run(review(), gh)
    (args, _), = gh.writes
    assert args[1] == "POST"


def test_a_summary_without_the_heading_gets_one() -> None:
    gh = FakeGh()
    run(review(summary="Looks fine."), gh)
    body = gh.writes[0][1]["body"]
    assert "## Claude Code Review\n\nLooks fine." in body


def test_inline_comments_on_diff_lines_go_into_one_review() -> None:
    gh = FakeGh()
    comments = [{"path": "src/app.py", "line": 2, "body": "**MUST FIX**: x"},
                {"path": "src/app.py", "start_line": 2, "line": 3, "body": "**Suggestion**: y"}]
    out = run(review("REQUEST_CHANGES", comments), gh)
    (review_call,) = [p for a, p in gh.writes if a[2].endswith("/reviews")]
    assert review_call["event"] == "REQUEST_CHANGES" and review_call["commit_id"] == HEAD
    assert [c["line"] for c in review_call["comments"]] == [2, 3]
    assert review_call["comments"][1]["start_line"] == 2
    assert all(c["body"].endswith(crp.FINDING_MARKER) for c in review_call["comments"])
    assert out["inline"] == 2 and out["off_diff"] == 0


def test_a_comment_off_the_diff_moves_into_the_summary() -> None:
    gh = FakeGh()
    comments = [{"path": "src/app.py", "line": 40, "body": "**Note**: far away"},
                {"path": "docs/other.md", "line": 1, "body": "**Note**: unchanged file"}]
    out = run(review("COMMENT", comments), gh)
    assert not [a for a, _ in gh.writes if a[2].endswith("/reviews")]
    summary = gh.writes[-1][1]["body"]
    assert "`src/app.py:40`: **Note**: far away" in summary and "`docs/other.md:1`" in summary
    assert out["off_diff"] == 2


def test_a_range_that_leaves_the_diff_is_off_the_diff() -> None:
    gh = FakeGh()
    out = run(review("COMMENT", [{"path": "src/app.py", "start_line": 1, "line": 9, "body": "x"}]), gh)
    assert out["off_diff"] == 1


def test_the_job_token_never_approves() -> None:
    gh = FakeGh()
    out = run(review("APPROVE", [{"path": "src/app.py", "line": 2, "body": "nit"}]), gh)
    (review_call,) = [p for a, p in gh.writes if a[2].endswith("/reviews")]
    assert review_call["event"] == "COMMENT"
    assert out["review_event"] == "COMMENT"
    assert "**Outcome**: APPROVE" in gh.writes[-1][1]["body"]


def test_request_changes_with_no_inline_comment_still_posts_a_review() -> None:
    gh = FakeGh()
    run(review("REQUEST_CHANGES"), gh)
    (review_call,) = [p for a, p in gh.writes if a[2].endswith("/reviews")]
    assert review_call["event"] == "REQUEST_CHANGES" and "comments" not in review_call


def test_only_the_reviewers_own_open_threads_are_resolved() -> None:
    threads = [thread("T_app", "claude[bot]", "old app thread"),
               thread("T_job", "github-actions[bot]", "x\n" + crp.FINDING_MARKER),
               thread("T_docsync", "github-actions[bot]", "**Doc contradiction** <!-- doc-sync:finding:abc -->"),
               thread("T_rabbit", "coderabbitai[bot]", "nit"),
               thread("T_done", "claude[bot]", "x", resolved=True)]
    gh = FakeGh(threads=threads)
    out = run(review(resolve=["T_app", "T_job", "T_docsync", "T_rabbit", "T_done", "T_unknown"]), gh)
    resolved = [p for a, p in gh.writes if a[0] == "graphql"]
    assert [p["variables"]["id"] for p in resolved] == ["T_app", "T_job"]
    assert out["resolved"] == 2 and out["refused"] == ["T_docsync", "T_rabbit", "T_done", "T_unknown"]


@pytest.mark.parametrize("bad", [
    {"summary": "", "event": "COMMENT", "comments": [], "resolve_threads": []},
    {"summary": "x", "event": "MERGE", "comments": [], "resolve_threads": []},
    {"summary": "x", "event": "COMMENT", "comments": [{"path": "a", "line": 0, "body": "b"}], "resolve_threads": []},
    {"summary": "x", "event": "COMMENT", "comments": [], "resolve_threads": [3]},
    {"summary": "x", "event": "COMMENT", "comments": []},
])
def test_a_malformed_review_is_refused_before_any_write(bad: Dict[str, Any]) -> None:
    gh = FakeGh()
    with pytest.raises(SystemExit):
        run(bad, gh)
    assert gh.writes == []


def test_main_rejects_a_short_head_sha(tmp_path: Any) -> None:
    path = tmp_path / "review.json"
    path.write_text(json.dumps(review()), encoding="utf-8")
    with pytest.raises(SystemExit):
        crp.main(["--review", str(path), "--repo", REPO, "--pr", "7", "--head-sha", "abc"])


def test_main_posts_through_gh(tmp_path: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    path = tmp_path / "review.json"
    path.write_text(json.dumps(review()), encoding="utf-8")
    gh = FakeGh()
    monkeypatch.setattr(crp, "gh", gh)
    assert crp.main(["--review", str(path), "--repo", REPO, "--pr", "7", "--head-sha", HEAD]) == 0
    assert "claude-review post" in capsys.readouterr().out
    assert len(gh.writes) == 1


def test_diff_lines_reads_added_and_context_lines() -> None:
    assert crp.diff_lines(PATCH) == {1, 2, 3, 4}


def test_a_one_line_range_posts_as_a_plain_line() -> None:
    gh = FakeGh()
    run(review("COMMENT", [{"path": "src/app.py", "start_line": 2, "line": 2, "body": "x"}]), gh)
    (review_call,) = [p for a, p in gh.writes if a[2].endswith("/reviews")]
    assert "start_line" not in review_call["comments"][0]
