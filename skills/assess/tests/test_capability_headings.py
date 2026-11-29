"""Reader-facing headings say "capability", never "maturity" (#1644, part of #1344).

Covers the deterministic report rendered under the default model and each shipped profile, every
heading the fleet page's script can draw, and the headings and fold titles of the model-written
report template in ``skills/assess-findings/SKILL.md``.
"""
from __future__ import annotations

import re

import pytest

from assess_report import render_report
from assess_test_support import TOOLKIT_ROOT
from lib.fleet.fleet_page_assets import SCRIPT
from lib.profiles import profile_names, profile_path
from lib.scoring.level_tally import default_model, level_result
from lib.scoring.levels import load_levels
from test_assess_report import _full_ctx

FINDINGS_SKILL = TOOLKIT_ROOT / "skills" / "assess-findings" / "SKILL.md"
_WORD = re.compile(r"\bmaturity\b", re.I)


def _report_headings(model_name: str) -> list[str]:
    model = default_model() if model_name == "default" else load_levels(profile_path(model_name))
    report = render_report({**_full_ctx(), "level": level_result(model, {})}, "repo")
    return [line for line in report.splitlines() if line.startswith("#")]


@pytest.mark.parametrize("model_name", ["default", *profile_names()])
def test_no_report_heading_says_maturity_and_one_says_capability(model_name: str) -> None:
    headings = _report_headings(model_name)
    assert [h for h in headings if _WORD.search(h)] == []
    assert any("Capability" in h for h in headings)


def test_no_fleet_page_heading_says_maturity_and_one_says_capability() -> None:
    headings = re.findall(r"<h[1-6][^>]*>([^\"<]*)", SCRIPT)
    assert headings and [h for h in headings if _WORD.search(h)] == []
    assert "Capability by Step and practice" in headings


@pytest.mark.toolkit_repo
def test_no_report_template_heading_says_maturity() -> None:
    text = FINDINGS_SKILL.read_text(encoding="utf-8")
    template = text.split("**Report format**", 1)[1]
    headings = [line for line in template.splitlines() if line.startswith("#")]
    headings += re.findall(r"<summary>(.*?)</summary>", template)
    assert headings and [h for h in headings if _WORD.search(h)] == []


def test_the_guard_catches_a_maturity_heading() -> None:
    assert _WORD.search("## Maturity by practice") and not _WORD.search("## Capability by practice")
