"""The deterministic report's fixed section menu, which a lens composes (assess_report.SECTION_RENDERERS, #1698).

Pins that the menu is the lens menu (``lib/lenses.SECTION_IDS``), that the default order renders
the report as it was, and that a section left out is absent while the rest keep the order named.
"""
from __future__ import annotations

from assess_report import SECTION_RENDERERS, render_report
from lib.lenses import SECTION_IDS
from test_assess_report import _full_ctx


def test_the_section_menu_is_the_lens_menu_and_renders_the_report_in_order() -> None:
    assert tuple(SECTION_RENDERERS) == SECTION_IDS
    ctx = _full_ctx()
    assert render_report(ctx, "repo", sections=SECTION_IDS) == render_report(ctx, "repo")


def test_a_section_left_out_is_absent_and_the_rest_keep_their_order() -> None:
    ctx = _full_ctx()
    report = render_report(ctx, "repo", sections=("card", "keyhole", "metrics", "measured"))
    headings = [line for line in report.splitlines() if line.startswith("## ")]
    assert headings[:3] == ["## Keyhole Readiness", "## Cross-Practice Findings (Keyhole Readiness)",
                            "## Metrics Dashboard"]
    assert "## Catalogue Coverage" not in report and "## Changes Since Last Run" not in report
    assert report.startswith("# Deterministic Assessment Snapshot: repo\n\n_Generated 2026-06-01")
    assert "_Deterministic portion of the assessment" in report
