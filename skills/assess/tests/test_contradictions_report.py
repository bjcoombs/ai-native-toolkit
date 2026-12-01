"""lib/report/contradictions_report.py: the opposite-rules report line (#1895)."""
from __future__ import annotations

from typing import Any

import pytest

from assess_report import render_report
from lib.report.contradictions_report import BACKSTOP_NOTE, SHOWN, contradictions_line


def _pair(n: int) -> dict[str, Any]:
    return {"subject": "run `make check`",
            "a": {"path": "CLAUDE.md", "line": n, "modality": "MUST", "text": "x"},
            "b": {"path": "docs/extra.md", "line": n + 1, "modality": "MUST NOT", "text": "y"}}


def _block(pairs: list[dict[str, Any]], total: int | None = None) -> dict[str, Any]:
    return {"available": True, "files_considered": 2, "rules_tagged": 4, "pairs": pairs,
            "pairs_total": len(pairs) if total is None else total, "backstop": "doc-contradictions"}


@pytest.mark.parametrize("block", [None, {}, {"available": False, "reason": "boom"}, "x"])
def test_an_absent_or_unavailable_block_gives_no_line(block: object) -> None:
    assert contradictions_line(block) == ""


@pytest.mark.parametrize(("rules", "files"), [(0, 0), (0, 3), (2, 0)])
def test_a_run_that_compared_nothing_gives_no_line(rules: int, files: int) -> None:
    assert contradictions_line({**_block([]), "rules_tagged": rules, "files_considered": files}) == ""


def test_no_pairs_says_what_was_compared_and_names_the_backstop() -> None:
    line = contradictions_line(_block([]))
    assert "none among 4 bare rules (no qualifier, a code span) in 2 files" in line
    assert line.endswith(BACKSTOP_NOTE) and "`/doc-contradictions`" in line


def test_one_rule_in_one_file_reads_singular() -> None:
    block = {**_block([]), "rules_tagged": 1, "files_considered": 1}
    assert "none among 1 bare rule (no qualifier, a code span) in 1 file that" in contradictions_line(block)


def test_one_pair_cites_both_sides() -> None:
    line = contradictions_line(_block([_pair(3)]))
    assert "1 pair of rules" in line
    assert "run `make check`: `CLAUDE.md:3` (MUST) against `docs/extra.md:4` (MUST NOT)" in line
    assert "Check whether both rules apply in the same situation" in line
    assert "`/doc-contradictions`" in line


def test_more_pairs_than_shown_are_counted() -> None:
    line = contradictions_line(_block([_pair(n) for n in range(SHOWN + 1)], total=SHOWN + 3))
    assert f"{SHOWN + 3} pairs" in line and "; and 3 more." in line
    assert f"`CLAUDE.md:{SHOWN}`" not in line


def test_render_report_adds_the_line_under_the_findings(tmp_path: Any) -> None:
    ctx: dict[str, Any] = {"instruction_contradictions": _block([_pair(3)])}
    report = render_report(ctx, "demo", tmp_path)
    findings = report.index("Opposite rules in instruction files")
    assert findings > 0 and report.count("`/doc-contradictions`") == 1
