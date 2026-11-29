"""Pick the `/issues <number>` single-item mode for one issue (issue #1714).

Reads the issue and its pull requests through `gh` and prints one JSON object:
`issue`, `mode`, `pr`, `branch`, `worktree` and `reason`. The mode is the
first rule that holds:

1. `stop` - the issue is a decomposed parent (its sub-issues carry the work).
2. `review` - a PR for the issue is open; the newest open one is named.
3. `cleanup` - a PR for the issue has merged; the newest merged one is named.
4. `stop` - the issue is closed and no PR for it merged.
5. `implement` - otherwise; the branch is proposed from the issue title.

A PR belongs to the issue when its head branch starts `issue-<N>--` (the
`/issues` adapter's branch convention) or when the issue's
`closedByPullRequestsReferences` names it, which also finds a combined
group's branch named after a lower issue number. The branch lookup is a
`head:issue-<N>--` search, so it finds an old PR as readily as a new one; the
search's prefix match is checked again locally. A closing reference from
another repository is skipped. A closed, unmerged PR never counts. The worktree path is `worktree/issues/<branch minus "issue-">`,
relative to the repository's container directory, and `null` for a branch
outside the `issue-` convention (a hand-named or fork branch), so cleanup
never removes a worktree or local branch the adapter did not create.

Every `gh` call reads; the runner is injectable so the tests replay invented
output. Exit 0 on a result, 2 on a usage error, 3 on a failed `gh` call.

Python 3.8 compatible and stdlib only.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence, TypedDict

Runner = Callable[[Sequence[str]], str]
Json = Dict[str, Any]

PR_FIELDS = "number,state,headRefName,mergedAt"
ISSUE_FIELDS = "number,title,state,subIssuesSummary,closedByPullRequestsReferences"
# The search API returns at most 1000 results.
PR_LIST_LIMIT = "1000"
SLUG_MAX = 40


class PrRow(TypedDict):
    """One `gh pr list` / `gh pr view` row, as `PR_FIELDS` requests it."""

    number: int
    state: str
    headRefName: str
    mergedAt: Optional[str]


class Resolution(TypedDict):
    issue: int
    mode: str
    pr: Optional[int]
    branch: Optional[str]
    worktree: Optional[str]
    reason: str


class GhError(RuntimeError):
    """`gh` exited non-zero, was missing, or printed something other than JSON."""


def run_gh(args: Sequence[str]) -> str:
    try:
        proc = subprocess.run(
            ["gh", *args], capture_output=True, encoding="utf-8", errors="replace", check=False
        )
    except FileNotFoundError as exc:
        raise GhError("gh is not installed") from exc
    if proc.returncode != 0:
        raise GhError(proc.stderr.strip() or f"gh exited {proc.returncode}")
    return proc.stdout


def _json(runner: Runner, args: Sequence[str]) -> Any:
    out = runner(args)
    try:
        return json.loads(out)
    except ValueError as exc:
        raise GhError(f"gh printed no JSON for {' '.join(args[:2])}") from exc


def slug(title: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return words[:SLUG_MAX].rstrip("-") or "work"


def _worktree(branch: str) -> Optional[str]:
    if not branch.startswith("issue-"):
        return None
    return "worktree/issues/" + branch[len("issue-"):]


def _same_repo(ref: Json, repo: str) -> bool:
    """False when a closing reference names a PR in another repository."""
    where = ref.get("repository")
    if not isinstance(where, dict):
        return True
    owner = (where.get("owner") or {}).get("login", "")
    return f"{owner}/{where.get('name', '')}".lower() == repo.lower()


def _row(raw: Json) -> PrRow:
    return PrRow(
        number=int(raw["number"]), state=str(raw.get("state", "")),
        headRefName=str(raw.get("headRefName", "")), mergedAt=raw.get("mergedAt"),
    )


def _issue_prs(repo: str, number: int, issue: Json, runner: Runner) -> List[PrRow]:
    prefix = f"issue-{number}--"
    listed = _json(
        runner,
        [
            "pr", "list", "--repo", repo, "--state", "all", "--search", f"head:{prefix}",
            "--limit", PR_LIST_LIMIT, "--json", PR_FIELDS,
        ],
    )
    prs: Dict[int, PrRow] = {
        row["number"]: row for row in map(_row, listed) if row["headRefName"].startswith(prefix)
    }
    for ref in issue.get("closedByPullRequestsReferences") or []:
        if not _same_repo(ref, repo):
            continue
        ref_no = int(ref["number"])
        if ref_no not in prs:
            prs[ref_no] = _row(
                _json(runner, ["pr", "view", str(ref_no), "--repo", repo, "--json", PR_FIELDS])
            )
    return list(prs.values())


def _newest(prs: List[PrRow], state: str) -> Optional[PrRow]:
    match = [p for p in prs if p["state"] == state]
    return max(match, key=lambda p: p["number"]) if match else None


def _from_pr(number: int, mode: str, pr: PrRow, reason: str) -> Resolution:
    branch = pr["headRefName"]
    return Resolution(
        issue=number, mode=mode, pr=pr["number"], branch=branch,
        worktree=_worktree(branch), reason=reason,
    )


def resolve(repo: str, number: int, runner: Runner = run_gh) -> Resolution:
    """Return the single-item mode for issue `number` of `repo` (`owner/name`)."""
    issue = _json(runner, ["issue", "view", str(number), "--repo", repo, "--json", ISSUE_FIELDS])
    summary = issue.get("subIssuesSummary") or {}
    if int(summary.get("total") or 0) > 0:
        return Resolution(
            issue=number, mode="stop", pr=None, branch=None, worktree=None,
            reason="decomposed parent: its sub-issues carry the work",
        )
    prs = _issue_prs(repo, number, issue, runner)
    open_pr = _newest(prs, "OPEN")
    if open_pr:
        return _from_pr(number, "review", open_pr, "a pull request is open")
    merged = _newest(prs, "MERGED")
    if merged:
        return _from_pr(number, "cleanup", merged, "a pull request has merged")
    if issue.get("state") == "CLOSED":
        return Resolution(
            issue=number, mode="stop", pr=None, branch=None, worktree=None,
            reason="issue is closed and no pull request for it merged",
        )
    branch = f"issue-{number}--{slug(str(issue.get('title', '')))}"
    return Resolution(
        issue=number, mode="implement", pr=None, branch=branch,
        worktree=_worktree(branch), reason="no open or merged pull request",
    )


def _positive_int(text: str) -> int:
    if not re.fullmatch(r"[0-9]+", text) or int(text) == 0:
        raise argparse.ArgumentTypeError(f"not an issue number: {text!r}")
    return int(text)


def main(argv: Optional[Sequence[str]] = None, runner: Runner = run_gh) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("issue", type=_positive_int, help="the issue number")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    try:
        result = resolve(args.repo, args.issue, runner)
    except GhError as exc:
        print(f"single_item: {exc}", file=sys.stderr)
        return 3
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
