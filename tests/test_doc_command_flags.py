"""Fenced shell commands in agent and skill docs use only options the tools accept (#1787).

An agent copies a fenced command and runs it. A flag the tool rejects makes the
command exit with an error, and an agent can read that empty output as "nothing
found". `rg --head-limit` is one such flag: ripgrep has no `--head-limit` and exits
with "unrecognized flag". Limit rg output by piping to `head` instead.

`gh pr checks --json` takes a fixed set of fields, and gh rejects any other with
`Unknown JSON field` (#1833). `conclusion` is a field of check runs in the REST API,
not of `gh pr checks`; filter on `bucket` instead.

A jq filter that compares a field to a value gh never prints matches nothing, and the
empty result reads as "nothing failed" (#1872). Job and run fields of `gh run view` and
`gh run list` come from the REST API in lower case (`failure`); the check and review
fields of `gh pr checks` and `gh pr view` come from GraphQL in upper case (`FAILURE`).
The JSON value table names the values gh prints per command and field, and the scan
fails on a `.field == "value"` (or `!=`) comparison on the same fenced line as the
command whose value is outside that set. `fixtures/gh_json/run-view-jobs.json` holds the
shape of a recorded `gh run view --json jobs` payload with invented names.

The table below names each rejected option per tool, and the JSON field table names
every field a command accepts, as `<command> --help` lists them under JSON FIELDS.
The scan reads every fenced block in `agents/` and `skills/`, joins
backslash-continued lines, finds each command that starts with the tool (at a line
start, or after `|`, `;`, `&&`, `||`, `$(` or a backtick), and fails on any listed
option, or any JSON field outside the command's set.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# tool -> options that tool rejects
REJECTED = {
    "rg": ("--head-limit",),
}

# command -> the fields its `--json` accepts (`gh pr checks --help`, JSON FIELDS)
JSON_FIELDS = {
    ("gh", "pr", "checks"): ("bucket", "completedAt", "description", "event", "link",
                             "name", "startedAt", "state", "workflow"),
}

# REST check run and job values (GitHub REST API, "Check runs" and "Workflow jobs");
# gh prints an empty conclusion while a run, job or check is still in progress
_REST_CONCLUSIONS = ("", "success", "failure", "neutral", "cancelled", "skipped", "timed_out",
                     "action_required", "stale", "startup_failure")
_REST_STATUSES = ("queued", "in_progress", "completed", "waiting", "requested", "pending")
# GraphQL enums: CheckConclusionState, CheckStatusState, StatusState,
# PullRequestReviewState and PullRequestState
_GQL_CONCLUSIONS = tuple(v.upper() for v in _REST_CONCLUSIONS)  # keeps ""
_GQL_STATUSES = tuple(v.upper() for v in _REST_STATUSES)
_GQL_CONTEXT_STATES = ("ERROR", "EXPECTED", "FAILURE", "PENDING", "SUCCESS")
_GQL_REVIEW_STATES = ("APPROVED", "CHANGES_REQUESTED", "COMMENTED", "DISMISSED", "PENDING")
_GQL_PR_STATES = ("OPEN", "CLOSED", "MERGED")

# command -> field -> the values gh prints for that field
JSON_VALUES = {
    ("gh", "run", "view"): {"conclusion": _REST_CONCLUSIONS, "status": _REST_STATUSES},
    ("gh", "run", "list"): {"conclusion": _REST_CONCLUSIONS, "status": _REST_STATUSES},
    # `state` is the check's conclusion once it completes, else its status
    ("gh", "pr", "checks"): {
        "state": _GQL_CONCLUSIONS + _GQL_STATUSES + _GQL_CONTEXT_STATES,
        "bucket": ("pass", "fail", "pending", "skipping", "cancel"),
    },
    # statusCheckRollup entries, reviews and the pull request itself
    ("gh", "pr", "view"): {
        "conclusion": _GQL_CONCLUSIONS,
        "status": _GQL_STATUSES,
        "state": _GQL_CONTEXT_STATES + _GQL_REVIEW_STATES + _GQL_PR_STATES,
    },
}

_COMPARISON = re.compile(r"\.(\w+)\s*([!=]=)\s*\"([^\"]*)\"")
# the first three words of each command on a line: a line start or a shell separator first
_COMMAND_START = re.compile(r"(?:^|\|\||&&|[|;`]|\$\()\s*([\w.-]+(?:\s+[\w.-]+){0,2})")
_FENCE = re.compile(r"^\s*(```|~~~)")
_SPLIT = re.compile(r"\|\||&&|[|;`]|\$\(")
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def _docs() -> list:
    found = sorted((REPO / "agents").rglob("*.md")) + sorted((REPO / "skills").rglob("*.md"))
    return [p for p in found if p.is_file()]


def _fenced_lines(path: Path) -> list:
    """Each fenced shell line with its line number; a line ending in `\\` joins the next."""
    out = []
    inside = False
    start, held = 0, ""
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if _FENCE.match(line):
            inside = not inside
            if held:
                out.append((start, held))
            start, held = 0, ""
            continue
        if not inside:
            continue
        if not held:
            start = n
        if line.rstrip().endswith("\\"):
            held += line.rstrip()[:-1] + " "
            continue
        out.append((start, held + line))
        held = ""
    return out


def _commands(line: str) -> list:
    # Blank out quoted text first, so a `|` inside a quoted pattern does not split.
    bare = _QUOTED.sub("Q", line)
    return [part.strip() for part in _SPLIT.split(bare) if part.strip()]


def _scan(path: Path) -> list:
    hits = []
    for n, line in _fenced_lines(path):
        for cmd in _commands(line):
            words = cmd.split()
            tool = words[0] if words else ""
            for flag in REJECTED.get(tool, ()):
                if any(w == flag or w.startswith(flag + "=") for w in words[1:]):
                    hits.append(f"{n}: {tool} {flag}")
            hits += [f"{n}: {' '.join(c)} --json {f}" for c, f in _bad_json_fields(words)]
        hits += [f"{n}: {' '.join(c)} .{f} {op} \"{v}\"" for c, f, op, v in _bad_json_values(line)]
    return hits


def _bad_json_values(line: str) -> list:
    """(command, field, operator, value) for each comparison to a value gh never prints for it.

    Each comparison belongs to the closest gh command that starts before it on the line,
    so the jq filter after a pipe belongs to the gh command before it, and a chain of two
    gh commands checks each filter against its own command's values.
    """
    bare = _QUOTED.sub(lambda m: " " * len(m.group()), line)
    starts = [(m.start(), tuple(m.group(1).split())) for m in _COMMAND_START.finditer(bare)]
    bad = []
    for m in _COMPARISON.finditer(line):
        owners = [cmd for at, cmd in starts if at < m.start() and cmd[0] == "gh"]
        fields = JSON_VALUES.get(owners[-1][:3], {}) if owners else {}
        field, op, value = m.groups()
        if field in fields and value not in fields[field]:
            bad.append((owners[-1][:3], field, op, value))
    return bad


def _bad_json_fields(words: list) -> list:
    """(command, field) for each `--json` field outside the command's accepted set."""
    bad = []
    for command, accepted in JSON_FIELDS.items():
        if tuple(words[:len(command)]) != command:
            continue
        rest = words[len(command):]
        for i, w in enumerate(rest):
            value = rest[i + 1] if w == "--json" and i + 1 < len(rest) else None
            if w.startswith("--json="):
                value = w[len("--json="):]
            if value:
                fields = value.rstrip(")").split(",")
                bad += [(command, f) for f in fields if f and f not in accepted]
    return bad


def test_docs_found():
    paths = {p.relative_to(REPO).as_posix() for p in _docs()}
    assert "agents/assess-layer-scorer.md" in paths
    assert "skills/assess/SKILL.md" in paths


def test_no_fenced_command_uses_a_rejected_option():
    hits = [f"{p.relative_to(REPO).as_posix()}:{h}" for p in _docs() for h in _scan(p)]
    assert not hits, "options the tool rejects, or values gh never prints:\n" + "\n".join(hits)


@pytest.mark.parametrize("line", [
    "rg 'x' \"$REPO_ROOT\" --type go --head-limit 5",
    "cat f | rg 'x' --head-limit=3",
    "N=$(rg -c 'x' . --head-limit 2)",
    "rg 'sealed\\s+(class|interface)' \"$REPO_ROOT\" --type java --head-limit 5",
])
def test_scan_catches_the_flag(tmp_path, line):
    doc = tmp_path / "doc.md"
    doc.write_text(f"intro\n```bash\n{line}\n```\n", encoding="utf-8")
    assert len(_scan(doc)) == 1


def test_scan_joins_continuation_lines(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```bash\nrg --files --hidden \\\n  -g '!.git/**' \\\n  --head-limit 5\n```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == ["2: rg --head-limit"]


def test_scan_ignores_prose_and_head_pipes(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "rg --head-limit is named in prose here\n"
        "```bash\nrg 'x' \"$REPO_ROOT\" --type go | head -5\n```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == []



@pytest.mark.parametrize("line, hit", [
    ("gh pr checks 5 --json name,conclusion | jq '.[]'", "2: gh pr checks --json conclusion"),
    ("gh pr checks $PR --json=name,state,conclusion", "2: gh pr checks --json conclusion"),
    ("- CI result: `gh pr checks $PR --json name,state,conclusion`", "2: gh pr checks --json conclusion"),
    ("X=$(gh pr checks 5 --json status)", "2: gh pr checks --json status"),
])
def test_scan_catches_an_unknown_json_field(tmp_path, line, hit):
    doc = tmp_path / "doc.md"
    doc.write_text(f"```bash\n{line}\n```\n", encoding="utf-8")
    assert _scan(doc) == [hit]


def test_scan_accepts_known_json_fields(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```bash\ngh pr checks 5 --json name,bucket | jq '.[] | select(.bucket == \"fail\")'\n"
        "gh pr view 5 --json conclusion\n```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == []


@pytest.mark.parametrize("line, hit", [
    ("gh run view $RUN_ID --json jobs | jq '.jobs[] | select(.conclusion == \"FAILURE\")'",
     '2: gh run view .conclusion == "FAILURE"'),
    ("gh run list --json status | jq '.[] | select(.status == \"COMPLETED\")'",
     '2: gh run list .status == "COMPLETED"'),
    ("gh pr checks 5 --json state | jq '.[] | select(.state == \"failure\")'",
     '2: gh pr checks .state == "failure"'),
    ("gh pr checks 5 --json bucket | jq '.[] | select(.bucket == \"FAIL\")'",
     '2: gh pr checks .bucket == "FAIL"'),
    ("gh pr view 5 --json statusCheckRollup | jq '.statusCheckRollup[] | select(.conclusion == \"failure\")'",
     '2: gh pr view .conclusion == "failure"'),
    ("gh pr view 5 --json reviews | jq '.reviews[] | select(.state != \"approved\")'",
     '2: gh pr view .state != "approved"'),
])
def test_scan_catches_a_value_gh_never_prints(tmp_path, line, hit):
    doc = tmp_path / "doc.md"
    doc.write_text(f"```bash\n{line}\n```\n", encoding="utf-8")
    assert _scan(doc) == [hit]


def test_scan_checks_each_chained_command_against_its_own_values(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```bash\n"
        "gh run view 9 --json jobs | jq '.jobs[] | select(.conclusion == \"failure\")' && "
        "gh pr view 5 --json reviews | jq '.reviews[] | select(.state == \"approved\")'\n"
        "gh pr view 5 --json reviews | jq '.reviews[] | select(.state == \"APPROVED\")' && "
        "gh api repos/o/r/commits/x/check-runs | jq '.check_runs[] | select(.conclusion == \"success\")'\n"
        "```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == ['2: gh pr view .state == "approved"']


def test_scan_accepts_the_values_gh_prints(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```bash\n"
        "gh run view 9 --json jobs | jq '.jobs[] | select(.conclusion == \"failure\")'\n"
        "gh pr checks 5 --json state | jq '.[] | select(.state == \"FAILURE\")'\n"
        "gh pr view 5 --json reviews | jq '.reviews[] | select(.state == \"CHANGES_REQUESTED\")'\n"
        "gh pr view 5 --json statusCheckRollup | jq '[.statusCheckRollup[] | "
        "select(.conclusion == \"FAILURE\" or .conclusion == \"CANCELLED\")]'\n"
        "jq '.tasks[] | select(.status == \"working\")' track.json\n"
        "gh run list --json conclusion | jq '.[] | select(.conclusion == \"\")'\n"
        "```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == []


_JOBS = json.loads((REPO / "tests/fixtures/gh_json/run-view-jobs.json").read_text(encoding="utf-8"))


def test_recorded_job_values_are_in_the_table():
    fields = JSON_VALUES[("gh", "run", "view")]
    for job in _JOBS["jobs"]:
        for item in [job] + job["steps"]:
            assert item["conclusion"] in fields["conclusion"]
            assert item["status"] in fields["status"]


def _fix_develop_job_filter() -> str:
    """The jq program of the fenced `gh run view --json jobs` line in /fix-develop."""
    doc = REPO / "skills/fix-develop/SKILL.md"
    for _, line in _fenced_lines(doc):
        if line.startswith("gh run view") and "--json jobs" in line:
            return re.search(r"\| jq '([^']*)'", line).group(1)
    raise AssertionError("no gh run view --json jobs line in skills/fix-develop/SKILL.md")


def test_fix_develop_filter_compares_to_the_recorded_value():
    assert '.conclusion == "failure"' in _fix_develop_job_filter()


@pytest.mark.skipif(shutil.which("jq") is None, reason="jq not installed")
def test_fix_develop_filter_finds_the_failed_job():
    out = subprocess.run(
        ["jq", "-c", _fix_develop_job_filter()],
        input=json.dumps(_JOBS), capture_output=True, encoding="utf-8", errors="replace",
        check=True,
    ).stdout.splitlines()
    assert [json.loads(o) for o in out] == [{"name": "test 1/2", "conclusion": "failure"}]
