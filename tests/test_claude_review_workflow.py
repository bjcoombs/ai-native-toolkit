"""The PR review workflow's action pin, model-id guidance and job split.

`claude-review.yml` runs the action pinned to a full commit sha with the
release tag in a trailing comment, never a movable tag such as `@v1`
(issue #1795). Its prompt must not name a newest Claude model family, which
goes stale and invites the reviewer to flag newer model ids as invalid.

The model never holds a write token (issue #1796). The `claude-review` job
reads the pull request with a read-only token and returns its review as
structured output; the `post-review` job, with no model and no model
credential, applies it through `scripts/claude_review_post.py`. These tests
pin that split, since the review workflow does not review a pull request
that edits it.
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
    perms = _jobs()["claude-review"]["permissions"]
    assert all(v in ("read", "none") for v in perms.values()), perms
    assert "id-token" not in perms, "id-token: write lets the action mint a write-scoped app token"
    assert perms["pull-requests"] == "read"


def test_the_model_runs_on_the_read_only_job_token() -> None:
    (step,) = [s for s in _jobs()["claude-review"]["steps"] if str(s.get("uses", "")).startswith(ACTION)]
    assert step["with"]["github_token"] == "${{ github.token }}"


def test_the_model_cannot_post() -> None:
    (step,) = _action_steps()
    args = step["with"]["claude_args"]
    assert "gh pr comment" not in args and "gh pr review" not in args
    assert "--json-schema" in args, "the review comes back as structured output"


def test_the_review_schema_is_loadable_and_safe_to_quote() -> None:
    text = SCHEMA.read_text(encoding="utf-8")
    schema = json.loads(text)
    assert "'" not in text, "the schema is passed inside single quotes"
    assert "$schema" not in schema, "Claude Code's validator does not load the draft meta-schema"
    assert set(schema["required"]) == {"summary", "event", "comments", "resolve_threads"}
    assert schema["additionalProperties"] is False
    assert schema["properties"]["event"]["enum"] == ["APPROVE", "COMMENT", "REQUEST_CHANGES"]


def test_the_final_status_check_stays_on_the_model_job() -> None:
    names = [s.get("name") for s in _jobs()["claude-review"]["steps"]]
    assert "Report final status" in names
    assert all(s.get("name") != "Report final status" for s in _jobs()["post-review"]["steps"])


def test_the_review_reaches_the_post_job_as_an_artifact() -> None:
    model = _jobs()["claude-review"]
    upload = [s for s in model["steps"] if str(s.get("uses", "")).startswith("actions/upload-artifact@")]
    assert len(upload) == 1
    post = _jobs()["post-review"]
    download = [s for s in post["steps"] if str(s.get("uses", "")).startswith("actions/download-artifact@")]
    assert len(download) == 1
    assert upload[0]["with"]["name"] == download[0]["with"]["name"]
    assert "review" in model["outputs"]


def test_only_the_post_job_writes_and_it_runs_no_model() -> None:
    post = _jobs()["post-review"]
    assert post["needs"] == "claude-review"
    assert post["permissions"] == {"contents": "read", "pull-requests": "write"}
    text = _job_text("post-review")
    for sign in (ACTION, "secrets.", "claude_code_oauth_token", "ANTHROPIC", "--model", "claude -p"):
        assert sign not in text, sign
    assert "scripts/claude_review_post.py" in text


def test_both_jobs_check_out_the_default_branch_without_credentials() -> None:
    for name in ("claude-review", "post-review"):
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
