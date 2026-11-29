"""This repository's own CI secrets scan (#1798).

The scan must be one /assess reads as a guard, pinned to a commit and an image
digest, unable to pass on a scan error, and offline: verification would send
each match from a pull request to an outside service.
"""
from __future__ import annotations

import re

import pytest
from assess_test_support import TOOLKIT_ROOT
from lib.secrets_guard import scan_secrets_guard

pytestmark = pytest.mark.toolkit_repo  # reads the toolkit repository itself (#1649)

_WORKFLOW = TOOLKIT_ROOT / ".github" / "workflows" / "tests.yml"
_EXCLUDES = TOOLKIT_ROOT / ".github" / "secrets-scan-exclude.txt"


def _scan_step() -> str:
    text = _WORKFLOW.read_text(encoding="utf-8")
    steps = [s for s in re.split(r"(?m)^      - ", text) if "trufflesecurity/trufflehog@" in s]
    assert len(steps) == 1, "expected one secrets scan step in tests.yml"
    return steps[0]


def test_assess_reads_the_ci_secrets_scan() -> None:
    block = scan_secrets_guard(TOOLKIT_ROOT)
    assert block["configured"] is True
    assert ".github/workflows/tests.yml" in block["ci"]["files"]
    assert "trufflehog" in block["ci"]["tools"]
    assert block["enforcement"] == {"available": True, "present": True, "source": "ci"}


def test_scan_action_and_image_are_pinned() -> None:
    step = _scan_step()
    action = re.search(r"trufflesecurity/trufflehog@[0-9a-f]{40}\s+# v(\d+\.\d+\.\d+)", step)
    image = re.search(r"(?m)^\s+version: (\d+\.\d+\.\d+)@sha256:[0-9a-f]{64}\s*$", step)
    assert action is not None and image is not None
    assert action.group(1) == image.group(1), "move the action pin and the image digest together"
    dependabot = (TOOLKIT_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    assert "dependency-name: trufflesecurity/trufflehog" in dependabot


def test_scan_sends_nothing_out_and_fails_on_its_own_errors() -> None:
    args = re.search(r"(?m)^\s+extra_args: (.+)$", _scan_step())
    assert args is not None
    assert "--no-verification" in args.group(1).split()
    assert "--fail-on-scan-errors" in args.group(1).split()
    assert "--exclude-paths=.github/secrets-scan-exclude.txt" in args.group(1).split()


def test_excluded_paths_are_generated_assess_output_only() -> None:
    lines = _EXCLUDES.read_text(encoding="utf-8").splitlines()
    assert lines == [r"^\.assess/.*\.svg$"]
