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


def pages(items: List[Dict[str, Any]], size: int = 1) -> str:
    """`gh api --paginate` output: one JSON array per page, concatenated."""
    return "\n".join(json.dumps(items[i:i + size]) for i in range(0, len(items), size)) or "[]"


class FakeGh:
    def __init__(self, issue: Optional[List[Dict[str, Any]]] = None,
                 threads: Optional[List[Dict[str, Any]]] = None,
                 reviews: Optional[List[Dict[str, Any]]] = None, fail_on: str = "") -> None:
        self.files = [{"filename": "src/app.py", "patch": PATCH}]
        self.issue = issue or []
        self.threads = threads or []
        self.reviews = reviews or []
        self.fail_on = fail_on
        self.writes: List[Tuple[List[str], Dict[str, Any]]] = []
        self.queries = 0
        self.head = HEAD

    def __call__(self, args: Sequence[str], payload: Optional[str]) -> str:
        if list(args) == ["repos/acme/widgets/pulls/7"]:
            return json.dumps({"head": {"sha": self.head}})
        if args[0] == "--paginate":
            for suffix, items in (("/files", self.files), ("/comments", self.issue), ("/reviews", self.reviews)):
                if args[1].endswith(suffix):
                    return pages(items)
            raise AssertionError(args)
        if args[0] == "graphql" and "resolveReviewThread" not in (payload or ""):
            # two threads per page, so more than two exercises the cursor
            after = json.loads(payload or "{}")["variables"]["after"]
            start = int(after or 0)
            nodes = {"nodes": self.threads[start:start + 2],
                     "pageInfo": {"hasNextPage": start + 2 < len(self.threads), "endCursor": str(start + 2)}}
            self.queries += 1
            return json.dumps({"data": {"repository": {"pullRequest": {"reviewThreads": nodes}}}})
        if self.fail_on and any(self.fail_on in a for a in args):
            raise SystemExit("gh api failed: " + self.fail_on)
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
    assert body.startswith(crp.SUMMARY_MARKER + "\n## Claude Code Review\n") and "Looks fine." in body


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
    summary = _summary(gh)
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
    assert "**Outcome**: APPROVE" in _summary(gh)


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
    assert gh.queries == 3, "five threads at two a page are three pages"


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


def _summary(gh: FakeGh) -> str:
    (body,) = [p["body"] for a, p in gh.writes if a[2].endswith("issues/7/comments") or "issues/comments" in a[2]]
    return str(body)


def test_the_commit_line_is_stamped_from_the_head_sha() -> None:
    gh = FakeGh()
    run(review(summary="## Claude Code Review\n\n**Commit**: `0000000` | **CI**: passing\n\nFine."), gh)
    body = _summary(gh)
    assert body.count("**Commit**") == 1 and "**Commit**: `%s`" % HEAD in body
    assert "0000000" not in body and "**CI**" not in body
    assert body.index("## Claude Code Review") < body.index("**Commit**") < body.index("Fine.")


def test_an_oversized_summary_is_cut_under_the_limit_with_a_marker() -> None:
    gh = FakeGh()
    far = [{"path": "src/far.py", "line": n, "body": "x" * 5000} for n in range(1, 40)]
    run(review(summary="## Claude Code Review\n\n" + "y" * 70000, comments=far), gh)
    body = _summary(gh)
    assert len(body) <= 65536 and body.rstrip().endswith(crp.TRUNCATED)
    assert body.startswith(crp.SUMMARY_MARKER) and "**Commit**: `%s`" % HEAD in body


def test_each_off_diff_finding_is_cut_with_a_marker() -> None:
    gh = FakeGh()
    run(review(comments=[{"path": "src/far.py", "line": 1, "body": "z" * 5000}]), gh)
    (line,) = [r for r in _summary(gh).splitlines() if r.startswith("- `src/far.py:1`")]
    assert line.endswith(crp.TRUNCATED) and len(line) < crp.MAX_CITED + 40


def test_writes_go_summary_then_review_then_resolutions() -> None:
    threads = [thread("T_job", "github-actions[bot]", "x\n" + crp.FINDING_MARKER)]
    gh = FakeGh(threads=threads)
    run(review("REQUEST_CHANGES", [{"path": "src/app.py", "line": 2, "body": "x"}], resolve=["T_job"]), gh)
    kinds = ["summary" if "comments" in a[2] else "review" if a[2].endswith("/reviews") else a[0] for a, _ in gh.writes]
    assert kinds == ["summary", "review", "graphql"]


def test_a_failed_review_post_leaves_the_summary_and_resolves_nothing() -> None:
    threads = [thread("T_job", "github-actions[bot]", "x\n" + crp.FINDING_MARKER)]
    gh = FakeGh(threads=threads, fail_on="/reviews")
    with pytest.raises(SystemExit):
        run(review("REQUEST_CHANGES", [{"path": "src/app.py", "line": 2, "body": "x"}], resolve=["T_job"]), gh)
    assert len(gh.writes) == 1 and "issues/7/comments" in gh.writes[0][0][2]


@pytest.mark.parametrize("event", ["APPROVE", "COMMENT"])
def test_a_non_blocking_review_dismisses_this_tokens_own_block(event: str) -> None:
    reviews = [{"id": 1, "user": OURS, "state": "CHANGES_REQUESTED", "body": "x " + crp.REVIEW_MARKER},
               {"id": 2, "user": OURS, "state": "COMMENTED", "body": crp.REVIEW_MARKER},
               {"id": 3, "user": OURS, "state": "CHANGES_REQUESTED", "body": "another workflow"},
               {"id": 4, "user": {"login": "claude[bot]"}, "state": "CHANGES_REQUESTED", "body": "pre-split block"},
               {"id": 5, "user": OURS, "state": "CHANGES_REQUESTED", "body": crp.REVIEW_MARKER},
               {"id": 6, "user": {"login": "claude[bot]"}, "state": "COMMENTED", "body": "x"},
               {"id": 7, "user": {"login": "mallory"}, "state": "CHANGES_REQUESTED", "body": crp.REVIEW_MARKER}]
    gh = FakeGh(reviews=reviews)
    out = run(review(event), gh)
    dismissals = [a[2] for a, _ in gh.writes if a[1] == "PUT"]
    assert dismissals == ["repos/acme/widgets/pulls/7/reviews/%d/dismissals" % n for n in (1, 4, 5)]
    assert out["dismissed"] == 3


def test_request_changes_dismisses_nothing() -> None:
    reviews = [{"id": 1, "user": OURS, "state": "CHANGES_REQUESTED", "body": crp.REVIEW_MARKER}]
    gh = FakeGh(reviews=reviews)
    run(review("REQUEST_CHANGES"), gh)
    assert not [a for a, _ in gh.writes if a[1] == "PUT"]


def test_the_posted_review_carries_the_review_marker() -> None:
    gh = FakeGh()
    run(review("REQUEST_CHANGES"), gh)
    (review_call,) = [p for a, p in gh.writes if a[2].endswith("/reviews")]
    assert crp.REVIEW_MARKER in review_call["body"]


def test_paginated_listings_are_read_to_the_end() -> None:
    gh = FakeGh(issue=[{"id": 1, "user": {"login": "someone"}, "body": "hi"},
                       {"id": 2, "user": OURS, "body": "doc-sync"},
                       {"id": 99, "user": OURS, "body": crp.SUMMARY_MARKER + "\nold"}])
    gh.files = [{"filename": "a.py", "patch": PATCH}, {"filename": "src/app.py", "patch": PATCH}]
    out = run(review("COMMENT", [{"path": "src/app.py", "line": 2, "body": "x"}]), gh)
    assert out["inline"] == 1, "a file on the second page is in the diff"
    assert any(a[2] == "repos/acme/widgets/issues/comments/99" for a, _ in gh.writes)


def test_main_refuses_a_review_file_that_is_not_json(tmp_path: Any) -> None:
    path = tmp_path / "review.json"
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(SystemExit, match="cannot read the review file"):
        crp.main(["--review", str(path), "--repo", REPO, "--pr", "7", "--head-sha", HEAD])


def test_a_review_of_an_older_head_writes_nothing() -> None:
    reviews = [{"id": 1, "user": OURS, "state": "CHANGES_REQUESTED", "body": crp.REVIEW_MARKER}]
    gh = FakeGh(issue=[{"id": 55, "user": OURS, "body": crp.SUMMARY_MARKER + "\ncurrent head"}], reviews=reviews)
    gh.head = "c" * 40
    with pytest.raises(SystemExit, match="older head"):
        run(review("APPROVE"), gh)
    assert gh.writes == []


@pytest.mark.parametrize("line", ["Commit: 0000000", "- **Commit:** `0000000`", "**commit** : 0000000",
                                  "  _Commit_: 0000000 | CI: passing"])
def test_any_commit_line_the_model_writes_is_dropped(line: str) -> None:
    gh = FakeGh()
    run(review(summary="## Claude Code Review\n\n%s\n\nFine." % line), gh)
    body = _summary(gh)
    assert "0000000" not in body and body.lower().count("commit") == 1
