#!/usr/bin/env python3
"""Run the marathon lead's merge gate on one pull request, and merge it only when every step passes.

The gate for a base branch without a merge queue (`references/ways-of-working.md`
section 3, next to this script's skill). It never runs the test suite: CI is the
suite, and the freshness step sends the PR back through CI when the base has moved
under a file it touches. Steps, in order, stopping at the first hold:

1. The PR is open and its head on the remote is the head GitHub reports.
2. Freshness: the head has a green run of each test workflow (`--tests-workflow`,
   repeatable), and no file the PR touches changed on the base after the earliest
   of those runs started. This reads base commit dates, which GitHub's merge
   buttons set at merge time; a direct push of older commits is not seen. A stale
   PR is held; with `--merge` it also gets `gh pr update-branch`, so CI re-runs.
3. A clean merge of the head onto the current base, in a throwaway worktree.
4. The lint command passes in that worktree.
5. The regeneration command leaves no diff (no stale generated file).
6. The PR targets `--base`, no required review is missing, no review thread is
   open, no reviewer's last decisive review requests changes, every required check
   passes (or is skipped), the squash title and `--body` close nothing beyond
   `--closes`, and `closingIssuesReferences` is exactly the set given by `--closes`
   (`--no-closes` for a `Part of` PR).
7. Each `--review-check` (the review gate's check run, such as `claude-review`) has
   completed on the head with `success` or `skipped`. While it runs, or before it
   starts, the gate holds until `--review-wait` minutes after the push (the head's
   earliest check suite). The latest run decides; one that settles on any other
   conclusion, or the wait expiring, passes with a `WARNING` line for the merge record (pr-review-merge Ready
   Criterion 6).

The review gate is read first: a reviewer posts its threads before its run
completes, so the threads, decision and history read afterwards include them.
Before those reads the PR is read again, and before merging the base is
fetched again: a head or base that moved during the gate is a hold, so the gate
runs again. A PR whose head is in a fork is held unless `--allow-fork` is given,
because the gate runs the PR's own lint and regeneration commands.

Without `--merge` a stale PR is reported, not updated. With `--merge` the gate then squash-merges through the REST API, pinned to the
gated head SHA, and deletes the head branch only once GitHub confirms the merge
(never for a fork's branch). Without it the gate only reports.

    python3 merge_gate.py <pr> --closes <issue> --review-check claude-review --review-wait 20 --merge
    python3 merge_gate.py <pr> --no-closes --no-review-check --merge --body "Part of #<issue>"

Run it from the integration checkout (or pass `--checkout`). The repository comes
from the `origin` remote unless `--repo owner/name` is given. One gate runs at a
time per checkout: a lock file in the git directory holds a second one.

Exit codes: 0 gate passed (and merged with `--merge`); 2 held, with the reason on
the `HOLD`/`STALE` line; 3 GitHub refused the merge; 1 a setup error.

It runs on Python 3.8 or newer with the standard library only, so a bare `python3`
works; below 3.8 it exits 1 with one line naming the version it needs. Keep
run-time type expressions (aliases, casts) to `typing` names: a builtin generic
such as `list[str]` outside an annotation is a TypeError before 3.9
(`tests/test_marathon_scripts_python_floor.py`).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, List, NamedTuple, Optional, Tuple
from urllib.parse import quote

HOLD = 2
REFUSED = 3
# The oldest python3 this script runs on; the reference invokes a bare `python3`.
PYTHON_FLOOR = (3, 8)
PASSING_BUCKETS = ("pass", "skipping")

THREADS_QUERY = (
    "query($owner: String!, $name: String!, $number: Int!) {"
    " repository(owner: $owner, name: $name) { pullRequest(number: $number) {"
    " reviewThreads(first: 100) { nodes { isResolved } pageInfo { hasNextPage } } } } }"
)
PR_FIELDS = ("number,state,title,headRefName,headRefOid,isCrossRepository,"
             "closingIssuesReferences,latestReviews,reviewDecision,baseRefName")
REVIEW_OK = ("success", "skipped")
# GitHub's closing keywords before `#n`, `owner/name#n` or an issue URL.
CLOSING = re.compile(r"\b(?:close[sd]?|fix(?:es|ed)?|resolve[sd]?)\b\s*:?\s+"
                     r"(?:https://github\.com/([\w.-]+/[\w.-]+)/issues/|([\w.-]+/[\w.-]+)?#)(\d+)",
                     re.IGNORECASE)


class GhResult(NamedTuple):
    returncode: int
    stdout: str


# typing aliases, not builtin generics: this line runs at import, and list[str] is a TypeError before 3.9.
Gh = Callable[[List[str]], GhResult]


def python_floor_message(version: Tuple[int, ...]) -> Optional[str]:
    """The one line to exit with on an interpreter below PYTHON_FLOOR, or None."""
    if tuple(version[:2]) >= PYTHON_FLOOR:
        return None
    need = ".".join(map(str, PYTHON_FLOOR))
    return f"merge_gate.py needs Python {need} or newer; this python3 is {version[0]}.{version[1]}"


class Held(Exception):
    """A gate step failed; the message is the line to print."""


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def parse_time(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


def real_gh(args: list[str]) -> GhResult:
    proc = subprocess.run(["gh", *args], capture_output=True, encoding="utf-8",
                          errors="replace", check=False)
    return GhResult(proc.returncode, proc.stdout)


def git(cwd: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, encoding="utf-8",
                          errors="replace", check=False)
    if check and proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc


def repo_from_url(url: str) -> str | None:
    """`owner/name` from a GitHub remote URL, or None for any other remote."""
    match = re.search(r"github\.com[:/]([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    return f"{match.group(1)}/{match.group(2)}" if match else None


def gh_json(gh: Gh, args: list[str], what: str) -> Any:
    result = gh(args)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError:
        raise Held(f"cannot read {what} (gh exit {result.returncode})") from None


def run_cmd(cmd: str, cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, encoding="utf-8",
                          errors="replace", check=False)


def names(proc: subprocess.CompletedProcess[str]) -> list[str]:
    """Paths from a `-z` git listing; a path with a space or quote stays whole."""
    return [name for name in proc.stdout.split("\0") if name]


def tail(text: str, lines: int = 5) -> str:
    return " | ".join(text.strip().splitlines()[-lines:])


class Gate:
    def __init__(self, args: argparse.Namespace, gh: Gh, checkout: Path, repo: str) -> None:
        self.args = args
        self.gh = gh
        self.checkout = checkout
        self.repo = repo
        self.n = str(args.pr)
        self.base = f"origin/{args.base}"
        self.ref = f"refs/merge-gate/pr-{self.n}"
        self.base_sha = ""
        self.started = ""

    def pr_view(self) -> dict[str, Any]:
        pr: dict[str, Any] = gh_json(
            self.gh, ["pr", "view", self.n, "--repo", self.repo, "--json", PR_FIELDS], "the PR")
        if pr.get("state") != "OPEN":
            raise Held(f"the PR is {pr.get('state')}, not open")
        if pr.get("baseRefName") != self.args.base:
            raise Held(f"the PR targets {pr.get('baseRefName')}, not {self.args.base}; pass --base to match")
        if pr.get("isCrossRepository") and not self.args.allow_fork:
            raise Held("the head is in a fork; the gate runs the PR's own lint and regen "
                       "commands, so pass --allow-fork only after reading the diff")
        return pr

    def fetch_base(self) -> None:
        # An explicit destination: a narrow remote.origin.fetch would leave origin/<base> stale.
        git(self.checkout, "fetch", "-q", "origin",
            f"+refs/heads/{self.args.base}:refs/remotes/origin/{self.args.base}")

    def fetch(self, head: str) -> None:
        self.fetch_base()
        self.base_sha = git(self.checkout, "rev-parse", self.base).stdout.strip()
        git(self.checkout, "fetch", "-q", "-f", "origin", f"pull/{self.n}/head:{self.ref}")
        fetched = git(self.checkout, "rev-parse", self.ref).stdout.strip()
        if fetched != head:
            raise Held(f"head moved: GitHub reports {head[:7]}, the remote has {fetched[:7]}")

    def green_started(self, head: str, workflow: str) -> str:
        runs = gh_json(self.gh, ["run", "list", "--repo", self.repo, "--commit", head,
                                 "--workflow", workflow,
                                 "--json", "conclusion,status,createdAt", "--limit", "20"],
                       f"the {workflow} runs")
        green = sorted(str(r["createdAt"]) for r in runs if r.get("conclusion") == "success")
        if not green:
            raise Held(f"no green {workflow} run on head {head[:7]}")
        return green[-1]

    def freshness(self, head: str) -> str:
        # The earliest of each workflow's latest green start: a base change after it reached no CI run.
        started = min(self.green_started(head, w) for w in self.args.tests_workflow or ["Tests"])
        merge_base = git(self.checkout, "merge-base", self.base, head).stdout.strip()
        touched = set(names(git(self.checkout, "diff", "--name-only", "-z", merge_base, head)))
        # Diff from the base as it stood when the run started, so a merge commit
        # landing after that time counts even when its side commits are older.
        then = git(self.checkout, "rev-list", "-1", "--first-parent", f"--before={started}",
                   self.base_sha).stdout.strip() or merge_base
        moved = set(names(git(self.checkout, "diff", "--name-only", "-z", then, self.base_sha)))
        overlap = sorted(touched & moved)
        if overlap:
            if not self.args.merge:
                what = "report mode: branch not updated (run with --merge to update it)"
            elif self.gh(["pr", "update-branch", self.n, "--repo", self.repo]).returncode == 0:
                what = "branch updated, CI re-running"
            else:
                what = "update-branch failed"
            raise Held(f"STALE #{self.n}: the base changed {', '.join(overlap)} "
                       f"since the green run started at {started}; {what}")
        return started

    def tree_checks(self, head: str) -> None:
        tree = Path(tempfile.mkdtemp(prefix=f"merge-gate-{self.n}-"))
        try:
            git(self.checkout, "worktree", "add", "-q", "--detach", str(tree), self.base_sha)
            merged = git(tree, "merge", "--no-commit", "--no-ff", head, check=False)
            if merged.returncode != 0:
                files = names(git(tree, "diff", "--name-only", "-z", "--diff-filter=U", check=False))
                raise Held(f"MERGE CONFLICT onto {self.args.base}: {' '.join(files) or tail(merged.stdout)}")
            lint = run_cmd(self.args.lint_cmd, tree)
            if lint.returncode != 0:
                raise Held(f"lint failed: {tail(lint.stdout + lint.stderr)}")
            regen = run_cmd(self.args.regen_cmd, tree)
            if regen.returncode != 0:
                raise Held(f"regen failed: {tail(regen.stdout + regen.stderr)}")
            changed = names(git(tree, "diff", "--name-only", "-z"))
            changed += names(git(tree, "ls-files", "-z", "--others", "--exclude-standard"))
            if changed:
                raise Held(f"regen diff: {' '.join(sorted(set(changed)))}")
        finally:
            git(self.checkout, "worktree", "remove", "--force", str(tree), check=False)
            git(self.checkout, "worktree", "prune", check=False)
            shutil.rmtree(tree, ignore_errors=True)

    def review_state(self, pr: dict[str, Any]) -> None:
        self.threads()
        # reviewDecision keeps a changes request that a later comment review hides from latestReviews.
        if pr.get("reviewDecision") == "CHANGES_REQUESTED":
            raise Held("changes requested (review decision); dismiss a stale bot review first")
        for review in pr.get("latestReviews") or []:
            if review.get("state") == "CHANGES_REQUESTED":
                who = (review.get("author") or {}).get("login", "a reviewer")
                raise Held(f"changes requested by {who}; dismiss a stale bot review first")
        if pr.get("reviewDecision") == "REVIEW_REQUIRED":
            raise Held("a required review is missing (review decision)")
        self.review_history()
        self.required_checks()
        self.closing_references(pr)
        self.squash_message(pr)

    def review_history(self) -> None:
        # Without a review rule reviewDecision is null and a later comment hides a changes
        # request from latestReviews, so read every review: each user's last decisive one counts.
        pages = gh_json(self.gh, ["api", "--paginate", "--slurp",
                                  f"repos/{self.repo}/pulls/{self.n}/reviews?per_page=100"], "the reviews")
        last: dict[str, str] = {}
        for review in sorted((r for page in pages for r in page), key=lambda r: int(r["id"])):
            if review.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
                last[str((review.get("user") or {}).get("login"))] = str(review["state"])
        blocking = sorted(who for who, state in last.items() if state == "CHANGES_REQUESTED")
        if blocking:
            raise Held(f"changes requested by {', '.join(blocking)}; dismiss a stale bot review first")

    def threads(self) -> None:
        owner, name = self.repo.split("/", 1)
        data = gh_json(self.gh, ["api", "graphql", "-f", f"query={THREADS_QUERY}", "-f", f"owner={owner}",
                                 "-f", f"name={name}", "-F", f"number={self.n}"], "the review threads")
        try:
            threads = data["data"]["repository"]["pullRequest"]["reviewThreads"]
        except (KeyError, TypeError):
            raise Held("cannot read the review threads") from None
        unresolved = sum(1 for t in threads["nodes"] if not t.get("isResolved"))
        if unresolved:
            raise Held(f"{unresolved} unresolved review thread(s)")
        if threads["pageInfo"]["hasNextPage"]:
            raise Held("more than 100 review threads; check them by hand")

    def required_checks(self) -> None:
        # gh exits non-zero while a check fails or is pending, so read stdout whatever the exit.
        checks = gh_json(self.gh, ["pr", "checks", self.n, "--repo", self.repo, "--required",
                                   "--json", "name,bucket"], "the required checks")
        if not checks:
            raise Held("no required checks reported")
        failing = [f"{c['name']} ({c['bucket']})" for c in checks if c.get("bucket") not in PASSING_BUCKETS]
        if failing:
            raise Held(f"required checks not green: {', '.join(failing)}")

    def closing_references(self, pr: dict[str, Any]) -> None:
        refs = pr.get("closingIssuesReferences") or []
        foreign = sorted(f"{r['repository']['owner']['login']}/{r['repository']['name']}#{r['number']}"
                         for r in refs
                         if f"{r['repository']['owner']['login']}/{r['repository']['name']}" != self.repo)
        if foreign:
            raise Held(f"closing references in another repository: {', '.join(foreign)}")
        closes = {int(r["number"]) for r in refs}
        wanted = set(self.args.closes)
        if closes != wanted:
            extra = ", ".join(f"#{n}" for n in sorted(closes - wanted)) or "none"
            missing = ", ".join(f"#{n}" for n in sorted(wanted - closes)) or "none"
            raise Held(f"closing references do not match: unexpected {extra}; missing {missing}")

    def review_gate(self, head: str, check: str) -> list[str]:
        data = gh_json(self.gh, ["api", f"repos/{self.repo}/commits/{head}/check-runs?check_name={quote(check)}&per_page=100"],
                       f"the {check} check run")
        runs = sorted((r for r in data["check_runs"] if r.get("name") == check), key=lambda r: int(r["id"]))
        latest = runs[-1] if runs else None
        if latest is not None and latest.get("status") == "completed":
            if latest.get("conclusion") in REVIEW_OK:
                return []
            return [f"WARNING #{self.n}: {check} settled on {latest.get('conclusion')} on head {head[:7]}; "
                    f"it did not complete a green pass"]
        waited = utcnow() - self.pushed_at(head)
        if waited < timedelta(minutes=self.args.review_wait):
            raise Held(f"{check} has not completed on head {head[:7]} "
                       f"({int(waited.total_seconds() // 60)} of {self.args.review_wait} min waited)")
        return [f"WARNING #{self.n}: {check} did not complete on head {head[:7]} within "
                f"{self.args.review_wait} min; it did not complete a green pass"]

    def pushed_at(self, head: str) -> datetime:
        # GitHub creates check suites on push: the earliest one dates the push (Ready Criterion 6).
        data = gh_json(self.gh, ["api", f"repos/{self.repo}/commits/{head}/check-suites?per_page=100"],
                       "the check suites")
        stamps = [str(c["created_at"]) for c in data["check_suites"]]
        return parse_time(min(stamps)) if stamps else parse_time(self.started)

    def base_unmoved(self) -> None:
        self.fetch_base()
        now = git(self.checkout, "rev-parse", self.base).stdout.strip()
        if now != self.base_sha:
            raise Held(f"base moved during the gate ({self.base_sha[:7]} to {now[:7]}); run it again")

    def squash_message(self, pr: dict[str, Any]) -> None:
        # The squash commit closes issues too, whatever the PR body says.
        for match in CLOSING.finditer(f"{pr.get('title')}\n{self.args.body}"):
            repo = match.group(1) or match.group(2) or self.repo
            if repo != self.repo or int(match.group(3)) not in self.args.closes:
                raise Held(f"the squash title or --body would close {repo}#{match.group(3)}, "
                           "which --closes does not name")

    def merge(self, pr: dict[str, Any], head: str) -> int:
        title = f"{pr['title']} (#{self.n})"
        reply = self.gh(["api", "-X", "PUT", f"repos/{self.repo}/pulls/{self.n}/merge",
                         "-f", "merge_method=squash", "-f", f"sha={head}",
                         "-f", f"commit_title={title}", "-f", f"commit_message={self.args.body}"])
        try:
            result = json.loads(reply.stdout)
        except json.JSONDecodeError:
            result = {}
        if not isinstance(result, dict) or result.get("merged") is not True:
            print(f"NOT MERGED #{self.n}: {reply.stdout.strip()[:300]}")
            return REFUSED
        if not pr.get("isCrossRepository"):
            # Only after a confirmed merge: deleting an unmerged PR's branch closes the PR.
            self.gh(["api", "-X", "DELETE", f"repos/{self.repo}/git/refs/heads/{pr['headRefName']}"])
        print(f"MERGED #{self.n} {str(result.get('sha', ''))[:7]}")
        return 0

    def run(self) -> int:
        pr = self.pr_view()
        head = str(pr["headRefOid"])
        try:
            self.fetch(head)
            self.started = self.freshness(head)
            self.tree_checks(head)
        finally:
            git(self.checkout, "update-ref", "-d", self.ref, check=False)
        # The review gate first: a reviewer posts its threads before its run completes, so
        # everything read after a completed run includes them.
        warnings = [w for name in self.args.review_check for w in self.review_gate(head, name)]
        pr = self.pr_view()
        if str(pr["headRefOid"]) != head:
            raise Held(f"head moved during the gate ({head[:7]} to {str(pr['headRefOid'])[:7]}); run it again")
        self.review_state(pr)
        self.base_unmoved()
        for line in warnings:
            print(line)
        print(f"OK #{self.n}: fresh since {self.started}, clean merge, lint ok, regen clean, "
              f"threads resolved, required checks green, closing references match")
        return self.merge(pr, head) if self.args.merge else 0


def parse(argv: Sequence[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("pr", type=int)
    p.add_argument("--repo", help="owner/name; defaults to the origin remote")
    p.add_argument("--base", default="main", help="base branch (default: main)")
    p.add_argument("--checkout", default=".", help="the integration checkout (default: .)")
    p.add_argument("--tests-workflow", action="append", default=[], metavar="NAME",
                   help="a workflow whose green run dates the head; repeat for each workflow "
                        "behind a required check (default: Tests)")
    p.add_argument("--lint-cmd", default="make lint")
    p.add_argument("--regen-cmd", default="make regen")
    p.add_argument("--closes", type=int, action="append", default=[], metavar="ISSUE",
                   help="an issue the PR must close; repeat for each")
    p.add_argument("--no-closes", action="store_true", help="the PR must close no issue (a Part of PR)")
    p.add_argument("--review-check", action="append", default=[], metavar="NAME",
                   help="the review gate's check-run name (Ready Criterion 6); repeatable")
    p.add_argument("--review-wait", type=int, metavar="MIN",
                   help="the review gate's max wait in minutes, from the push (required with --review-check)")
    p.add_argument("--no-review-check", action="store_true",
                   help="the project has no review gate to wait for")
    p.add_argument("--allow-fork", action="store_true",
                   help="gate a PR whose head is in a fork (runs its lint and regen commands)")
    p.add_argument("--merge", action="store_true", help="squash-merge when the gate passes")
    p.add_argument("--body", default="", help="the squash commit message")
    args = p.parse_args(list(argv))
    if bool(args.closes) == args.no_closes:
        p.error("state the closing intent: --closes <issue> (repeatable) or --no-closes")
    if bool(args.review_check) == args.no_review_check:
        p.error("state the review gate: --review-check <name> --review-wait <min>, or --no-review-check")
    if args.review_check and args.review_wait is None:
        p.error("--review-check needs --review-wait <min>, the project's max wait for re-review")
    if args.review_wait is not None and args.review_wait < 0:
        p.error("--review-wait cannot be negative")
    return args


def acquire(lock: Path) -> bool:
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w") as handle:
        handle.write(f"{os.getpid()}\n")
    return True


def main(argv: Sequence[str] | None = None, gh: Gh | None = None) -> int:
    too_old = python_floor_message(sys.version_info[:2])
    if too_old:
        print(too_old)
        return 1
    args = parse(sys.argv[1:] if argv is None else argv)
    checkout = Path(args.checkout).resolve()
    repo = args.repo
    if not repo:
        url = git(checkout, "remote", "get-url", "origin", check=False).stdout
        repo = repo_from_url(url)
        if not repo:
            print("ERROR: origin is not a GitHub remote; pass --repo owner/name")
            return 1
    common = git(checkout, "rev-parse", "--git-common-dir").stdout.strip()
    lock = (checkout / common).resolve() / "merge-gate.lock"
    if not acquire(lock):
        print(f"HOLD #{args.pr}: another gate is running ({lock}; delete it if no gate is)")
        return HOLD
    try:
        return Gate(args, gh or real_gh, checkout, repo).run()
    except Held as held:
        line = str(held)
        print(line if line.startswith("STALE") else f"HOLD #{args.pr}: {line}")
        return HOLD
    except (KeyError, TypeError, AttributeError, ValueError) as err:
        print(f"HOLD #{args.pr}: unexpected answer from gh ({type(err).__name__}: {err})")
        return HOLD
    except RuntimeError as err:
        print(f"ERROR #{args.pr}: {err}")
        return 1
    finally:
        lock.unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(main())
