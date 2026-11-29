"""Tests for the deterministic report renderer (assess_report.py).

The renderer is the frozen harness: same context in, same Markdown out, no LLM.
These tests pin its template substitution, the section renderers (hotspots,
keyhole summary, findings, diff), the conditional fallbacks, and the honest
boundary - it must NOT reproduce the LLM-only 0-8 score or Top 3 Actions.
"""
from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from assess_report import (
    _fmt,
    _render_commit_note,
    format_structure_drift_findings,
    load_context,
    main,
    render_diff_section,
    render_exclusion_disclosure,
    render_findings_section,
    render_generated_disclosure,
    render_hotspots_table,
    render_keyhole_summary,
    render_report,
)


def _full_ctx() -> dict:
    """A realistic, non-normalised run-context with every section populated."""
    return {
        "run_date": "2026-06-01",
        "plugin_version": "1.22.0",
        "measured_commit": {
            "available": True,
            "head_short": "abc1234",
            "head_sha": "abc1234def5678",
            "subject": "feat: add the thing",
            "dirty": False,
            "behind": 0,
        },
        "prior_stats_exists": True,
        "diff_reliable": True,
        "diff_version_note": None,
        "stats_summary": {
            "files_scored": 58,
            "loc": {"max": 761.0, "p50": 132.5, "p95": 483.65, "total": 10428},
            "ccn": {"max": 169.0, "p50": 31.0, "p95": 107.35, "basis": "file-aggregate"},
            "top_hotspots": [
                {"path": "scripts/assess_core.py", "loc": 493, "ccn": 106.0, "commits": 14},
                {"path": "lib/docs/doc_graph.py", "loc": 514, "ccn": 169.0, "commits": 7},
            ],
        },
        "diff": {"graduated": 1, "regressed": 1, "new": 1, "persistent": 1},
        "diff_detail": {
            "graduated": [{"path": "old/file.py", "ccn_delta": 0, "loc_delta": 0}],
            "new": [{"path": "new/file.py", "ccn_delta": 0, "loc_delta": 0}],
            "regressed": [{"path": "hot/file.py", "ccn_delta": 12, "loc_delta": 60}],
            "persistent": [{"path": "stable/file.py", "ccn_delta": 0, "loc_delta": 0}],
        },
        "doc_staleness": {"churn_window": "commits (last 12mo)", "available": True},
        "keyhole_summary": {
            "concerns": [{"name": "hidden_coupling", "count": 5}],
            "safe_zones": 1,
            "total_concerns": 5,
            "summary_text": "5 structural notes (5 hidden coupling), 1 safe zone.",
        },
        "findings_markdown": (
            "## Cross-Practice Findings (Keyhole Readiness)\n\n"
            "### hidden_coupling\n\n"
            "Action: investigate the seam\n\n"
            "Paths:\n- scripts\n- scripts/tests\n"
        ),
        "prescribed_actions": [
            {"path": "scripts", "action": "investigate the seam",
             "findings": ["hidden_coupling"], "rank": 1},
        ],
        "structure_drift": _structure_drift_block(),
    }


def _structure_drift_block() -> dict:
    """A populated structure_drift block: Tier 0 empty globs + Tier 1 counts."""
    return {
        "tier_0": {
            "available": True,
            "total_patterns": 30,
            "matched_patterns": 8,
            "empty_ownership_patterns": [
                {"pattern": "../skills/marathon/SKILL.md",
                 "declared_in": "commands/README.md::Workflow",
                 "owners": []},
                {"pattern": "./assess/SKILL.md",
                 "declared_in": "skills/README.md::Portable",
                 "owners": ["@platform-team"]},
            ],
        },
        "tier_1": {
            "available": True,
            "human_grouped_static_splits_count": 6582,
            "human_split_static_fuses_count": 0,
            "human_grouped_never_cochange_count": 6636,
            "human_split_but_cochange_count": 6,
            "human_static_agree_count": 56,
            "human_cochange_agree_count": 2,
            "seam_allowlist_applied": True,
            "allowlist_pairs_count": 2,
        },
    }


def _minimal_ctx() -> dict:
    """The thinnest valid context: first run, no hotspots, no findings."""
    return {
        "run_date": "2026-06-01",
        "plugin_version": "1.22.0",
        "prior_stats_exists": False,
        "stats_summary": {"files_scored": 0, "loc": {}, "ccn": {}, "top_hotspots": []},
    }


# --------------------------------------------------------------------------
# _fmt
# --------------------------------------------------------------------------

def test_fmt_none_is_question_mark() -> None:
    assert _fmt(None) == "?"


def test_fmt_whole_float_drops_decimal() -> None:
    assert _fmt(493.0) == "493"


def test_fmt_fractional_float_one_decimal() -> None:
    out = _fmt(107.35)
    assert out.startswith("107.")
    assert len(out.split(".")[1]) == 1


def test_fmt_int_passthrough() -> None:
    assert _fmt(14) == "14"


# --------------------------------------------------------------------------
# Full render
# --------------------------------------------------------------------------

def test_full_render_has_all_sections() -> None:
    report = render_report(_full_ctx(), "ai-native-toolkit")
    assert "# Deterministic Assessment Snapshot: ai-native-toolkit" in report
    assert "## Metrics Dashboard" in report
    assert "### Top Hotspots" in report
    assert "## Keyhole Readiness" in report
    assert "## Changes Since Last Run" in report
    # No unsubstituted placeholders leaked.
    assert "$" not in report


# --------------------------------------------------------------------------
# Config-exclusion disclosure
# --------------------------------------------------------------------------


def test_exclusion_disclosure_renders_when_findings_suppressed() -> None:
    disclosure = render_exclusion_disclosure({
        "excluded_by_config": {
            "dirs": ["vendor"], "patterns": ["*.gen.py"],
            "affected_finding_paths": ["vendor/x.py", "a.gen.py"], "count": 2,
        }
    })
    assert "2 findings suppressed by config excludes" in disclosure
    assert "dirs: vendor" in disclosure
    assert "patterns: *.gen.py" in disclosure


def test_exclusion_disclosure_empty_without_excludes() -> None:
    assert render_exclusion_disclosure({}) == ""
    assert render_exclusion_disclosure(
        {"excluded_by_config": {"dirs": [], "patterns": [], "count": 0}}
    ) == ""


def test_archive_paths_excluded_disclosed_in_report() -> None:
    """Archive paths left out of attention are named under the keyhole summary."""
    disclosure = render_exclusion_disclosure({
        "excluded_as_archive": {
            "affected_finding_paths": ["docs/archive/PLAN.md"], "count": 1,
        }
    })
    assert disclosure == (
        "_1 archived path left out of the attention list: docs/archive/PLAN.md._"
    )
    both = render_exclusion_disclosure({
        "excluded_by_config": {"dirs": ["vendor"], "patterns": [], "count": 1},
        "excluded_as_archive": {"affected_finding_paths": ["a/attic/x.py", "b/archive/y.py"],
                                "count": 2},
    })
    assert both.split("\n\n") == [
        "_1 finding suppressed by config excludes (dirs: vendor; patterns: none)._",
        "_2 archived paths left out of the attention list: a/attic/x.py, b/archive/y.py._",
    ]
    assert render_exclusion_disclosure(
        {"excluded_as_archive": {"affected_finding_paths": [], "count": 0}}
    ) == ""
    many = [f"archive/f{i}.py" for i in range(7)]
    capped = render_exclusion_disclosure(
        {"excluded_as_archive": {"affected_finding_paths": many, "count": 7}}
    )
    assert capped == (
        "_7 archived paths left out of the attention list: archive/f0.py, "
        "archive/f1.py, archive/f2.py, archive/f3.py, archive/f4.py +2 more._"
    )


def test_pruned_finding_paths_disclosed_in_report() -> None:
    """Dead git-history paths dropped from the findings are named, capped at five."""
    assert render_exclusion_disclosure(
        {"pruned_finding_paths": {"paths": ["gone"], "count": 1}}
    ) == (
        "_1 git-history path no longer exists and was left out of the findings: gone._"
    )
    assert render_exclusion_disclosure(
        {"pruned_finding_paths": {"paths": [], "count": 0}}
    ) == ""
    many = [f"gone/d{i}" for i in range(6)]
    assert render_exclusion_disclosure(
        {"pruned_finding_paths": {"paths": many, "count": 6}}
    ).endswith("gone/d3, gone/d4 +1 more._")

def test_report_includes_exclusion_disclosure() -> None:
    ctx = _full_ctx()
    ctx["excluded_by_config"] = {
        "dirs": ["vendor"], "patterns": [],
        "affected_finding_paths": ["vendor/x.py"], "count": 1,
    }
    report = render_report(ctx, "demo")
    assert "1 finding suppressed by config excludes" in report
    # It sits in the Keyhole Readiness section, right after the summary line.
    assert report.index("Keyhole Readiness") < report.index("suppressed by config")


def test_report_no_disclosure_line_when_no_excludes() -> None:
    report = render_report(_full_ctx(), "demo")
    assert "suppressed by config excludes" not in report


def test_full_render_metrics_values() -> None:
    report = render_report(_full_ctx(), "demo")
    assert "**Files scored:** 58" in report
    assert "**Total LOC:** 10428" in report
    assert "p95 LOC 483" in report
    assert "max 761" in report
    assert "p95 CCN 107" in report
    assert "max 169" in report
    assert "**Churn window:** commits (last 12mo)" in report


def test_churn_window_carries_degenerate_caveat() -> None:
    """Issue #172: when the run-context flags a degenerate churn history, the
    churn-window line carries a 'snapshot / no usable history' caveat so the
    score line isn't read as backed by a live churn signal."""
    ctx = _full_ctx()
    ctx["churn_degenerate"] = True
    report = render_report(ctx, "demo")
    assert "snapshot / no usable history, churn signal flat" in report

    # Default (no flag) leaves the line clean - no regression for real histories.
    clean = render_report(_full_ctx(), "demo")
    assert "**Churn window:** commits (last 12mo)" in clean
    assert "snapshot / no usable history" not in clean


def test_full_render_substitute_is_strict() -> None:
    # render_report must not raise on a fully populated context.
    render_report(_full_ctx(), "demo")


def test_minimal_render_uses_fallbacks() -> None:
    report = render_report(_minimal_ctx(), "tiny")
    assert "_No hotspots identified._" in report
    assert "_No cross-practice findings recorded._" in report
    assert "_Keyhole readiness summary unavailable._" in report
    assert "first recorded snapshot" in report
    assert "$" not in report


# --------------------------------------------------------------------------
# Hotspots table
# --------------------------------------------------------------------------

def test_hotspots_table_empty_fallback() -> None:
    assert render_hotspots_table({"stats_summary": {"top_hotspots": []}}) == \
        "_No hotspots identified._"


def test_hotspots_table_rows_and_header() -> None:
    out = render_hotspots_table(_full_ctx())
    assert "| Path | LOC | CCN | Commits |" in out
    assert "| `scripts/assess_core.py` | 493 | 106 | 14 |" in out
    assert "| `lib/docs/doc_graph.py` | 514 | 169 | 7 |" in out


def test_hotspots_table_missing_metric_renders_question_mark() -> None:
    ctx = {"stats_summary": {"top_hotspots": [{"path": "x.py"}]}}
    out = render_hotspots_table(ctx)
    assert "| `x.py` | ? | ? | ? |" in out


def test_hotspots_table_caps_at_ten_rows() -> None:
    hotspots = [{"path": f"f{i}.py", "loc": 1, "ccn": 1, "commits": 1} for i in range(25)]
    out = render_hotspots_table({"stats_summary": {"top_hotspots": hotspots}})
    # 2 header lines + 10 data rows.
    assert len(out.splitlines()) == 12
    assert "f9.py" in out
    assert "f10.py" not in out


# --------------------------------------------------------------------------
# Keyhole summary + findings
# --------------------------------------------------------------------------

def test_keyhole_summary_consumed_verbatim() -> None:
    out = render_keyhole_summary(_full_ctx())
    assert out == "5 structural notes (5 hidden coupling), 1 safe zone."


def test_keyhole_summary_missing_fallback() -> None:
    assert render_keyhole_summary({}) == "_Keyhole readiness summary unavailable._"


def test_findings_section_verbatim() -> None:
    out = render_findings_section(_full_ctx())
    assert out.startswith("## Cross-Practice Findings (Keyhole Readiness)")
    assert "### hidden_coupling" in out
    assert "Action: investigate the seam" in out


def test_findings_section_empty_fallback() -> None:
    # the section keeps its heading above the fallback line (#1253)
    empty = "## Cross-Practice Findings (Keyhole Readiness)\n\n_No cross-practice findings recorded._"
    assert render_findings_section({"findings_markdown": "   "}) == empty
    assert render_findings_section({}) == empty


# --------------------------------------------------------------------------
# Diff section
# --------------------------------------------------------------------------

def test_diff_no_prior_run() -> None:
    out = render_diff_section({"prior_stats_exists": False})
    assert "No prior run to compare against" in out


def test_diff_unreliable_is_suppressed_with_note() -> None:
    ctx = {
        "prior_stats_exists": True,
        "diff_reliable": False,
        "diff_version_note": "prior stats from plugin 1.10.0, current 1.22.0",
    }
    out = render_diff_section(ctx)
    assert out.startswith("_Diff suppressed:")
    assert "1.10.0" in out


def test_diff_unreliable_without_note_falls_back() -> None:
    out = render_diff_section({"prior_stats_exists": True, "diff_reliable": False})
    assert "not comparable" in out


def test_diff_major_bump_renders_trend_reset_disclosure() -> None:
    """A MAJOR version bump renders an explicit trend-reset line, distinct from a
    plain suppression, so a voided diff isn't misread as an unchanged run."""
    ctx = {
        "prior_stats_exists": True,
        "diff_reliable": False,
        "diff_trend_reset": True,
        "diff_version_note": "major version changed 1.54.1->2.0.0",
    }
    out = render_diff_section(ctx)
    assert out.startswith("_Trend baseline reset:")
    assert "major version changed 1.54.1->2.0.0" in out
    assert "trend restarts" in out


def test_diff_reliable_renders_all_categories() -> None:
    out = render_diff_section(_full_ctx())
    assert "- **Graduated** (left the hotspot list): 1" in out
    assert "- **New** (entered the hotspot list): 1" in out
    assert ("- **Regressed** (worst function, complexity or churn increased): 1"
            in out)
    assert ("- **Restructured** (worst function fell while summed complexity "
            "rose): 0") in out
    assert "- **Persistent** (still in the hotspot list): 1" in out
    assert "- `old/file.py`" in out
    assert "- `new/file.py`" in out
    assert "- `stable/file.py`" in out


def test_diff_restructured_shows_float_deltas() -> None:
    """Real sidecars carry ccn as floats; ``:+d`` raised on them. A restructured
    entry leads with the worst-function fall that earns the status."""
    ctx = _full_ctx()
    ctx["diff_detail"]["restructured"] = [{
        "path": "skills/assess/scripts/assess_core.py", "ccn_delta": 11.0,
        "commits_delta": 1, "loc_delta": 62, "max_fn_ccn_delta": -39.0,
    }]
    out = render_diff_section(ctx)
    assert ("- `skills/assess/scripts/assess_core.py` (worst function CCN -39, "
            "CCN +11, LOC +62)") in out


def test_diff_regressed_shows_deltas() -> None:
    out = render_diff_section(_full_ctx())
    assert "- `hot/file.py` (CCN +12, LOC +60)" in out


def test_diff_regressed_without_deltas_omits_suffix() -> None:
    ctx = {
        "prior_stats_exists": True,
        "diff_reliable": True,
        "diff": {"regressed": 1},
        "diff_detail": {"regressed": [{"path": "x.py", "ccn_delta": 0, "loc_delta": 0}]},
    }
    out = render_diff_section(ctx)
    assert "- `x.py`" in out
    assert "(CCN" not in out


def test_diff_caps_rows_and_reports_overflow() -> None:
    entries = [{"path": f"f{i}.py"} for i in range(13)]
    ctx = {
        "prior_stats_exists": True,
        "diff_reliable": True,
        "diff": {"persistent": 13},
        "diff_detail": {"persistent": entries},
    }
    out = render_diff_section(ctx)
    assert "...and 3 more" in out
    assert "f9.py" in out
    assert "f10.py" not in out


# --------------------------------------------------------------------------
# Commit note
# --------------------------------------------------------------------------

def test_commit_note_clean() -> None:
    note = _render_commit_note(_full_ctx())
    assert "Measured at `abc1234`" in note
    assert '("feat: add the thing")' in note
    assert "dirty" not in note
    assert "behind" not in note


def test_commit_note_dirty_and_behind() -> None:
    ctx = {"measured_commit": {
        "available": True, "head_short": "deadbee", "dirty": True, "behind": 3,
    }}
    note = _render_commit_note(ctx)
    assert "working tree dirty" in note
    assert "3 commit(s) behind upstream" in note


def test_commit_note_unavailable_is_empty() -> None:
    assert _render_commit_note({"measured_commit": {"available": False}}) == ""
    assert _render_commit_note({}) == ""


# --------------------------------------------------------------------------
# Structure drift (Tier 0 ownership-map drift + Tier 1 grouping disagreement)
# --------------------------------------------------------------------------

def test_structure_drift_tier0_lists_empty_patterns() -> None:
    """Tier 0 surfaces each empty ownership pattern with its declared_in source
    and owners, framed as stale ownership dropping review coverage."""
    out = format_structure_drift_findings(_structure_drift_block())
    assert "Tier 0" in out
    assert "Ownership Map Drift" in out
    assert "`../skills/marathon/SKILL.md`" in out
    assert "commands/README.md::Workflow" in out
    assert "@platform-team" in out
    # The interpretation is review-coverage loss, not a blame.
    assert "review coverage" in out


def test_structure_drift_tier0_omitted_when_no_empty_patterns() -> None:
    block = _structure_drift_block()
    block["tier_0"]["empty_ownership_patterns"] = []
    out = format_structure_drift_findings(block)
    assert "Tier 0" not in out


def test_structure_drift_tier0_omitted_when_unavailable() -> None:
    block = _structure_drift_block()
    block["tier_0"] = {"available": False}
    out = format_structure_drift_findings(block)
    assert "Tier 0" not in out


def test_structure_drift_tier1_renders_six_counts() -> None:
    """Tier 1 surfaces the six disagreement/agreement counts, objective first."""
    out = format_structure_drift_findings(_structure_drift_block())
    assert "Tier 1" in out
    assert "Grouping Disagreement" in out
    # All six magnitudes are present.
    assert "6582" in out
    assert "6636" in out
    assert "56" in out
    assert "2" in out
    # Zero counts are shown explicitly, not dropped.
    assert "human_split_static_fuses" in out
    assert "human_split_but_cochange" in out


def test_structure_drift_tier1_omitted_when_unavailable() -> None:
    block = _structure_drift_block()
    block["tier_1"] = {"available": False}
    out = format_structure_drift_findings(block)
    assert "Grouping Disagreement" not in out


def test_structure_drift_seam_allowlist_transparency() -> None:
    """When the allowlist fired, the report says so and how many pairs it cut."""
    out = format_structure_drift_findings(_structure_drift_block())
    assert "allowlist" in out
    assert "2" in out  # allowlist_pairs_count


def test_structure_drift_never_auto_recommends_regenerate_codeowners() -> None:
    """The deterministic harness states counts; regenerating the ownership map is
    a human decision, never an auto-prescribed action."""
    out = format_structure_drift_findings(_structure_drift_block()).lower()
    assert "regenerate codeowners" not in out
    assert "regenerate the ownership map" not in out


def test_structure_drift_empty_block_omitted() -> None:
    assert format_structure_drift_findings(None) == ""
    assert format_structure_drift_findings({}) == ""


def test_structure_drift_deterministic() -> None:
    block = _structure_drift_block()
    assert format_structure_drift_findings(block) == \
        format_structure_drift_findings(block)


def test_structure_drift_in_full_report() -> None:
    report = render_report(_full_ctx(), "demo")
    assert "Structure Drift" in report
    assert "Tier 0" in report
    assert "Tier 1" in report
    assert "$" not in report


def test_structure_drift_absent_block_leaves_valid_report() -> None:
    ctx = _full_ctx()
    del ctx["structure_drift"]
    report = render_report(ctx, "demo")
    assert "Structure Drift" not in report
    assert "$" not in report


# --------------------------------------------------------------------------
# Honest boundary: must NOT reproduce LLM-only content
# --------------------------------------------------------------------------

def test_report_omits_llm_only_artifacts() -> None:
    report = render_report(_full_ctx(), "demo")
    # The 0-8 layered score and the Top 3 Actions priority narrative are the
    # LLM's job; the frozen report names the boundary, it does not fake them.
    assert "## Top 3 Actions" not in report
    assert "present/partial/missing" not in report
    assert "/ 8" not in report
    assert "require LLM judgement" in report


# --------------------------------------------------------------------------
# main() + IO
# --------------------------------------------------------------------------

def _seed_run_context(repo_root: Path, ctx: dict) -> None:
    assess_dir = repo_root / ".assess"
    assess_dir.mkdir(parents=True, exist_ok=True)
    (assess_dir / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")


def test_load_context_roundtrip(tmp_path: Path) -> None:
    _seed_run_context(tmp_path, _full_ctx())
    loaded = load_context(tmp_path)
    assert loaded["run_date"] == "2026-06-01"


def test_main_writes_report_file(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    _seed_run_context(tmp_path, _full_ctx())
    rc = main([str(tmp_path)])
    assert rc == 0
    out_path = tmp_path / ".assess" / "deterministic-report.md"
    assert out_path.exists()
    report = out_path.read_text(encoding="utf-8")
    assert "# Deterministic Assessment Snapshot:" in report
    assert str(out_path) in capsys.readouterr().out


@pytest.mark.parametrize(("remote", "title"), [
    ("git@github.com:owner/real-repo.git", "real-repo"),
    ("https://gitlab.example.com/group/sub/real-repo.git", "real-repo"),
    ("C:\\repos\\real-repo.git", "real-repo"),
    ("C:/repos/real-repo.git", "real-repo"),
    ("C:\\repos\\real-repo\\", "real-repo"),
    (None, "assess-snapshot-2026-11-24"),
    ("file:///somewhere/real-repo.git", "assess-snapshot-2026-11-24"),
])
def test_main_titles_the_report_with_the_repository_name(
        tmp_path: Path, capsys: pytest.CaptureFixture, remote: str | None, title: str) -> None:
    """#1230: a checkout whose directory differs from the repository is titled with the
    name from its origin remote, the name only; with no remote, the directory name."""
    checkout = tmp_path / "assess-snapshot-2026-11-24"
    checkout.mkdir()
    subprocess.run(["git", "init", "-q", str(checkout)], check=True)
    if remote is not None:
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "origin", remote], check=True)
    _seed_run_context(checkout, _full_ctx())
    assert main([str(checkout), "--stdout"]) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"# Deterministic Assessment Snapshot: {title}\n")
    first = out.splitlines()[0]
    assert "owner" not in first and "group" not in first and "repos" not in first
    assert "\\" not in first


def test_main_stdout_does_not_write_file(tmp_path: Path,
                                         capsys: pytest.CaptureFixture) -> None:
    _seed_run_context(tmp_path, _full_ctx())
    rc = main([str(tmp_path), "--stdout"])
    assert rc == 0
    assert not (tmp_path / ".assess" / "deterministic-report.md").exists()
    out = capsys.readouterr().out
    assert "# Deterministic Assessment Snapshot:" in out


def test_main_stdout_is_utf8_under_a_cp1252_console(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """A Windows console is cp1252 with CRLF; the report's "·" must still reach a pipe as UTF-8, LF."""
    _seed_run_context(tmp_path, _full_ctx())
    raw = io.BytesIO()
    console = io.TextIOWrapper(raw, encoding="cp1252", newline="\r\n")
    monkeypatch.setattr("sys.stdout", console)
    monkeypatch.setattr("assess_report.render_report", lambda _ctx, _name, _dir=None: "Step 3 \u00b7 next\n")
    assert main([str(tmp_path), "--stdout"]) == 0
    console.flush()
    assert raw.getvalue() == "Step 3 \u00b7 next\n".encode("utf-8")


def test_main_no_args_usage_error(capsys: pytest.CaptureFixture) -> None:
    rc = main([])
    assert rc == 2
    assert "Usage:" in capsys.readouterr().err


def test_main_missing_context_skips_not_fails(tmp_path: Path,
                                               capsys: pytest.CaptureFixture) -> None:
    """A missing run-context is infrastructure, not a finding: the renderer skips
    with a notice and exits 0 rather than crashing the check."""
    rc = main([str(tmp_path)])
    assert rc == 0
    err = capsys.readouterr().err
    assert "report skipped" in err
    assert "infrastructure failure" in err
    assert not (tmp_path / ".assess" / "deterministic-report.md").exists()


def test_main_corrupt_context_skips_not_fails(tmp_path: Path,
                                               capsys: pytest.CaptureFixture) -> None:
    (tmp_path / ".assess").mkdir(parents=True)
    (tmp_path / ".assess" / "run-context.json").write_text(
        "{ not valid json", encoding="utf-8"
    )
    rc = main([str(tmp_path)])
    assert rc == 0
    assert "infrastructure failure" in capsys.readouterr().err


# --------------------------------------------------------------------------
# Generated-file disclosure (excluded_generated)
# --------------------------------------------------------------------------


def test_generated_header_exclusion_named_with_reason_on_one_line() -> None:
    ctx = _full_ctx()
    ctx["excluded_generated"] = [
        {"path": "db/schema.sql", "reason": "generated-header"},
        {"path": "assets/font.ts", "reason": "long-lines"},
    ]
    report = render_report(ctx, "demo")
    lines = report.splitlines()
    assert any("db/schema.sql" in ln and "generated-header" in ln for ln in lines)
    assert any("assets/font.ts" in ln and "long-lines" in ln for ln in lines)
    assert "2 files excluded from scoring as generated" in report


def test_generated_header_disclosure_silent_when_empty() -> None:
    assert render_generated_disclosure({}) == ""
    assert render_generated_disclosure({"excluded_generated": []}) == ""
    assert "excluded from scoring as generated" not in render_report(_full_ctx(), "demo")


def test_generated_header_disclosure_folds_rows_past_the_cap() -> None:
    rows = [{"path": f"gen/f{i:02}.sql", "reason": "generated-header"} for i in range(13)]
    out = render_generated_disclosure({"excluded_generated": rows})
    head, fold = out.split("<details>")
    assert "gen/f09.sql` (generated-header)" in head
    assert "gen/f10.sql" not in head
    assert "3 more</summary>" in fold
    for i in (10, 11, 12):
        assert f"- `gen/f{i}.sql` (generated-header)" in fold
    assert fold.rstrip().endswith("</details>")


def test_lying_map_paths_render_before_the_first_fold() -> None:
    """#1254: a doc that says one thing while the code does another is never folded."""
    import lib.keyhole.keyhole_signals as ks
    ctx = _full_ctx()
    findings = ks.assemble_findings({"lying_map": ["docs/arch.md", "src/core.py"]})
    ctx["findings_markdown"] = ks.render_findings_markdown(findings, [])
    ctx["excluded_generated"] = [{"path": f"gen/f{i:02}.sql", "reason": "generated-header"} for i in range(13)]
    report = render_report(ctx, "demo")
    fold = report.index("<details>")
    assert report.index("### lying_map") < fold
    for path in ("docs/arch.md", "src/core.py"):
        assert report.index(path) < fold
    # The disclosure is its own subsection, not part of the last finding or the attention list.
    heading = report.index("### Excluded as generated")
    assert report.index("src/core.py") < heading < report.index("13 files excluded from scoring") < fold


def test_pruned_finding_paths_disclosure_names_incomplete_rename_map() -> None:
    """A run whose rename map could not be built says so instead of reading
    like a run with nothing dead."""
    assert render_exclusion_disclosure({"pruned_finding_paths": {
        "paths": [], "count": 0, "rename_map_complete": False}}) == (
        "_Renames could not be read from git history: findings may name "
        "pre-rename paths, and none were pruned._"
    )
    assert render_exclusion_disclosure({"pruned_finding_paths": {
        "paths": [], "count": 0, "rename_map_complete": True}}) == ""


def test_attention_low_signal_disclosed_in_report() -> None:
    """A held-back tie says why fewer rows are prescribed; false says nothing."""
    assert render_exclusion_disclosure({"attention_low_signal": True}) == (
        "_Attention ranking has a tie (three or more rows share a score): those rows, "
        "and any ranked below them, are not prescribed._"
    )
    assert render_exclusion_disclosure({"attention_low_signal": False}) == ""


def test_report_code_data_maxima_quoted_separately() -> None:
    ctx = _full_ctx()
    ctx["stats_summary"]["loc"].update({"max_code": 761.0, "max_data": 7137.0})
    ctx["stats_summary"]["loc"]["max"] = 7137.0
    lines = [ln for ln in render_report(ctx, "repo").splitlines()
             if "**Complexity profile:**" in ln]
    assert len(lines) == 1
    line = lines[0]
    assert "code 761" in line and "data 7137" in line
    assert "(max 7137;" in line


def test_report_code_data_maxima_absent_on_older_snapshot() -> None:
    """A pre-split stats snapshot has no max_code / max_data; the line keeps
    its old shape rather than printing '?' placeholders."""
    line = next(ln for ln in render_report(_full_ctx(), "repo").splitlines()
                if "**Complexity profile:**" in ln)
    assert line == ("- **Complexity profile:** p95 LOC 483.6 (max 761), "
                    "p95 CCN 107.3 (max 169)")


def test_the_report_names_the_practices_in_place_before_the_blocking_gate_and_gives_each_why() -> None:
    """#1334: two rows at their top level are named before the blocking gate; each why follows."""
    import lib.scoring.level_tally as lt
    from lib.exec_summary import summarised
    from lib.scoring.headline import headline
    from test_level_tally import _in_place_model
    model = _in_place_model()
    model["steps"] = [{"step": 1, "name": "Assisted", "gates": []}, {"step": 2, "name": "Supervised", "gates": [
        {"id": "liveness", "row": "layer-1-liveness", "level": 1}]}]
    level = lt.level_result(model, {"doc_staleness": {"available": True, "summary": {"stale_pct": 10}},
                                    "guardrails": {"available": True, "stated_pct": 100}})
    ctx = {**_minimal_ctx(), "level": level, "headline": summarised(headline(level, model), level, None, model)}
    report = render_report(ctx, "demo")
    named = report.index("In place: 2 practices at their top level: doc-freshness; guardrails-stated.")  # fixture titles
    # #1640: the fixture reads no liveness, so its one gate reads not measured
    assert named < report.index("Step 2 not measured: the liveness gate") < report.index("## In place") < report.index("## Catalogue")
    assert all(entry["top"] and entry["why"] in report for entry in level["in_place"])
