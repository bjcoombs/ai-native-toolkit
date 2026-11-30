"""The PR review workflow's action pin, model-id guidance and job split.

`claude-review.yml` runs the action pinned to a full commit sha with the
release tag in a trailing comment, never a movable tag such as `@v1`
(issue #1795). Its prompt must not name a newest Claude model family, which
goes stale and invites the reviewer to flag newer model ids as invalid.

The model never holds a write token (issue #1796). The `review-model` job
reads the pull request with a read-only token and returns its review as
structured output; the `claude-review` job, with no model and no model
credential, applies it through `scripts/claude_review_post.py` and reports
the verdict. `claude-review` is the check name `merge_gate.py --review-check`
and `CLAUDE.md` key on, so it must be the job that posts: a green check means
the review was posted. These tests pin that split, since the review workflow
does not review a pull request that edits it.

The model's `gh api` reaches this repository's REST paths and GraphQL only
(issue #1849): the allow and deny rules are pinned, and every call that
`.github/claude-review/gh-commands.md` documents must pass them.
"""
import json
import re
from pathlib import Path
from typing import Any, Dict, List

import yaml  # required: the plugin contract job installs pyyaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOW = REPO / ".github" / "workflows" / "claude-review.yml"
SCHEMA = REPO / ".github" / "claude-review" / "review.schema.json"
INSTRUCTIONS = REPO / ".github" / "claude-review-instructions.md"
COMMANDS = REPO / ".github" / "claude-review" / "gh-commands.md"
ACTION = "anthropics/claude-code-action@"
MODEL_JOB, POST_JOB = "review-model", "claude-review"
CLAUDE_MD = REPO / "CLAUDE.md"
# `gh api` reaches this repository's REST paths and GraphQL only (issue #1849).
ALLOWED_TOOLS_ARG = (
    "Bash(gh api repos/${{ github.repository }}/*),Bash(gh api graphql *),"
    "Bash(gh issue view:*),Bash(gh search:*),Bash(gh issue list:*),"
    "Bash(gh pr checks:*),Bash(gh pr diff:*),Bash(gh pr view:*),Bash(gh pr list:*)"
)
ALLOWED_TOOLS = set(ALLOWED_TOOLS_ARG.split(","))
# Deny rules win over allow rules: no other host, no local file in a request,
# no file edits, no web access.
DISALLOWED_TOOLS_ARG = (
    "Bash(*--hostname*),Bash(*://*),Bash(*--repo*),Bash(* -R*),Bash(*GH_*),"
    "Bash(*=@*),Bash(*--input*),Edit,Write,NotebookEdit,WebFetch,WebSearch"
)


def _doc() -> Dict[str, Any]:
    doc: Dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc


def _jobs() -> Dict[str, Dict[str, Any]]:
    jobs: Dict[str, Dict[str, Any]] = _doc()["jobs"]
    return jobs


def _action_steps() -> List[Dict[str, Any]]:
    return [s for job in _jobs().values() for s in job.get("steps", [])
            if str(s.get("uses", "")).startswith(ACTION)]


def _job_text(name: str) -> str:
    return yaml.safe_dump(_jobs()[name])


def test_review_action_is_pinned_to_a_full_sha() -> None:
    steps = _action_steps()
    assert len(steps) == 1
    assert re.fullmatch(r"anthropics/claude-code-action@[0-9a-f]{40}", steps[0]["uses"]), "pin the action to a sha"


def test_review_action_pin_names_its_release_tag() -> None:
    lines = [ln for ln in WORKFLOW.read_text(encoding="utf-8").splitlines() if ACTION in ln and "uses:" in ln]
    assert len(lines) == 1
    assert re.search(r"@[0-9a-f]{40}\s+#\s*v\d+\.\d+\.\d+\s*$", lines[0]), "record the release tag in a comment"


def test_review_prompt_names_no_newest_model_family() -> None:
    prompt = _action_steps()[0]["with"]["prompt"]
    assert "latest Claude models" not in prompt
    assert not re.search(r"\b(Opus|Sonnet|Haiku) \d", prompt), "a named family goes stale"
    assert "do not flag Claude model ids as invalid" in " ".join(prompt.split())


# --- the split (#1796) -----------------------------------------------------------------

def test_the_workflow_grants_no_write_scope_at_the_top() -> None:
    assert _doc().get("permissions") == {"contents": "read"}


def test_the_model_job_holds_no_write_scope_and_no_oidc() -> None:
    perms = _jobs()[MODEL_JOB]["permissions"]
    assert all(v in ("read", "none") for v in perms.values()), perms
    assert "id-token" not in perms, "id-token: write lets the action mint a write-scoped app token"
    assert perms["pull-requests"] == "read"


def test_the_model_runs_on_the_read_only_job_token() -> None:
    (step,) = [s for s in _jobs()[MODEL_JOB]["steps"] if str(s.get("uses", "")).startswith(ACTION)]
    assert step["with"]["github_token"] == "${{ github.token }}"


def test_the_model_cannot_post() -> None:
    (step,) = _action_steps()
    args = step["with"]["claude_args"]
    assert "gh pr comment" not in args and "gh pr review" not in args
    assert "--json-schema" in args, "the review comes back as structured output"


def _tools_arg(flag: str) -> str:
    (step,) = _action_steps()
    m = re.search(r'%s "([^"]*)"' % re.escape(flag), step["with"]["claude_args"])
    assert m is not None, flag
    return m.group(1)


def test_the_allowed_tools_are_exactly_the_read_only_set() -> None:
    assert _tools_arg("--allowed-tools") == ALLOWED_TOOLS_ARG


def test_no_gh_api_rule_reaches_beyond_this_repository_or_graphql() -> None:
    """A wildcard `gh api` rule lets the model call any endpoint on any host (#1849)."""
    rules = _tools_arg("--allowed-tools").split(",")
    api = [r for r in rules if r.startswith("Bash(gh api")]
    assert api == ["Bash(gh api repos/${{ github.repository }}/*)", "Bash(gh api graphql *)"]
    assert not any(r.startswith("Bash(*") or r in ("Bash", "Bash(*)") for r in rules)


def test_the_disallowed_tools_shut_other_hosts_uploads_and_edits() -> None:
    assert _tools_arg("--disallowed-tools") == DISALLOWED_TOOLS_ARG
    deny = set(DISALLOWED_TOOLS_ARG.split(","))
    assert {"Bash(*--hostname*)", "Bash(*=@*)", "Bash(*--input*)"} <= deny
    assert {"Edit", "Write", "WebFetch"} <= deny


def _matches(rule: str, command: str) -> bool:
    """A `Bash(...)` rule's wildcard: `*` matches any run of characters, `:*` a word-bounded rest."""
    body = rule[len("Bash("):-1]
    if body.endswith(":*"):
        prefix = body[:-2]
        return command == prefix or command.startswith(prefix + " ")
    pattern = ".*".join(re.escape(part) for part in body.split("*"))
    return re.fullmatch(pattern, command, re.DOTALL) is not None


def _documented_gh_calls() -> List[str]:
    blocks = re.findall(r"```bash\n(.*?)```", COMMANDS.read_text(encoding="utf-8"), re.DOTALL)
    calls = []
    for block in blocks:
        # Only the trailing shell pipe comes off: a ` | ` inside a --jq filter stays,
        # since Claude Code's matcher sees the whole command.
        command = block.strip().removesuffix(" | base64 -d")
        calls.append(command.replace("{REPO}", "${{ github.repository }}"))
    return calls


def test_every_documented_gh_call_is_allowed_and_not_denied() -> None:
    allow = [r for r in ALLOWED_TOOLS if r.startswith("Bash(")]
    deny = [r for r in DISALLOWED_TOOLS_ARG.split(",") if r.startswith("Bash(")]
    calls = _documented_gh_calls()
    assert len(calls) >= 4
    for call in calls:
        assert any(_matches(r, call) for r in allow), call
        assert not any(_matches(r, call) for r in deny), call


def test_the_deny_rules_refuse_the_exfiltration_shapes() -> None:
    allow = [r for r in ALLOWED_TOOLS if r.startswith("Bash(")]
    deny = [r for r in DISALLOWED_TOOLS_ARG.split(",") if r.startswith("Bash(")]
    repo = "repos/${{ github.repository }}"
    for call in (
        f"gh api {repo}/pulls/1 --hostname example.invalid",
        "gh api graphql -F query=@secrets.txt",
        f"gh api {repo}/pulls/1 --input secrets.txt",
        "gh pr view 1 -R example.invalid/o/r",
        "gh pr view 1 --repo=example.invalid/o/r",
        "gh issue view https://example.invalid/o/r/issues/1",
        "GH_HOST=example.invalid gh pr view 1",
    ):
        assert any(_matches(r, call) for r in deny), call
    for call in ("gh api repos/other-owner/other-repo/pulls/1", "gh api https://example.invalid/x", "gh api user"):
        assert not any(_matches(r, call) for r in allow), call


def test_the_review_schema_is_loadable_and_safe_to_quote() -> None:
    text = SCHEMA.read_text(encoding="utf-8")
    schema = json.loads(text)
    assert "'" not in text, "the schema is passed inside single quotes"
    assert "$schema" not in schema, "Claude Code's validator does not load the draft meta-schema"
    assert set(schema["required"]) == {"summary", "event", "comments", "resolve_threads"}
    assert schema["additionalProperties"] is False
    assert schema["properties"]["event"]["enum"] == ["APPROVE", "COMMENT", "REQUEST_CHANGES"]


def test_the_final_status_is_on_the_posting_job() -> None:
    post = [s for s in _jobs()[POST_JOB]["steps"] if s.get("name") == "Report final status"]
    assert len(post) == 1 and post[0]["if"] == "always()"
    assert post[0] == _jobs()[POST_JOB]["steps"][-1], "the verdict is the last step"
    assert all(s.get("name") != "Report final status" for s in _jobs()[MODEL_JOB]["steps"])
    run = post[0]["run"]
    env = post[0]["env"]
    assert env["MODEL_RESULT"] == "${{ needs.%s.result }}" % MODEL_JOB
    assert env["MODEL_REASON"] == "${{ needs.%s.outputs.reason }}" % MODEL_JOB
    assert env["POSTED"] == "${{ steps.post.outcome }}"
    for cause in ('"$MODEL_RESULT" != "success"', '-n "$MODEL_REASON"', '"$REVIEW" != "true"', '"$POSTED" != "success"'):
        assert cause in run, cause
    assert "exit 1" in run


def test_the_posting_job_runs_when_the_model_job_failed_or_was_cancelled() -> None:
    """A skipped claude-review check passes merge_gate.py, so a cancelled run must report red."""
    condition = _jobs()[POST_JOB]["if"]
    assert "always()" in condition and "!cancelled()" not in condition and "success()" not in condition
    assert "needs." not in condition, "a failed model run must still reach the verdict"
    (verdict,) = [s for s in _jobs()[POST_JOB]["steps"] if s.get("name") == "Report final status"]
    assert '"$MODEL_RESULT" = "cancelled"' in verdict["run"]


def test_the_gated_check_name_is_the_posting_job() -> None:
    """merge_gate.py --review-check and CLAUDE.md read the check named claude-review."""
    assert "Re-review check name: claude-review" in CLAUDE_MD.read_text(encoding="utf-8")
    post = _jobs()[POST_JOB]
    assert post.get("name", POST_JOB) == "claude-review"
    assert post["needs"] == MODEL_JOB
    assert any("claude_review_post.py" in str(s.get("run", "")) for s in post["steps"])
    assert all(j.get("name", k) != "claude-review" for k, j in _jobs().items() if k != POST_JOB)


def test_the_model_run_verdict_reaches_the_posting_job() -> None:
    model = _jobs()[MODEL_JOB]
    (verdict,) = [s for s in model["steps"] if s.get("id") == "verdict"]
    assert verdict["if"] == "always()" and "exit 1" not in verdict["run"]
    assert model["outputs"]["reason"] == "${{ steps.verdict.outputs.reason }}"
    assert "is_error == false" in verdict["run"]


def test_the_review_reaches_the_post_job_as_an_artifact() -> None:
    model = _jobs()[MODEL_JOB]
    upload = [s for s in model["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(upload) == 1
    post = _jobs()[POST_JOB]
    download = [s for s in post["steps"] if str(s.get("uses", "")).startswith("actions/download-artifact@")]
    assert len(download) == 1
    assert upload[0]["with"]["name"] == download[0]["with"]["name"]
    assert "run_attempt" not in upload[0]["with"]["name"], "re-running the posting job finds the review"
    assert upload[0]["with"]["overwrite"] is True
    assert "review" in model["outputs"]


def test_only_the_post_job_writes_and_it_runs_no_model() -> None:
    post = _jobs()[POST_JOB]
    assert post["needs"] == MODEL_JOB
    assert post["permissions"] == {"contents": "read", "pull-requests": "write"}
    text = _job_text(POST_JOB)
    for sign in (ACTION, "secrets.", "claude_code_oauth_token", "ANTHROPIC", "--model", "claude -p"):
        assert sign not in text, sign
    assert "scripts/claude_review_post.py" in text


def test_both_jobs_check_out_the_default_branch_without_credentials() -> None:
    for name in (MODEL_JOB, POST_JOB):
        checkouts = [s for s in _jobs()[name]["steps"] if str(s.get("uses", "")).startswith("actions/checkout@")]
        assert checkouts, name
        for step in checkouts:
            assert step["with"]["ref"] == "${{ github.event.repository.default_branch }}", name
            assert step["with"]["persist-credentials"] is False, name


def test_the_instructions_send_the_review_to_structured_output() -> None:
    text = " ".join(INSTRUCTIONS.read_text(encoding="utf-8").split())
    assert "structured output" in text
    commands = COMMANDS.read_text(encoding="utf-8")
    for write in ("gh pr comment", "--method POST", "--method PATCH", "resolveReviewThread"):
        assert write not in commands, write
