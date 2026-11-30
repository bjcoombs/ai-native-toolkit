"""The PR review workflow's action pin and model-id guidance (issue #1795).

`claude-review.yml` holds write scopes and an OAuth token, so the action it
runs is pinned to a full commit sha with the release tag in a trailing
comment, never a movable tag such as `@v1`. Its prompt must not name a
newest Claude model family, which goes stale and invites the reviewer to
flag newer model ids as invalid.
"""
import re
from pathlib import Path
from typing import Any, Dict, List

import yaml  # required: the plugin contract job installs pyyaml

WORKFLOW = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "claude-review.yml"
ACTION = "anthropics/claude-code-action@"


def _action_steps() -> List[Dict[str, Any]]:
    doc: Dict[str, Any] = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return [s for job in doc["jobs"].values() for s in job.get("steps", [])
            if str(s.get("uses", "")).startswith(ACTION)]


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
