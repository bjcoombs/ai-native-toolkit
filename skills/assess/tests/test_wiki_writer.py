"""Tests for wiki writer module."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from lib.report.wiki_writer import (
    HotspotEntry,
    LogEntry,
    append_log_entry,
    format_ccn,
    parse_history_rows,
    parse_index_rows,
    prune_orphan_hotspots,
    slug_for_path,
    sweep_superseded_history_rows,
    verify_log_chain,
    write_hotspot_page,
    write_index,
)


def _log_entry(**overrides: object) -> LogEntry:
    """A baseline LogEntry; overrides win."""
    base = dict(
        run_date="2026-07-07", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="Action X", plugin_version="1.55.0",
    )
    base.update(overrides)
    return LogEntry(**base)


def test_slug_for_path_basic() -> None:
    assert slug_for_path("src/foo/bar.go").startswith("src-foo-bar-go-")
    assert slug_for_path("services/api/handler.ts").startswith("services-api-handler-ts-")


def test_slug_for_path_handles_special_chars() -> None:
    assert slug_for_path("src/foo bar/baz.go").startswith("src-foo-bar-baz-go-")


def test_slug_for_path_avoids_collision() -> None:
    """Distinct paths must produce distinct slugs even when they normalize the same."""
    slug_a = slug_for_path("src/foo-bar.py")
    slug_b = slug_for_path("src/foo/bar.py")
    assert slug_a != slug_b
    # Both still start with the readable form
    assert slug_a.startswith("src-foo-bar-py-")
    assert slug_b.startswith("src-foo-bar-py-")


def test_write_index_creates_file(tmp_assess_dir: Path) -> None:
    entries = [
        HotspotEntry(
            path="src/foo.go", first_flagged="2026-01-01", last_seen="2026-05-22",
            status="active", ccn=30, loc=600,
        ),
    ]
    write_index(tmp_assess_dir, entries, last_updated="2026-05-22")
    index = tmp_assess_dir / "index.md"
    assert index.exists()
    content = index.read_text(encoding="utf-8")
    assert "src/foo.go" in content
    assert "active" in content


def test_write_index_overwrites(tmp_assess_dir: Path) -> None:
    (tmp_assess_dir / "index.md").write_text("OLD", encoding="utf-8")
    entries = [HotspotEntry(
        path="src/new.go", first_flagged="2026-05-22", last_seen="2026-05-22",
        status="active", ccn=20, loc=300,
    )]
    write_index(tmp_assess_dir, entries, last_updated="2026-05-22")
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    assert "OLD" not in content
    assert "src/new.go" in content


def test_write_index_renders_none_metrics_as_dash(tmp_assess_dir: Path) -> None:
    """A graduated file that fell off every top-N list has unknown current
    metrics. The wiki must render those as `-`, never as `0` - zero in this
    column reads as "the file was emptied" and contradicts the report
    (issue #52 Bug 1)."""
    entries = [HotspotEntry(
        path="src/grad.go", first_flagged="2026-01-01", last_seen="2026-05-29",
        status="graduated", ccn=None, loc=None,
    )]
    write_index(tmp_assess_dir, entries, last_updated="2026-05-29")
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    # `-` appears in the row's metric cells; `0` must not.
    row = [line for line in content.splitlines() if "src/grad.go" in line][0]
    assert "| - | - |" in row
    # Real zeros remain zeros (rare for tracked source, but the renderer
    # must distinguish them from unknown values).
    entries = [HotspotEntry(
        path="src/empty.go", first_flagged="2026-01-01", last_seen="2026-05-29",
        status="graduated", ccn=0, loc=0,
    )]
    write_index(tmp_assess_dir, entries, last_updated="2026-05-29")
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    row = [line for line in content.splitlines() if "src/empty.go" in line][0]
    assert "| 0 | 0 |" in row


def test_write_index_legend_defines_every_status_token(tmp_assess_dir: Path) -> None:
    """The legend must define every status a hotspot row can carry: the four
    tokens assess_core's diff/status map emits (graduated, new, regressed,
    persistent) plus the `active` fallback for paths with no diff entry."""
    entries = [HotspotEntry(
        path="src/foo.go", first_flagged="2026-06-07", last_seen="2026-06-07",
        status="new", ccn=30, loc=600,
    )]
    write_index(tmp_assess_dir, entries, last_updated="2026-06-07")
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    legend = content.split("## Legend", 1)[1]
    for status in ("active", "new", "graduated", "regressed", "restructured", "persistent"):
        assert f"- **{status}**" in legend, f"legend missing status {status!r}"


def test_append_log_entry_creates_file_if_missing(tmp_assess_dir: Path) -> None:
    entry = LogEntry(
        run_date="2026-05-22", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=1, regressed_count=0, new_count=0, persistent_count=2,
        top_action="Add complexity rules to .golangci.yml",
    )
    append_log_entry(tmp_assess_dir, entry)
    log = tmp_assess_dir / "log.md"
    assert log.exists()
    assert "2026-05-22" in log.read_text(encoding="utf-8")


def test_append_log_entry_renders_restructured_count(tmp_assess_dir: Path) -> None:
    """The log line names restructured hotspots beside regressed ones."""
    append_log_entry(tmp_assess_dir, _log_entry(regressed_count=1,
                                                restructured_count=4))
    log = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "1 regressed, 4 restructured, 0 new" in log


def test_append_log_entry_appends(tmp_assess_dir: Path) -> None:
    (tmp_assess_dir / "log.md").write_text("# Assess Log\n\n## 2026-05-01\n\nOld entry.\n\n---\n", encoding="utf-8")
    entry = LogEntry(
        run_date="2026-05-22", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="Action X",
    )
    append_log_entry(tmp_assess_dir, entry)
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "2026-05-01" in content  # old entry preserved
    assert "2026-05-22" in content  # new entry appended
    assert content.index("2026-05-01") < content.index("2026-05-22")


def test_log_heading_includes_plugin_version(tmp_assess_dir: Path) -> None:
    """The log heading always carries the plugin version when known. This
    makes the log a version history at a glance and naturally disambiguates
    same-day runs across versions (issue #52 Bug 2)."""
    entry = LogEntry(
        run_date="2026-05-29", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="X", plugin_version="1.13.0",
    )
    append_log_entry(tmp_assess_dir, entry)
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "## 2026-05-29 (v1.13.0)" in content


def test_log_heading_disambiguates_same_date_same_version(tmp_assess_dir: Path) -> None:
    """Two runs on the same date AT THE SAME version must produce distinct
    headings - otherwise GitHub anchors collide and markdownlint MD024
    fires. Second run appends a HH:MM timestamp inside the parentheses."""
    base = dict(
        run_date="2026-05-29", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="X", plugin_version="1.13.0",
    )
    append_log_entry(tmp_assess_dir, LogEntry(**base))
    append_log_entry(tmp_assess_dir, LogEntry(**base))

    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert len(headings) == 2
    # First heading has no time; second has a HH:MM stamp inside the parens.
    assert headings[0] == "## 2026-05-29 (v1.13.0)"
    assert headings[1].startswith("## 2026-05-29 (v1.13.0 ")
    assert headings[1].endswith(")")
    # No two identical headings (the bug condition).
    assert headings[0] != headings[1]


def test_log_heading_same_date_different_versions_each_unique(tmp_assess_dir: Path) -> None:
    """Same-day runs at different plugin versions distinguish themselves
    via the version in the heading - no time stamp needed."""
    base = dict(
        run_date="2026-05-29", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="X",
    )
    append_log_entry(tmp_assess_dir, LogEntry(**base, plugin_version="1.12.0"))
    append_log_entry(tmp_assess_dir, LogEntry(**base, plugin_version="1.13.0"))

    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "## 2026-05-29 (v1.12.0)" in content
    assert "## 2026-05-29 (v1.13.0)" in content


def test_log_heading_omits_version_when_none(tmp_assess_dir: Path) -> None:
    """A caller that doesn't pass plugin_version (older code path) still
    works - the heading falls back to the bare date format."""
    entry = LogEntry(
        run_date="2026-05-29", files_scored=100,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="X",
    )
    append_log_entry(tmp_assess_dir, entry)
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "## 2026-05-29" in content
    assert "(v" not in content


def test_write_hotspot_page_creates_file(tmp_assess_dir: Path) -> None:
    write_hotspot_page(
        tmp_assess_dir,
        path="src/foo.go",
        first_flagged="2026-01-01",
        last_seen="2026-05-22",
        status="regressed",
        loc=600,
        ccn=30,
        commits=15,
        has_tests=False,
        briefing="Go API handler. Pairs with handler_test.go (which is missing).",
        actions="- Add `handler_test.go`\n- Split into smaller functions",
    )
    hotspots_dir = tmp_assess_dir / "hotspots"
    pages = list(hotspots_dir.iterdir())
    assert len(pages) == 1
    page = pages[0]
    assert page.name.startswith("src-foo-go-")
    assert page.name.endswith(".md")
    content = page.read_text(encoding="utf-8")
    assert "src/foo.go" in content
    assert "regressed" in content
    assert "handler_test.go" in content


def test_write_hotspot_page_unknown_has_tests(tmp_assess_dir: Path) -> None:
    """When has_tests is None, the page shows 'unknown' (not 'no').

    Test pairing is a deferred feature; honest reporting beats false negatives.
    """
    write_hotspot_page(
        tmp_assess_dir,
        path="src/foo.go",
        first_flagged="2026-01-01",
        last_seen="2026-05-22",
        status="active",
        loc=600,
        ccn=30,
        commits=15,
        has_tests=None,
        briefing="Go API handler.",
        actions="- Investigate complexity",
    )
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert "Has test file | unknown" in content


def _hotspot_kwargs(**overrides: object) -> dict:
    """Baseline write_hotspot_page kwargs; overrides win."""
    base = dict(
        path="src/foo.go",
        first_flagged="2026-01-01",
        last_seen="2026-06-17",
        status="active",
        loc=600,
        ccn=30,
        commits=15,
        has_tests=None,
        briefing="Go API handler.",
        actions="- Investigate complexity",
    )
    base.update(overrides)
    return base


def test_hotspot_page_includes_growth_profile_when_accreting(tmp_assess_dir: Path) -> None:
    """A file present in the accretion data gets one growth-profile line in the
    briefing - the monotonic-growth tendency named where an agent is briefed."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(accretion_data={
        "path": "src/foo.go", "net_additions": 420, "commit_count": 18,
        "deletion_fraction": 0.04, "time_span_months": 7.2, "reliable": True,
    }))
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert "Growth profile: monotonic" in content
    # The figure is net physical lines from git numstat, not scored LOC, and
    # the window is the commits that touched this file.
    assert "+420 lines net over 18 commits to this file in 7 months" in content
    assert "none a net reduction" in content
    assert "LOC" not in content.split("Growth profile:", 1)[1].splitlines()[0]
    # No new section header - the line rides inside the existing briefing.
    assert "## Growth" not in content


def test_hotspot_page_no_growth_profile_without_accretion_data(tmp_assess_dir: Path) -> None:
    """A file with no accretion entry (None) earns no line - growth that wasn't
    flagged as pure accretion is normal development, not a ratchet."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(accretion_data=None))
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert "Growth profile" not in content


def test_hotspot_page_growth_profile_defaults_to_none(tmp_assess_dir: Path) -> None:
    """accretion_data is optional: a caller that doesn't pass it still works and
    produces no growth line (back-compat with the pre-accretion call site)."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs())
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert "Growth profile" not in content


@pytest.mark.parametrize(("reason", "named"), [
    ("", "shallow/squashed repo"),
    ("rename history unreadable", "rename history unreadable"),
    ("rename detection unavailable: git log timed out after 30s on 2 attempts",
     "rename detection unavailable: git log timed out after 30s on 2 attempts"),
])
def test_hotspot_page_growth_profile_disclaims_unreliable_history(
    tmp_assess_dir: Path, reason: str, named: str,
) -> None:
    """reliable=False still reports the profile, and the disclaimer names the
    scan's own reason (#1871): degenerate history carries no reason and reads
    as a shallow or squashed repo; a rename fallback names itself."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(accretion_data={
        "path": "src/foo.go", "net_additions": 200, "commit_count": 5,
        "deletion_fraction": 0.02, "time_span_months": 3.0, "reliable": False,
        "unreliable_reason": reason,
    }))
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert "Growth profile: monotonic" in content
    assert f"(history may be incomplete - {named})" in content
    if reason:
        assert "shallow" not in content


# --- run_id / schema_version provenance stamps (assess-obey-thyself) ----------


def test_write_index_stamps_run_id_comment(tmp_assess_dir: Path) -> None:
    entries = [HotspotEntry(
        path="src/foo.go", first_flagged="2026-01-01", last_seen="2026-07-07",
        status="active", ccn=30, loc=600,
    )]
    write_index(
        tmp_assess_dir, entries, last_updated="2026-07-07",
        run_id="20260707120000-abcdef01", schema_version="1.0.0",
    )
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    assert "<!-- assess:run_id=20260707120000-abcdef01 artifact_schema_version=1.0.0 -->" in content


def test_write_index_no_run_id_is_byte_identical(tmp_assess_dir: Path) -> None:
    """Omitting run_id emits no comment - legacy callers get unchanged output."""
    entries = [HotspotEntry(
        path="src/foo.go", first_flagged="2026-01-01", last_seen="2026-07-07",
        status="active", ccn=30, loc=600,
    )]
    write_index(tmp_assess_dir, entries, last_updated="2026-07-07")
    content = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    assert "<!-- assess:run_id" not in content


def test_append_log_entry_stamps_run_id_per_entry(tmp_assess_dir: Path) -> None:
    entry = LogEntry(
        run_date="2026-07-07", files_scored=100,
        readiness="(LLM fills in)", instructions_grade="B+",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="x", plugin_version="1.54.0",
        run_id="20260707120000-abcdef01", schema_version="1.0.0",
    )
    append_log_entry(tmp_assess_dir, entry)
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "<!-- assess:run_id=20260707120000-abcdef01 artifact_schema_version=1.0.0 -->" in content


def test_write_hotspot_page_stamps_run_id(tmp_assess_dir: Path) -> None:
    write_hotspot_page(
        tmp_assess_dir, path="src/foo.go", first_flagged="2026-01-01",
        last_seen="2026-07-07", status="active", loc=600, ccn=30, commits=5,
        has_tests=True,
        briefing="x", actions="- y",
        run_id="20260707120000-abcdef01", schema_version="1.0.0",
    )
    page = next((tmp_assess_dir / "hotspots").iterdir())
    content = page.read_text(encoding="utf-8")
    assert content.startswith("<!-- assess:run_id=20260707120000-abcdef01 artifact_schema_version=1.0.0 -->")


# --- log.md integrity chain (assess-obey-thyself, task 11) --------------------


def test_log_entry_carries_chain_marker(tmp_assess_dir: Path) -> None:
    """Every appended entry gets a 16-hex-char chain marker."""
    append_log_entry(tmp_assess_dir, _log_entry())
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    import re
    markers = re.findall(r"<!-- chain:([0-9a-f]{16}) -->", content)
    assert len(markers) == 1


def test_log_chain_verifies_valid(tmp_assess_dir: Path) -> None:
    """A log written only via append_log_entry verifies clean across many runs."""
    for i in range(3):
        append_log_entry(tmp_assess_dir, _log_entry(run_date=f"2026-07-0{i + 1}"))
    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is True
    assert broken_at is None


def test_log_chain_genesis_no_file(tmp_assess_dir: Path) -> None:
    """No log yet (fresh install) is vacuously valid - nothing to contradict."""
    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is True
    assert broken_at is None


def test_log_chain_first_entry_uses_genesis(tmp_assess_dir: Path) -> None:
    """The first entry chains off the literal 'genesis' - a lone entry verifies."""
    append_log_entry(tmp_assess_dir, _log_entry())
    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is True
    assert broken_at is None


def test_log_chain_hash_is_deterministic(tmp_path: Path) -> None:
    """Identical content in two fresh logs yields byte-identical chain markers."""
    import re
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    append_log_entry(a, _log_entry())
    append_log_entry(b, _log_entry())
    marker_a = re.search(r"<!-- chain:([0-9a-f]{16}) -->", (a / "log.md").read_text(encoding="utf-8"))
    marker_b = re.search(r"<!-- chain:([0-9a-f]{16}) -->", (b / "log.md").read_text(encoding="utf-8"))
    assert marker_a is not None and marker_b is not None
    assert marker_a.group(1) == marker_b.group(1)


def test_log_chain_detects_edited_prior_entry(tmp_assess_dir: Path) -> None:
    """Editing a prior entry breaks the chain; the next run detects the break at
    entry N and discloses it in the log."""
    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-01", top_action="First"))
    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-02", top_action="Second"))
    log_path = tmp_assess_dir / "log.md"

    # Tamper with the first entry's body after the fact.
    tampered = log_path.read_text(encoding="utf-8").replace("First", "Tampered")
    log_path.write_text(tampered, encoding="utf-8")

    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is False
    assert broken_at == 1

    # Next run discloses the break in the log itself.
    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-03", top_action="Third"))
    content = log_path.read_text(encoding="utf-8")
    assert "History integrity broken at entry 1" in content


def test_log_chain_disclosure_added_once(tmp_assess_dir: Path) -> None:
    """A persistent break is disclosed once, not re-spammed on every later run."""
    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-01", top_action="First"))
    log_path = tmp_assess_dir / "log.md"
    log_path.write_text(log_path.read_text(encoding="utf-8").replace("First", "Tampered"), encoding="utf-8")

    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-02"))
    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-03"))
    content = log_path.read_text(encoding="utf-8")
    assert content.count("History integrity broken at entry 1") == 1


def test_log_chain_legacy_entry_without_marker_is_valid(tmp_assess_dir: Path) -> None:
    """A pre-chain log (entries with no markers) verifies as valid, and a new
    chained entry appended after it still verifies."""
    (tmp_assess_dir / "log.md").write_text(
        "# Assess Log\n\n## 2026-05-01\n\nOld entry.\n\n---\n"
    , encoding="utf-8")
    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is True and broken_at is None

    append_log_entry(tmp_assess_dir, _log_entry(run_date="2026-07-02"))
    valid, broken_at = verify_log_chain(tmp_assess_dir)
    assert valid is True and broken_at is None


def test_log_heading_unique_within_minute(tmp_assess_dir: Path) -> None:
    """Three runs in the same second (same date, same version) with distinct run
    ids get three distinct headings (#317): HH:MM alone collided on the third
    same-minute run. The short run id is the disambiguator."""
    base = dict(
        run_date="2026-09-14", files_scored=1,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="none", plugin_version="9.9.9",
    )
    for rid in ("20260914101010-aaaa1111", "20260914101010-bbbb2222", "r7e8f9"):
        append_log_entry(tmp_assess_dir, LogEntry(**base, run_id=rid))
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert len(headings) == 3
    assert len(set(headings)) == 3
    assert headings[0] == "## 2026-09-14 (v9.9.9, run aaaa1111)"
    assert headings[1] == "## 2026-09-14 (v9.9.9, run bbbb2222)"
    assert headings[2] == "## 2026-09-14 (v9.9.9, run r7e8f9)"


def test_log_heading_unique_within_minute_no_version(tmp_assess_dir: Path) -> None:
    """The run id renders without a plugin version too."""
    entry = LogEntry(
        run_date="2026-09-14", files_scored=1,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="none", run_id="20260914101010-cccc3333",
    )
    append_log_entry(tmp_assess_dir, entry)
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    assert "## 2026-09-14 (run cccc3333)" in content


def test_log_heading_unique_within_minute_short_id_collision(tmp_assess_dir: Path) -> None:
    """Distinct run ids that share the 8-hex suffix still get distinct headings:
    the clash falls back to the full run id, then a counter."""
    base = dict(
        run_date="2026-09-14", files_scored=1,
        readiness="Step 2 · next: CI runs tests", instructions_grade="B",
        graduated_count=0, regressed_count=0, new_count=0, persistent_count=0,
        top_action="none", plugin_version="9.9.9",
    )
    for rid in ("20260914101010-abcd1234", "20260914101011-abcd1234",
                "20260914101011-abcd1234", "20260914101012-abcd1234"):
        append_log_entry(tmp_assess_dir, LogEntry(**base, run_id=rid))
    content = (tmp_assess_dir / "log.md").read_text(encoding="utf-8")
    headings = [line for line in content.splitlines() if line.startswith("## ")]
    assert headings == [
        "## 2026-09-14 (v9.9.9, run abcd1234)",
        "## 2026-09-14 (v9.9.9, run 20260914101011-abcd1234)",
        "## 2026-09-14 (v9.9.9, run 20260914101011-abcd1234 #2)",
        "## 2026-09-14 (v9.9.9, run 20260914101012-abcd1234)",
    ]


# --- history and index carry-forward (#420, #421) ----------------------------


def _history(tmp_assess_dir: Path, path: str = "src/foo.go") -> list[str]:
    page = (tmp_assess_dir / "hotspots" / f"{slug_for_path(path)}.md").read_text(encoding="utf-8")
    section = page.split("## History across runs", 1)[1].split("##", 1)[0]
    return [r for r in section.splitlines() if r.startswith("| 20")]


def test_hotspot_history_appends_across_runs_in_date_order(tmp_assess_dir: Path) -> None:
    """#421: a second write with a different date keeps the first row."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(
        last_seen="2026-07-01", loc=700, status="regressed", run_id="20260701000000-bbbbbbbb"))
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(
        last_seen="2026-06-19", loc=574, status="new", run_id="20260619000000-aaaaaaaa"))
    assert _history(tmp_assess_dir) == [
        "| 2026-06-19 | aaaaaaaa | 574 | 30 | 15 | new |",
        "| 2026-07-01 | bbbbbbbb | 700 | 30 | 15 | regressed |",
    ]


def test_hotspot_history_replaces_only_same_date_and_run(tmp_assess_dir: Path) -> None:
    """Re-writing the same run replaces its row; another run on the same
    day is kept; a superseded run's row is dropped."""
    kw = _hotspot_kwargs(last_seen="2026-07-01")
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-11111111", "loc": 1})
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-11111111", "loc": 2})
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-22222222", "loc": 3})
    assert [r.split(" | ")[1:3] for r in _history(tmp_assess_dir)] == [
        ["11111111", "2"], ["22222222", "3"],
    ]
    assert sweep_superseded_history_rows(tmp_assess_dir, "r-22222222") == [
        f"{slug_for_path('src/foo.go')}.md"]
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-33333333", "loc": 4})
    assert [r.split(" | ")[1] for r in _history(tmp_assess_dir)] == ["11111111", "33333333"]


def test_sweep_superseded_rows_reaches_pages_not_rewritten(tmp_assess_dir: Path) -> None:
    """#421: a page this run does not rewrite still loses the superseded run's
    row; other rows, other pages and text outside the table are untouched."""
    kw = _hotspot_kwargs(last_seen="2026-07-01")
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-11111111"})
    write_hotspot_page(tmp_assess_dir, **{**kw, "run_id": "r-22222222",
                                          "briefing": "| 2026 | 22222222 | kept |"})
    write_hotspot_page(tmp_assess_dir, **{**kw, "path": "b.go", "run_id": "r-11111111"})
    assert sweep_superseded_history_rows(tmp_assess_dir, "r-22222222") == [
        f"{slug_for_path('src/foo.go')}.md"]
    assert [r.split(" | ")[1] for r in _history(tmp_assess_dir)] == ["11111111"]
    page = (tmp_assess_dir / "hotspots" / f"{slug_for_path('src/foo.go')}.md").read_text(encoding="utf-8")
    assert "| 2026 | 22222222 | kept |" in page
    assert sweep_superseded_history_rows(tmp_assess_dir, "r-22222222") == []
    assert [r.split(" | ")[1] for r in _history(tmp_assess_dir, "b.go")] == ["11111111"]


def test_hotspot_history_reads_legacy_five_column_rows() -> None:
    """Pages written before the Run column keep their rows, with "-" as run."""
    legacy = (
        "## History across runs\n\n"
        "| Run date | LOC | CCN | Commits | Status |\n"
        "|----------|-----|-----|---------|--------|\n"
        "| 2026-06-19 | 574 | 105 | 6 | new |\n\n## Briefing\n"
    )
    assert parse_history_rows(legacy) == [["2026-06-19", "-", "574", "105", "6", "new"]]


def test_hotspot_page_worst_function_row_omitted_when_null(tmp_assess_dir: Path) -> None:
    """#423: the aggregate is labelled as such; the worst-function row
    appears only with sidecar data."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(path="a.py"))
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(
        path="b.py", max_fn_ccn=8.0, max_fn_name="parse_line"))
    hot = tmp_assess_dir / "hotspots"
    a = (hot / f"{slug_for_path('a.py')}.md").read_text(encoding="utf-8")
    b = (hot / f"{slug_for_path('b.py')}.md").read_text(encoding="utf-8")
    assert "| Cyclomatic complexity (file aggregate) | 30 |\n| Commits" in a
    assert "Worst function" not in a and "file max" not in a
    assert "| Worst function | `parse_line` (8) |\n| Commits" in b


def test_hotspot_page_renders_integral_ccn_as_integer(tmp_assess_dir: Path) -> None:
    """Sidecar floats render as whole numbers when integral, fractional ones
    unchanged, in the metrics table and the history row."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(ccn=159.0, run_id="r-11111111"))
    page = (tmp_assess_dir / "hotspots" / f"{slug_for_path('src/foo.go')}.md").read_text(encoding="utf-8")
    assert "| Cyclomatic complexity (file aggregate) | 159 |" in page
    assert _history(tmp_assess_dir)[0].split(" | ")[3] == "159"
    assert format_ccn(12.5) == "12.5" and format_ccn(7) == "7" and format_ccn(8.0) == "8"


def test_hotspot_page_worst_function_escapes_pipe_and_flags_excess(
    tmp_assess_dir: Path,
) -> None:
    """A ``|`` in the name cannot split the cell; a worst function above the
    aggregate (Dart: scc aggregate, Dart-scanner function) shows unclamped."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(
        path="a.dart", ccn=6.0, max_fn_ccn=9.0, max_fn_name="operator |"))
    page = (tmp_assess_dir / "hotspots" / f"{slug_for_path('a.dart')}.md").read_text(encoding="utf-8")
    row = next(line for line in page.splitlines() if line.startswith("| Worst function"))
    assert row == ("| Worst function | `operator \\|` (9) - above the file aggregate: "
                   "the two are counted by different tools |")
    assert len(_split_cells(row)) == 2


def _split_cells(row: str) -> list[str]:
    """Table cells as a markdown renderer splits them (``\\|`` is literal)."""
    return [c for c in re.split(r"(?<!\\)\|", row.strip().strip("|"))]


def _entry(path: str, status: str = "active", **kw: object) -> HotspotEntry:
    base: dict = dict(path=path, first_flagged="2026-01-01", last_seen="2026-07-01",
                      status=status, ccn=10, loc=100)
    base.update(kw)
    return HotspotEntry(**base)


def test_write_index_carries_prior_rows_forward(tmp_assess_dir: Path) -> None:
    """#420: a path absent from this run's entries keeps its last known row;
    a path present takes this run's row."""
    write_index(tmp_assess_dir, [_entry("a.go"), _entry("b.go", "graduated", ccn=12.5)],
                last_updated="2026-07-01")
    write_index(tmp_assess_dir, [_entry("a.go", "persistent", last_seen="2026-07-08")],
                last_updated="2026-07-08")
    index = (tmp_assess_dir / "index.md").read_text(encoding="utf-8")
    assert "| `a.go` | 2026-01-01 | 2026-07-08 | persistent | 10 | 100 |" in index
    assert "| `b.go` | 2026-01-01 | 2026-07-01 | graduated | 12.5 | 100 |" in index
    assert index.index("`a.go`") < index.index("`b.go`")
    assert parse_index_rows(index)[1] == _entry("b.go", "graduated", ccn=12.5)


def test_write_index_marks_carried_row_retired(tmp_assess_dir: Path) -> None:
    """A carried row whose page is retired takes the retired status."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(path="gone.go"))
    write_index(tmp_assess_dir, [_entry("gone.go", "graduated")], last_updated="2026-07-01")
    prune_orphan_hotspots(tmp_assess_dir, tmp_assess_dir)  # gone.go is not on disk
    write_index(tmp_assess_dir, [], last_updated="2026-07-08")
    row = next(r for r in (tmp_assess_dir / "index.md").read_text(encoding="utf-8").splitlines()
               if "`gone.go`" in r)
    assert "| retired - file deleted |" in row


def test_write_index_backfills_orphaned_live_page_as_graduated(tmp_assess_dir: Path) -> None:
    """An orphaned page still reading `persistent` (its last ranked run) is
    not a hotspot this run, so its backfilled row renders `graduated`; a
    carried row with a live status does too."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(path="orphan.go", status="persistent"))
    write_index(tmp_assess_dir, [_entry("was_new.go", "new")], last_updated="2026-07-01")
    write_index(tmp_assess_dir, [_entry("a.go")], last_updated="2026-07-08")
    rows = {e.path: e.status for e in parse_index_rows(
        (tmp_assess_dir / "index.md").read_text(encoding="utf-8"))}
    assert rows == {"a.go": "active", "was_new.go": "graduated", "orphan.go": "graduated"}


def test_write_index_drops_never_assessed_and_generated_paths(tmp_assess_dir: Path) -> None:
    """``never_assessed`` drops a carried row even when the page has no status
    token to read it from; ``excluded_as_generated`` drops carried and
    backfilled rows alike."""
    write_hotspot_page(tmp_assess_dir, **_hotspot_kwargs(path="gen/page.go"))
    write_index(tmp_assess_dir, [_entry("unstamped.go"), _entry("gen/row.go"), _entry("b.go")],
                last_updated="2026-07-01")
    write_index(tmp_assess_dir, [_entry("a.go")], last_updated="2026-07-08",
                never_assessed=["unstamped.go"],
                excluded_as_generated=lambda p: p.startswith("gen/"))
    rows = {e.path: e.status for e in parse_index_rows(
        (tmp_assess_dir / "index.md").read_text(encoding="utf-8"))}
    assert rows == {"a.go": "active", "b.go": "graduated"}


def test_write_index_legend_names_aggregate_rise_larger_than_worst_fall(
    tmp_assess_dir: Path,
) -> None:
    """A file whose worst function fell but whose sum rose by more is
    `regressed`; the legend must say so, and bound `restructured` the same way."""
    write_index(tmp_assess_dir, [], last_updated="2026-07-07")
    legend = (tmp_assess_dir / "index.md").read_text(encoding="utf-8").split("## Legend", 1)[1]
    regressed = next(ln for ln in legend.splitlines() if ln.startswith("- **regressed**"))
    restructured = next(ln for ln in legend.splitlines() if ln.startswith("- **restructured**"))
    assert "aggregate rise larger than the worst-function fall" in regressed
    assert "at least as much as the sum rose" in restructured
