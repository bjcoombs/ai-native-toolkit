"""Tests for the /assess dogfood golden baseline (Phase 0 of assess-dogfooded).

These guard the captured regression baseline itself: that the golden fixtures
are complete (every block the report's prose depends on is present), that the
normalization is idempotent and actually masks the volatile fields, and that the
loaders work. Part 3's decomposition parity test reuses `golden.normalize_*` and
`golden.load_*` from here - so a break in this scaffolding surfaces before the
decomposition work depends on it.
"""
from __future__ import annotations

import re
from pathlib import Path

import golden
import lib.keyhole.keyhole_signals as ks

# Blocks the report's prose sections read from run-context.json. The test
# strategy for task 1 names these explicitly: a golden missing any of them would
# let a decomposed pipeline silently drop a section and still "pass" parity.
EXPECTED_BLOCKS = (
    "derived_findings",
    "attention",
    "behaviour",
    "documentation",
    "understanding",
    "runtime",
    "structure",
    "test_focus",
    "coverage_report",
)


def test_golden_run_context_has_all_expected_blocks() -> None:
    ctx = golden.load_golden_run_context()
    for block in EXPECTED_BLOCKS:
        assert block in ctx, f"golden run-context missing {block!r}"


def test_golden_run_context_volatile_fields_are_normalized() -> None:
    ctx = golden.load_golden_run_context()
    assert ctx["plugin_version"] == golden.SENTINEL
    assert ctx["prior_plugin_version"] == golden.SENTINEL
    assert ctx["run_date"] == golden.SENTINEL
    mc = ctx["measured_commit"]
    assert mc["head_sha"] == golden.SENTINEL
    assert mc["committed_date"] == golden.SENTINEL
    # Structural fields survive normalization.
    assert mc["available"] is True


def test_golden_run_context_keeps_derived_findings_shape() -> None:
    """All eight keyhole findings present in fixed order - the contract the
    report's findings section and Part 1's deterministic surfacing rely on. The
    E1/E2 trust-axis findings (untrusted_hotspot, self_referential_tests) join
    the original six between unexplained_complexity and orphaned_understanding."""
    ctx = golden.load_golden_run_context()
    names = [f["name"] for f in ctx["derived_findings"]]
    assert names == [
        "hidden_coupling",
        "lying_map",
        "unexplained_complexity",
        "untrusted_hotspot",
        "self_referential_tests",
        "orphaned_understanding",
        "candidate_dead_weight",
        "refactor_boundary",
    ]


def test_golden_run_context_has_deterministic_keyhole_products() -> None:
    """Part 1 adds three deterministic report-skeleton products to the bus: the
    pre-rendered findings markdown, the keyhole readiness summary (reported
    alongside the 0-8 score), and the mandatory attention-derived Top-3
    actions."""
    ctx = golden.load_golden_run_context()
    assert ctx["findings_markdown"].startswith(
        "## Cross-Layer Findings (Keyhole Readiness)"
    )
    assert set(ctx["keyhole_summary"]) == {
        "concerns", "safe_zones", "total_concerns", "summary_text"
    }
    assert isinstance(ctx["prescribed_actions"], list)


def test_normalize_run_context_is_idempotent() -> None:
    ctx = golden.load_golden_run_context()
    assert golden.normalize_run_context(ctx) == ctx


def test_normalize_run_context_does_not_mutate_input() -> None:
    ctx = {"plugin_version": "9.9.9", "measured_commit": {"head_sha": "abc", "available": True}}
    snapshot = {"plugin_version": "9.9.9", "measured_commit": {"head_sha": "abc", "available": True}}
    golden.normalize_run_context(ctx)
    assert ctx == snapshot


def test_golden_report_has_normalized_provenance() -> None:
    report = golden.load_golden_report()
    assert f"_Generated {golden.SENTINEL}._" in report
    assert f"- **Measured at commit:** {golden.SENTINEL}" in report
    # The report still carries its substantive sections (the scorecard table
    # now lives inside the 📊 fold rather than under a bare ## AI Readiness).
    assert "## Top 3 Actions" in report
    assert "Full scorecard" in report
    assert "| Layer | What it asks |" in report


def test_normalize_report_is_idempotent() -> None:
    report = golden.load_golden_report()
    assert golden.normalize_report(report) == report


def test_report_has_single_cross_layer_findings_heading() -> None:
    """The 'Cross-Layer Findings (Keyhole Readiness)' heading appears exactly
    once: `findings_markdown` owns it, and the report writer places framing
    prose directly under it instead of adding a duplicate framing heading
    (issue #164)."""
    report = golden.load_golden_report()
    assert report.count("Cross-Layer Findings (Keyhole Readiness)") == 1


def test_load_bearing_surface_is_outside_folds() -> None:
    """The two-audience report keeps a short, picture-led human surface while
    keeping every verbose section present in the raw markdown inside collapsed
    <details> folds (an agent reading the file still sees all of it).

    A section-ablation A/B established the split: the headline and the
    Top 3 Actions are necessary (folding the Top 3 made a fresh agent act on
    the wrong item), so they must stay on the visible surface; the verbose
    scorecard / findings / framing are foldable. This guard fails loudly if that
    split ever regresses in either direction.
    """
    report = golden.load_golden_report()
    surface, sep, folded = report.partition("<details>")
    assert sep, "report must contain at least one <details> fold"

    # Essential: must be on the default-visible surface, never folded.
    assert "## Top 3 Actions" in surface
    assert surface.startswith("# Codebase Assessment") and "**Step 3 · " in surface
    assert "Verified practices: " in surface  # a frozen oracle: the label before #844
    # The two SVG snapshots carry the human value up top.
    assert surface.count("![") >= 2

    # Foldable verbose detail must live inside a fold, never on the surface.
    for marker in (
        "| Layer | What it asks |",          # the 9-layer scorecard table
        "## Cross-Layer Findings",            # the keyhole findings block
        "How to read this report",            # the framing/method preamble
    ):
        assert marker not in surface, f"{marker!r} leaked onto the visible surface"
        assert marker in folded, f"{marker!r} missing from the folded detail"


def test_opening_summary_is_bespoke_not_boilerplate() -> None:
    """The first thing a human reads (the line under the headline) must be
    a bespoke, strength-led summary of *this* run - not the old fixed caveat that
    printed identically under every score. The non-verdict reassurance still
    lives in the 'How to read' fold; it must not lead the report.
    """
    report = golden.load_golden_report()
    surface, _, folded = report.partition("<details>")
    boilerplate = "This is an improvement roadmap, not a verdict"
    assert boilerplate not in surface, (
        "the fixed 'not a verdict' caveat must not lead the report - the opening "
        "is a bespoke, strength-led summary"
    )
    assert boilerplate in folded, "the non-verdict framing should remain in the 'How to read' fold"


_TEMPLATE = Path(__file__).resolve().parents[2] / "assess-findings" / "SKILL.md"


def _template_surface() -> str:
    """The findings template's report, up to its first fold."""
    report = _TEMPLATE.read_text(encoding="utf-8").split("```markdown\n", 1)[1]
    return report.split("\n<details>\n", 1)[0]


def test_the_template_surface_pastes_the_card_once_and_no_other_summary() -> None:
    """#1252: above the first fold the model pastes one block, the top card. The Since Last
    Run list, the headline lines, the model-written summary paragraph, the short not-a-verdict
    line and the "Agents start here" preamble all restated the card; the golden report above
    predates the card and keeps them."""
    surface = _template_surface()
    assert surface.count("<paste ") == 1 and "<paste `headline.summary_markdown`" in surface
    for retired in ("## Since Last Run", "since_last_run.markdown", "headline.markdown",
                    "Agents start here", "Bespoke summary", "A readiness snapshot"):
        assert retired not in surface, retired
    # the actions.json pointer lives in the machine-readable fold
    machine = _TEMPLATE.read_text(encoding="utf-8").split("Machine-readable data (for agents)", 1)[1]
    assert "`.assess/actions.json`" in machine.split("</details>", 1)[0]


def test_the_template_sections_follow_the_card_in_order() -> None:
    """#1252: no section holds the card or the coverage lines; the visible sections follow it.
    A profile's lead decisions, when it names any, are the first of them (#1825)."""
    headings = [line for line in _template_surface().splitlines() if line.startswith("## ")]
    assert headings == ["## Decisions that lead", "## Top 3 Actions", "## Says one thing, does another", "## Snapshots"]


def _template_report() -> str:
    """The findings template's whole report: its ``markdown`` fence, inner fences included."""
    lines, inner = [], False
    for line in _TEMPLATE.read_text(encoding="utf-8").split("```markdown\n", 1)[1].splitlines():
        if line.startswith("```"):
            if not inner and line == "```":
                break
            inner = not inner
        lines.append(line)
    return "\n".join(lines)


SNAPSHOT_SVGS = ("complexity-heatmap", "doc-graph", "step-ladder", "evidence-waffle", "tag-profile",
                 "package-map", "doc-drift", "review-strip")


def test_assess_report_md_links_each_svg_and_inlines_no_svg_or_script() -> None:
    """#1364 (#1365's scope): only the generated HTML pages inline diagrams with the tooltip
    helper; ``assess-report.md`` keeps a relative image link per snapshot, since GitHub strips
    inline SVG and scripts from markdown. Checked on the template and the golden report."""
    template = _template_report()
    for svg in SNAPSHOT_SVGS:
        assert f"](./{svg}.svg)](./{svg}.svg)" in template, svg
    for name, report in (("template", template), ("golden", golden.load_golden_report())):
        assert re.search(r"<svg[\s>]|<script[\s>]", report, re.I) is None, name
    golden_report = golden.load_golden_report()
    for svg in ("complexity-heatmap", "doc-graph"):
        assert "[![" in golden_report and f"](./{svg}.svg)](./{svg}.svg)" in golden_report, svg


def test_mutation_caveat_present_when_mutation_not_run() -> None:
    """The golden is a mutation-not-run snapshot, so the deterministic
    MUTATION_CAVEAT line appears above the fold: Layer 6 (Coverage) is capped at
    Partial and truth-pressure is unproven (task 8 data). It renders only when
    mutation did not run - keyed on mutation_not_run_cap.applies / mutation_run.
    """
    report = golden.load_golden_report()
    surface, sep, _ = report.partition("<details>")
    assert sep
    assert (
        "Mutation testing was not run. Layer 6 (Coverage) is capped at Partial "
        "and truth-pressure remains unproven." in surface
    )


def test_golden_has_structure_drift_block_with_both_tiers() -> None:
    """The captured baseline carries the structure_drift block (Tier 0 + Tier 1).

    This repo declares an ownership map (the lib README seam doc + the README
    cross-links), so Tier 0 is available; the static import graph exists, so
    Tier 1 is available too. The block's shape is pinned here so a future
    pipeline change that drops or reshapes it fails loudly.
    """
    ctx = golden.load_golden_run_context()
    assert "structure_drift" in ctx, "golden run-context missing structure_drift"
    sd = ctx["structure_drift"]

    t0 = sd["tier_0"]
    assert t0["available"] is True
    assert isinstance(t0["empty_ownership_patterns"], list)
    assert isinstance(t0["total_patterns"], int)
    assert isinstance(t0["matched_patterns"], int)
    # Every empty-pattern row has the documented {pattern, declared_in, owners}.
    for row in t0["empty_ownership_patterns"]:
        assert set(row) == {"pattern", "declared_in", "owners"}

    t1 = sd["tier_1"]
    assert t1["available"] is True
    for key in (
        "human_grouped_static_splits",
        "human_split_static_fuses",
        "human_grouped_never_cochange",
        "human_split_but_cochange",
        "human_static_agree",
        "human_cochange_agree",
    ):
        assert isinstance(t1[f"{key}_count"], int)
    assert t1["seam_allowlist_applied"] is True
    assert isinstance(t1["allowlist_pairs_count"], int)


def test_golden_structure_drift_tier1_has_no_false_positive_seam() -> None:
    """After the seam allowlist this repo surfaces no hidden-coupling seam.

    The documented seams (lib<->tests, build<->skills) are absorbed by the
    allowlist, and the version hot-file's repo-wide couplings don't recur as a
    directory pair - so the drift-derived hidden_coupling contribution is empty.
    The captured derived hidden_coupling finding therefore carries only the
    pre-existing containment-derived directories, never a drift false positive.
    """
    ctx = golden.load_golden_run_context()
    hc = next(f for f in ctx["derived_findings"] if f["name"] == "hidden_coupling")
    # The version-hot-file directory must never appear as a hidden-coupling seam.
    assert ".claude-plugin" not in hc["paths"]


def test_golden_run_context_has_test_focus_and_coverage_shape() -> None:
    """The focus-funnel blocks the report's 'Where to focus testing' table reads:
    a ranked `test_focus` list and the `coverage_report` provenance. Pinned here
    so a pipeline change that drops or reshapes either fails loudly."""
    ctx = golden.load_golden_run_context()

    tf = ctx["test_focus"]
    assert tf["available"] is True
    assert isinstance(tf["coverage_present"], bool)
    assert tf["total_focus_targets"] == len(tf["entries"])
    assert tf["entries"], "golden test_focus must carry entries to exercise the table"
    for entry in tf["entries"]:
        assert set(entry) == {
            "path", "risk_band", "test_signal",
            "hollow_heuristic_kinds", "suggested_action",
        }
        assert entry["risk_band"] in {"high", "medium", "low"}
        assert entry["test_signal"] in {
            "no_covering_test", "covered_but_hollow",
            "unknown_no_coverage", "covered_clean", "unsupported",
            "sibling_test_only",
        }
        # The orchestrator always passes repo_root, so the no-repo_root degrade
        # can no longer reach the golden.
        assert entry["test_signal"] != "unknown_no_coverage"
        assert entry["suggested_action"] in {
            "add_tests", "strengthen_assertions", "measure_coverage", "none",
        }

    cov = ctx["coverage_report"]
    assert isinstance(cov["available"], bool)
    assert "source" in cov


def test_report_renders_where_to_focus_testing_table() -> None:
    """The report renders the focus read inside a fold: the section heading, the
    File|Risk|Test Signal|Suggested Action columns, and at least one mapped row.
    The raw `test_focus` signal values must NOT leak - they are mapped to the
    human-readable labels."""
    report = golden.load_golden_report()
    surface, sep, folded = report.partition("<details>")
    assert sep

    assert "#### Where to focus testing" in folded
    assert "| File | Risk | Test Signal | Suggested Action |" in folded
    # The golden is a no-coverage run with repo_root passed (the orchestrator
    # always passes it), so no row can carry the Unknown label; every hot file in
    # this repo has a conventionally named test file.
    assert "Test file present, coverage unmeasured" in folded
    assert "Measure coverage" in folded
    assert "Unknown (no coverage)" not in report
    # Raw schema values must be mapped, never rendered verbatim into the table.
    assert "sibling_test_only" not in report
    assert "measure_coverage" not in report
    assert "unknown_no_coverage" not in report
    assert "add_tests" not in report
    # The verbose section lives in a fold, never on the human surface.
    assert "Where to focus testing" not in surface


def test_report_always_explains_hatching() -> None:
    """The always-present hatching explainer kills the silent-absence problem:
    this golden is a mutation-not-run snapshot, so the report states the hatching
    is absent and why, rather than leaving a green-but-unverified treemap to read
    as safe."""
    report = golden.load_golden_report()
    assert "No hatching visible - mutation analysis was not run." in report
    assert "accept the mutation offer to enable it." in report


def test_report_has_coverage_provenance_line() -> None:
    """The coverage provenance line states whether the test signals rest on a
    real coverage report or on heuristics alone. The golden has no report, so it
    must read 'none found'."""
    report = golden.load_golden_report()
    assert "Coverage data: none found - test signals are heuristic-only." in report


def test_agent_assess_block_is_not_duplicated() -> None:
    """The 'read the .assess/ directory' block is for agents and belongs only in
    the Machine-readable fold - it used to also appear in the Strengths fold.
    """
    report = golden.load_golden_report()
    assert report.count("the `.assess/` directory is actionable feedback written for you") == 1


def test_golden_attention_tie_break_order() -> None:
    """The stored attention rows agree with the tie-break key, and no
    non-hotspot row sits directly above a hotspot row of equal score. The
    golden's rows are five score-1 hidden_coupling directories (none a hotspot),
    so this pins the coupling arm only: skills/assess/tests (containment 0.0357)
    stays last and the stored order did not move. The marker arm is covered by
    the unit tests; run-context carries no marker scan to feed it here."""
    ctx = golden.load_golden_run_context()
    rows = ctx["attention"]
    assert rows
    tie_break = ks.attention_tie_break(ctx["stats_summary"], None, ctx["behaviour"])
    assert rows == sorted(rows, key=tie_break.key)
    hot = {h["path"] for h in ctx["stats_summary"]["top_hotspots"]}
    for above, below in zip(rows, rows[1:]):
        if above["score"] == below["score"]:
            assert above["path"] in hot or below["path"] not in hot
