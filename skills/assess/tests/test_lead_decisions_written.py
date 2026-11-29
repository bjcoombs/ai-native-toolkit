"""The written report opens with a profile's lead decisions, and finalize refuses one that does not (#1825).

The block the writer copies is cut from ``assess_report.py --stdout`` by the rule the findings
skill gives: the entries under ``### Decisions that lead``, from the first entry head to the next
heading.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import assess_report
from assess_finalize import FinalizeValidationError, finalize_run
from assess_test_support import TOOLKIT_ROOT
from lib.profiles import profile_path
from lib.report.capability_section import LEAD_HEADING
from lib.report.lead_opening import SECTION, lead_errors
from lib.scoring.level_tally import default_model, level_result
from lib.scoring.levels import MaturityModel, load_levels
from test_assess_report import _full_ctx

FINDINGS_SKILL = TOOLKIT_ROOT / "skills" / "assess-findings" / "SKILL.md"
TOP3 = "## Top 3 Actions\n\n| # | Action |\n|---|--------|\n"


def _handover() -> MaturityModel:
    return load_levels(profile_path("handover"))


def _repo(tmp_path: Path, model: MaturityModel) -> Path:
    assess_dir = tmp_path / ".assess"
    assess_dir.mkdir(parents=True)
    ctx = {**_full_ctx(), "level": level_result(model, {})}
    (assess_dir / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    return tmp_path


def _printed(repo: Path, capsys: pytest.CaptureFixture[str]) -> str:
    assert assess_report.main([str(repo), "--stdout"]) == 0
    return capsys.readouterr().out


def _copied(printed: str) -> str:
    """The entries under the printed lead heading, as the findings skill says to copy them."""
    lead = printed.split(f"{LEAD_HEADING}\n", 1)[1].split("\n#", 1)[0]
    return lead[lead.index("**"):].rstrip()


def _written(*sections: str) -> str:
    return "# Codebase Assessment: repo\n\n_Generated._\n\n**Step 1.** The card.\n\n" + "\n\n".join(sections) + "\n"


def _finalize(repo: Path, report: str) -> None:
    assess_dir = repo / ".assess"
    (assess_dir / "assess-report.md").write_text(report, encoding="utf-8")
    (assess_dir / ".cache").mkdir(exist_ok=True)
    data: dict[str, Any] = {"run_id": _full_ctx().get("run_id"), "top_action": "Run the tests in CI"}
    (assess_dir / ".cache" / "finalize-input.json").write_text(json.dumps(data), encoding="utf-8")
    finalize_run(assess_dir=assess_dir, repo_root=repo)


def _refused(repo: Path, report: str) -> str:
    with pytest.raises(FinalizeValidationError) as refused:
        _finalize(repo, report)
    # nothing written: the input is still there to re-run with
    assert (repo / ".assess" / ".cache" / "finalize-input.json").exists()
    return str(refused.value)


def test_the_handover_report_opens_with_the_decisions_its_profile_names(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    model = _handover()
    repo = _repo(tmp_path, model)
    block = _copied(_printed(repo, capsys))
    titles = {r["id"]: r["title"] for r in model["rows"]}
    steps = {s["step"]: f"Step {s['step']} · {s['name']}" for s in model["steps"]}
    named = [titles[r["row"]] if "row" in r else steps[r["step"]] for r in model["lead_decisions"]]
    assert [line.split("**")[1] for line in block.splitlines() if line.startswith("**")] == named
    _finalize(repo, _written(f"{SECTION}\n\n{block}", TOP3))


def test_finalize_refuses_a_report_without_the_section(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path, _handover())
    block = _copied(_printed(repo, capsys))
    message = _refused(repo, _written(TOP3))
    # the refusal carries the block, so a scoped run, which --stdout cannot read, can paste it
    assert SECTION in message and block in message


@pytest.mark.parametrize("shape", ["after_top3", "reordered", "one_dropped", "prose_first", "folded"])
def test_finalize_refuses_a_report_that_does_not_open_with_them(
        shape: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path, _handover())
    block = _copied(_printed(repo, capsys))
    entries = block.split("\n\n**")
    entries = [entries[0]] + [f"**{e}" for e in entries[1:]]
    report = {
        "after_top3": _written(TOP3, f"{SECTION}\n\n{block}"),
        "reordered": _written(f"{SECTION}\n\n" + "\n\n".join(reversed(entries)), TOP3),
        "one_dropped": _written(f"{SECTION}\n\n" + "\n\n".join(entries[:-1]), TOP3),
        "prose_first": _written(f"{SECTION}\n\nCoverage matters most here.\n\n{block}", TOP3),
        "folded": _written(f"<details>\n\n{SECTION}\n\n{block}\n\n</details>", TOP3),
    }[shape]
    assert SECTION in _refused(repo, report)


def test_text_after_the_block_and_a_fenced_heading_before_it_pass(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path, _handover())
    block = _copied(_printed(repo, capsys))
    report = _written("```\n## not a heading\n```", "~~~\n## nor this\n~~~", "Folds use `<details>` here.",
                      f"{SECTION}\n\n{block}\n\nTranslation (Polish): ...", TOP3)
    (repo / ".assess" / "assess-report.md").write_text(report, encoding="utf-8", newline="\r\n")
    ctx = json.loads((repo / ".assess" / "run-context.json").read_text(encoding="utf-8"))
    assert lead_errors(ctx, repo / ".assess" / "assess-report.md") == []


def test_a_missing_report_is_refused_only_when_the_model_names_decisions(tmp_path: Path) -> None:
    absent = tmp_path / "assess-report.md"
    assert lead_errors({"level": level_result(_handover(), {})}, absent)
    assert lead_errors({"level": level_result(default_model(), {})}, absent) == []
    assert lead_errors({}, absent) == []


def test_a_default_run_finalizes_a_report_with_no_such_section(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _repo(tmp_path, default_model())
    assert LEAD_HEADING not in _printed(repo, capsys)
    _finalize(repo, _written(TOP3))


@pytest.mark.toolkit_repo
def test_the_findings_skill_puts_the_section_first_and_takes_it_from_the_printed_report() -> None:
    text = FINDINGS_SKILL.read_text(encoding="utf-8")
    template = text.split("**Report format**", 1)[1]
    assert template.index(f"\n{SECTION}\n") < template.index("\n## Top 3 Actions\n")
    section = template.split(f"\n{SECTION}\n", 1)[1].split("\n## Top 3 Actions\n", 1)[0]
    for needle in ("assess_report.py <repo> --stdout", LEAD_HEADING, "lead_decisions"):
        assert needle in section, needle
