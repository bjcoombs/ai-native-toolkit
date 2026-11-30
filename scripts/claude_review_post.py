#!/usr/bin/env python3
"""Post the AI pull request review that the read-only model job wrote (issue #1796).

The `claude-review` job of `.github/workflows/claude-review.yml` runs this with
the only write token in the workflow and no model:

    claude_review_post.py --review review.json --repo OWNER/NAME --pr N --head-sha SHA

The review is the model's structured output (`.github/claude-review/review.schema.json`):
`summary`, `event`, `comments` and `resolve_threads`. The model read untrusted
text, so nothing in it is trusted beyond its shape:

- the summary goes into one comment, found by `SUMMARY_MARKER` among this
  token's own comments and edited in place, or created when none exists. The
  `**Commit**:` line is stamped here from the validated `--head-sha`, and any
  `Commit:` line the model wrote is dropped. Each off-diff finding is cut to `MAX_CITED`
  characters and the whole body to `MAX_BODY`, under GitHub's 65536-character
  limit, each cut marked with `TRUNCATED`;
- inline comments whose lines are all in the diff go into one review on the
  head commit, each tagged with `FINDING_MARKER`; a comment off the diff
  moves into the summary, so the review is never refused for it;
- `APPROVE` is posted as `COMMENT`: a job token does not approve, and the
  outcome the model chose is stated in the summary. A `COMMENT` with no
  inline comment posts no review, since the summary carries it. On `APPROVE`
  or `COMMENT`, this token's own earlier `CHANGES_REQUESTED` reviews (those
  carrying `REVIEW_MARKER`) and the reviewer's `claude[bot]` ones from before
  the split are dismissed, so a fixed finding stops blocking;
- a thread is resolved only when it is open on this pull request and is the
  reviewer's own: opened by `claude[bot]` (the reviewer before this split) or
  by this token with `FINDING_MARKER` in its first comment. Any other id the
  model names is refused and printed.

Before any write the pull request is read: when its head is no longer
`--head-sha` (a re-run of an old head), the script exits non-zero and writes
nothing, so it never overwrites the current head's summary or dismisses its
change request. Writes go in this order: the summary, the review, the dismissals, then the
thread resolutions, so a failure part-way leaves the summary posted and no
thread resolved on a review that was not posted. A malformed review, or a
review file that is not JSON, is refused before any write. Every call goes through
`gh api`. Stdlib only. Tests: `scripts/tests/test_claude_review_post.py`.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set, TypedDict

SUMMARY_MARKER = "<!-- claude-review:summary -->"
FINDING_MARKER = "<!-- claude-review:finding -->"
REVIEW_MARKER = "<!-- claude-review:review -->"
TRUNCATED = "... (truncated)"
MAX_BODY = 65000  # GitHub refuses a comment body over 65536 characters
MAX_CITED = 1000
COMMIT_LINE = re.compile(r"^[\W_]*Commit[\W_]*:.*$", re.MULTILINE | re.IGNORECASE)
HEADING = "## Claude Code Review"
# The login `github.token` posts as, and the app the reviewer posted as before #1796.
BOT = "github-actions[bot]"
LEGACY_BOT = "claude[bot]"
EVENTS = ("APPROVE", "COMMENT", "REQUEST_CHANGES")
HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")
Runner = Callable[[Sequence[str], Optional[str]], str]

THREADS_QUERY = """query($owner: String!, $name: String!, $pr: Int!, $after: String) {
  repository(owner: $owner, name: $name) { pullRequest(number: $pr) {
    reviewThreads(first: 100, after: $after) {
      nodes { id isResolved comments(first: 1) { nodes { author { login } body } } }
      pageInfo { hasNextPage endCursor }
    } } } }"""
RESOLVE = "mutation($id: ID!) { resolveReviewThread(input: {threadId: $id}) { thread { isResolved } } }"


class Comment(TypedDict, total=False):
    path: str
    line: int
    start_line: int
    body: str


class Review(TypedDict):
    summary: str
    event: str
    comments: List[Comment]
    resolve_threads: List[str]


class Outcome(TypedDict):
    review_event: Optional[str]
    inline: int
    off_diff: int
    resolved: int
    refused: List[str]
    dismissed: int


def gh(args: Sequence[str], payload: Optional[str] = None) -> str:
    done = subprocess.run(["gh", "api", *args], input=payload, capture_output=True,
                          encoding="utf-8", errors="replace", check=False)
    if done.returncode != 0:
        raise SystemExit("gh api %s failed: %s" % (" ".join(args[:3]), done.stderr.strip()))
    return done.stdout


def _pages(text: str) -> List[Any]:
    """`gh api --paginate` output: one JSON array per page, concatenated."""
    out: List[Any] = []
    decoder = json.JSONDecoder()
    i = 0
    while i < len(text):
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text):
            break
        value, i = decoder.raw_decode(text, i)
        out.extend(value if isinstance(value, list) else [value])
    return out


def diff_lines(patch: str) -> Set[int]:
    """The new-side lines a review comment can sit on: added and context lines."""
    lines: Set[int] = set()
    current = 0
    for row in patch.splitlines():
        m = HUNK_RE.match(row)
        if m:
            current = int(m.group(1))
            continue
        if row.startswith("-") or row.startswith("\\"):
            continue
        if current:
            lines.add(current)
            current += 1
    return lines


def _is_line(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def validate(raw: Any) -> Review:
    """The review, or SystemExit naming the first field out of shape."""
    if not isinstance(raw, dict):
        raise SystemExit("claude_review_post: the review is not a JSON object")
    if not isinstance(raw.get("summary"), str) or not raw["summary"].strip():
        raise SystemExit("claude_review_post: summary must be a non-empty string")
    if raw.get("event") not in EVENTS:
        raise SystemExit("claude_review_post: event must be one of %s" % ", ".join(EVENTS))
    comments = raw.get("comments")
    if not isinstance(comments, list):
        raise SystemExit("claude_review_post: comments must be a list")
    for c in comments:
        ok = (isinstance(c, dict) and isinstance(c.get("path"), str) and c["path"]
              and _is_line(c.get("line")) and isinstance(c.get("body"), str) and c["body"].strip()
              and ("start_line" not in c or (_is_line(c["start_line"]) and c["start_line"] <= c["line"])))
        if not ok:
            raise SystemExit("claude_review_post: a comment needs path, line >= 1, body and a start_line at or below line")
        if "start_line" in c and c["start_line"] == c["line"]:
            del c["start_line"]  # a one-line range is a plain line comment
    threads = raw.get("resolve_threads")
    if not isinstance(threads, list) or not all(isinstance(t, str) and t for t in threads):
        raise SystemExit("claude_review_post: resolve_threads must be a list of thread ids")
    return Review(summary=raw["summary"], event=raw["event"], comments=comments, resolve_threads=threads)


def _on_diff(c: Comment, files: Dict[str, Set[int]]) -> bool:
    lines = files.get(c["path"])
    if lines is None:
        return False
    first = c.get("start_line", c["line"])
    return all(n in lines for n in range(first, c["line"] + 1))


def _cut(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit - len(TRUNCATED)] + TRUNCATED


def _cite(c: Comment) -> str:
    where = c["path"].replace("`", "'")
    span = "%d-%d" % (c["start_line"], c["line"]) if "start_line" in c else str(c["line"])
    return "- `%s:%s`: %s" % (where, span, _cut(" ".join(c["body"].split()), MAX_CITED))


def summary_body(review: Review, off_diff: List[Comment], head_sha: str) -> str:
    """The summary comment: marker, heading, the stamped commit, the model's text, the outcome."""
    text = COMMIT_LINE.sub("", review["summary"]).strip()
    if text.startswith(HEADING):
        text = text[len(HEADING):].strip()
    rows = [SUMMARY_MARKER, HEADING, "", "**Commit**: `%s`" % head_sha, "", text,
            "", "**Outcome**: %s" % review["event"]]
    if off_diff:
        rows += ["", "### Findings not on a diff line", ""] + [_cite(c) for c in off_diff]
    return _cut("\n".join(rows), MAX_BODY) + "\n"


def _ours(item: Any) -> bool:
    user = item.get("user") if isinstance(item, dict) else None
    return isinstance(user, dict) and user.get("login") == BOT


def _own_open_threads(repo: str, pr: int, run: Runner) -> Set[str]:
    owner, name = repo.split("/", 1)
    own: Set[str] = set()
    after: Optional[str] = None
    while True:
        body = json.dumps({"query": THREADS_QUERY,
                           "variables": {"owner": owner, "name": name, "pr": pr, "after": after}})
        data = json.loads(run(["graphql", "--input", "-"], body))
        threads = data["data"]["repository"]["pullRequest"]["reviewThreads"]
        for t in threads["nodes"]:
            first = (t.get("comments") or {}).get("nodes") or [{}]
            login = ((first[0].get("author") or {}).get("login")) or ""
            mine = login == LEGACY_BOT or (login == BOT and FINDING_MARKER in str(first[0].get("body") or ""))
            if mine and not t.get("isResolved"):
                own.add(str(t["id"]))
        if not threads["pageInfo"]["hasNextPage"]:
            return own
        after = threads["pageInfo"]["endCursor"]


def _resolve(review: Review, repo: str, pr: int, run: Runner) -> tuple[int, List[str]]:
    if not review["resolve_threads"]:
        return 0, []
    own = _own_open_threads(repo, pr, run)
    resolved, refused = 0, []
    for tid in review["resolve_threads"]:
        if tid in own:
            run(["graphql", "--input", "-"], json.dumps({"query": RESOLVE, "variables": {"id": tid}}))
            resolved += 1
        else:
            refused.append(tid)
    return resolved, refused


def _post_review(review: Review, inline: List[Comment], pulls: str, head_sha: str, run: Runner) -> Optional[str]:
    event = "COMMENT" if review["event"] == "APPROVE" else review["event"]
    if event == "COMMENT" and not inline:
        return None
    request: Dict[str, Any] = {"commit_id": head_sha, "event": event,
                               "body": "See the Claude Code Review summary comment.\n\n" + REVIEW_MARKER}
    if inline:
        request["comments"] = [dict({k: v for k, v in c.items() if k != "body"}, side="RIGHT",
                                    body=c["body"].rstrip() + "\n\n" + FINDING_MARKER) for c in inline]
    run(["--method", "POST", pulls + "/reviews", "--input", "-"], json.dumps(request))
    return event


def _dismiss(review: Review, pulls: str, run: Runner) -> int:
    """Dismiss this token's own earlier blocking reviews once the model no longer blocks."""
    if review["event"] == "REQUEST_CHANGES":
        return 0
    dismissed = 0
    for item in _pages(run(["--paginate", pulls + "/reviews"], None)):
        user = item.get("user") if isinstance(item, dict) else None
        legacy = isinstance(user, dict) and user.get("login") == LEGACY_BOT
        if item.get("state") == "CHANGES_REQUESTED" and (
                legacy or (_ours(item) and REVIEW_MARKER in str(item.get("body") or ""))):
            run(["--method", "PUT", "%s/reviews/%s/dismissals" % (pulls, item["id"]), "--input", "-"],
                json.dumps({"message": "Superseded: the latest Claude Code Review no longer requests changes.",
                            "event": "DISMISS"}))
            dismissed += 1
    return dismissed


def _upsert_summary(body: str, repo: str, issue: str, run: Runner) -> None:
    existing = None
    for item in _pages(run(["--paginate", issue + "/comments"], None)):
        if _ours(item) and SUMMARY_MARKER in str(item.get("body") or ""):
            existing = item["id"]
    payload = json.dumps({"body": body})
    if existing is None:
        run(["--method", "POST", issue + "/comments", "--input", "-"], payload)
    else:
        run(["--method", "PATCH", "repos/%s/issues/comments/%s" % (repo, existing), "--input", "-"], payload)


def post(raw: Any, repo: str, pr: int, head_sha: str, run: Runner = gh) -> Outcome:
    """Apply the review: summary, review, dismissals, resolutions, in that order."""
    review = validate(raw)
    pulls = "repos/%s/pulls/%d" % (repo, pr)
    current = json.loads(run([pulls], None)).get("head", {}).get("sha")
    if current != head_sha:
        raise SystemExit("claude_review_post: the pull request head is now %s, not %s; this review is"
                         " of an older head, so nothing is posted" % (current, head_sha))
    issue = "repos/%s/issues/%d" % (repo, pr)
    files: Dict[str, Set[int]] = {}
    for item in _pages(run(["--paginate", pulls + "/files"], None)):
        files[str(item["filename"])] = diff_lines(str(item.get("patch") or ""))
    inline = [c for c in review["comments"] if _on_diff(c, files)]
    off_diff = [c for c in review["comments"] if not _on_diff(c, files)]
    _upsert_summary(summary_body(review, off_diff, head_sha), repo, issue, run)
    event = _post_review(review, inline, pulls, head_sha, run)
    dismissed = _dismiss(review, pulls, run)
    resolved, refused = _resolve(review, repo, pr, run)
    return Outcome(review_event=event, inline=len(inline), off_diff=len(off_diff),
                   resolved=resolved, refused=refused, dismissed=dismissed)


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--review", required=True)
    ap.add_argument("--repo", required=True)
    ap.add_argument("--pr", type=int, required=True)
    ap.add_argument("--head-sha", required=True)
    args = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", args.head_sha):
        raise SystemExit("claude_review_post: --head-sha must be a full commit sha")
    try:
        raw = json.loads(Path(args.review).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit("claude_review_post: cannot read the review file: %s" % exc)
    out = post(raw, args.repo, args.pr, args.head_sha, run=gh)
    print("claude-review post: review %s, %d inline, %d moved to the summary, %d thread(s) resolved, %d review(s) dismissed"
          % (out["review_event"] or "not needed", out["inline"], out["off_diff"], out["resolved"], out["dismissed"]))
    for tid in out["refused"]:
        print("::warning::Not resolved: thread %s is not an open thread of this reviewer" % tid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
