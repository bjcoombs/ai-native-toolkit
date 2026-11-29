"""A run on another maturity-model version compares no gate and states both Steps (#1773).

The baseline is the committed ``prior-level.json``. A newer default model can define gates
the earlier one did not, so a gate is never reported gained or lost across versions, and a
Step that moved is stated on the card and in ``log.md`` whether or not the model changed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from assess_gate import evaluate, format_verdict
from lib.counts_only.content_free import counts_only
from lib.model_change import across_models, model_changed_line, previous_levels_version
from lib.prior_level import load_baseline
from lib.profiles import resolve
from lib.run import core_scans
from lib.since_last_run import baseline_record
from lib.top_card import since_line
from test_headline import _commit, ci2  # noqa: F401  (ci2 is a fixture)
from test_since_last_run import STEPS_VERSION, _git, _level, repo  # noqa: F401  (repo is a fixture)

OLDER = "default-2026.11.23"
LEGACY_HELD = ["instructions", "ci_runs_tests", "coverage_gate"]


def _store(repo_root: Path, version: str, held: list[str], **extra: Any) -> None:
    baseline = {"run_id": "p", "head_sha": _git(repo_root, "rev-parse", "HEAD"), "held_gates": held, **extra}
    (repo_root / ".assess" / "prior-level.json").write_text(json.dumps(
        {"prior_level_version": 3, "levels_version": version, "tags": [], "baseline": baseline}), encoding="utf-8")


def _now(step: int | None, version: str = STEPS_VERSION) -> dict[str, Any]:
    return {**_level("met", "met", "met"), "levels_version": version, "step": step}


def _since(repo_root: Path, level: dict[str, Any], superseded: Any = None) -> Any:
    return core_scans.since_last_run(level, repo_root / ".assess", repo_root, superseded, None)


def test_an_older_default_version_compares_no_gate_and_states_both_steps(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, LEGACY_HELD)  # written before the Step was stored: Step 4 under that model
    block = _since(repo, _now(2))
    assert block["gates_gained"] is None and block["gates_lost"] is None
    assert (block["previous_step"], block["step"], block["previous_levels_version"]) == (4, 2, OLDER)
    changed = f"Model changed since last run ({OLDER} → {STEPS_VERSION}); gates not compared"
    assert [line for line in block["lines"] if line.startswith("Model changed")] == [changed]
    assert "Step 4 last run, Step 2 now" in block["lines"]
    assert not [line for line in block["lines"] if line.startswith(("Gates gained", "Gates lost"))]
    card = since_line(block)
    assert card == (f"Since last run: Step 4 last run, Step 2 now; "
                    f"model changed ({OLDER} → {STEPS_VERSION}); gates not compared; "
                    "closed actions not known (no .assess/actions.json is committed; "
                    "commit it for closed actions to count).")
    assert "now in place" not in card and "Gates gained" not in block["markdown"]


@pytest.mark.parametrize(("held", "step"), [([], 1), (["instructions"], 2), (["instructions", "ci_runs_tests"], 3),
                                            (["instructions", "coverage_gate"], 2), (LEGACY_HELD, 4)])
def test_a_record_without_a_step_is_read_on_the_steps_every_release_shipped(
        repo: Path, held: list[str], step: int) -> None:  # noqa: F811
    _store(repo, OLDER, held)
    assert _since(repo, _now(2))["previous_step"] == step


def test_a_stored_step_wins_over_the_held_gates(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, LEGACY_HELD, step=3)
    assert _since(repo, _now(2))["previous_step"] == 3


def test_a_negative_stored_step_is_not_read(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, LEGACY_HELD, step=-1)
    assert _since(repo, _now(2))["previous_step"] == 4


def test_a_superseded_run_with_no_previous_version_stays_unknown(repo: Path) -> None:  # noqa: F811
    superseded = {"since_last_run": {"available": True, "previous_levels_version": None}, "level": _now(2, OLDER)}
    assert previous_levels_version(repo / ".assess", superseded) is None
    del superseded["since_last_run"]["previous_levels_version"]  # type: ignore[attr-defined]
    assert previous_levels_version(repo / ".assess", superseded) == OLDER


def test_a_step_before_that_cannot_be_read_says_so(repo: Path) -> None:  # noqa: F811
    _store(repo, "default-2026.11.25", ["instructions", "review"])  # no release's model, no stored Step
    block = _since(repo, _now(2))
    assert block["previous_step"] is None
    assert "Step 2 now, the Step before not known" in block["lines"]


def test_the_same_step_across_versions_is_not_restated(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, ["instructions"])
    block = _since(repo, _now(2))
    assert model_changed_line(block) is not None
    assert not [line for line in block["lines"] if line.startswith("Step ")]


def test_one_model_keeps_the_gate_comparison_and_names_a_step_change(repo: Path) -> None:  # noqa: F811
    _store(repo, STEPS_VERSION, ["instructions"])  # no stored Step: read on this model's own Steps
    block = _since(repo, _now(1))
    assert block["gates_gained"] == ["ci_runs_tests", "coverage_gate"] and block["gates_lost"] == []
    assert model_changed_line(block) is None
    assert block["lines"].index("Step 2 last run, Step 1 now") < block["lines"].index("Gates lost: none")
    assert since_line(block).startswith("Since last run: Step 2 last run, Step 1 now; now in place: ")  # type: ignore[union-attr]


def test_below_step_one_is_named(repo: Path) -> None:  # noqa: F811
    _store(repo, STEPS_VERSION, ["instructions"], step=2)
    level = {**_now(None), "next_step": {"step": 1, "blockers": []}}
    assert "Step 2 last run, below Step 1 now" in _since(repo, level)["lines"]


def test_a_rerun_the_same_day_keeps_the_model_change_and_both_steps(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, LEGACY_HELD)
    first = _since(repo, _now(2))
    superseded = {"since_last_run": first, "level": _now(2)}
    again = _since(repo, _now(2), superseded)
    assert again["lines"] == first["lines"]


def test_a_profile_follows_the_same_version_rule() -> None:
    choice = resolve("handover", None)
    block: Any = {"available": True, "first_run": False, "gates_gained": ["review"], "gates_lost": [],
                  "lines": ["Closed since last run: 0", "Gates gained: x", "Gates lost: none"], "markdown": ""}
    level = {"levels_version": choice.model["version"]}
    assert across_models(block, level, choice.model["version"]) is block
    compared = across_models(block, level, "profile-handover-2026.11.1")
    assert compared["gates_gained"] is None
    assert compared["lines"][1] == ("Model changed since last run "
                                    f"(profile-handover-2026.11.1 → {choice.model['version']}); gates not compared")


def test_the_baseline_records_the_step() -> None:
    ctx = {"run_id": "r", "measured_commit": {"head_sha": "abc"}, "level": _now(3)}
    record = baseline_record(ctx)
    assert record is not None and record["step"] == 3
    below = {**_now(None), "next_step": {"step": 1, "blockers": []}}
    record = baseline_record({**ctx, "level": below})
    assert record is not None and record["step"] == 0
    record = baseline_record({**ctx, "level": {**_now(None), "next_step": None}})
    assert record is not None and "step" not in record


def test_counts_only_keeps_both_steps_and_the_earlier_version(repo: Path) -> None:  # noqa: F811
    _store(repo, OLDER, LEGACY_HELD)
    ctx: dict[str, Any] = {"since_last_run": _since(repo, _now(2)),
                           "prior_level": {"prior_level_version": 3, "levels_version": OLDER, "tags": [],
                                           "baseline": {"run_id": "p", "head_sha": "a" * 40, "held_gates": [],
                                                        "step": 4}}}
    kept = counts_only(ctx)
    since = kept["since_last_run"]
    assert (since["previous_levels_version"], since["previous_step"], since["step"]) == (OLDER, 4, 2)
    assert kept["prior_level"]["baseline"]["step"] == 4


def test_the_published_run_states_it_in_the_log_and_stores_the_step(ci2: Path) -> None:  # noqa: F811
    from assess_core import build_and_publish_run

    assess = ci2 / ".assess"
    first = build_and_publish_run(repo_root=ci2, run_date="2026-11-21", non_interactive=True)
    stored = load_baseline(assess)
    assert stored is not None and stored["step"] == first["level"]["step"]
    data = json.loads((assess / "prior-level.json").read_text(encoding="utf-8"))
    data["levels_version"] = OLDER
    data["baseline"]["held_gates"] = LEGACY_HELD
    del data["baseline"]["step"]
    (assess / "prior-level.json").write_text(json.dumps(data), encoding="utf-8")
    second = build_and_publish_run(repo_root=ci2, run_date="2026-11-22", non_interactive=True)
    step = second["level"]["step"]
    assert step != 4
    entry = (assess / "log.md").read_text(encoding="utf-8").split("## 2026-11-22")[1]
    assert f"- Step 4 last run, Step {step} now" in entry and f"Model changed since last run ({OLDER}" in entry
    assert "Gates gained" not in entry and "Gates lost" not in entry
    assert f"Step 4 last run, Step {step} now" in second["headline"]["summary_markdown"]


def test_the_gate_loss_opt_in_still_judges_a_loss_across_versions(ci2: Path) -> None:  # noqa: F811
    """The card compares no gate across versions; the CI gate still checks that every gate the
    committed baseline held is held now: an upgrade with every gate still held passes, a loss fails."""
    from assess_core import build_and_publish_run
    from lib.assess_config import load_gate_config

    assess = ci2 / ".assess"
    build_and_publish_run(repo_root=ci2, run_date="2026-11-21", non_interactive=True)
    (assess / "config.toml").write_text("[gate]\nfail_on_gate_loss = true\n", encoding="utf-8")

    def rerun(day: str) -> Any:
        (assess / "run-context.json").unlink()
        data = json.loads((assess / "prior-level.json").read_text(encoding="utf-8"))
        data["levels_version"] = OLDER
        data["baseline"]["held_gates"] = ["instructions"]
        (assess / "prior-level.json").write_text(json.dumps(data), encoding="utf-8")
        return build_and_publish_run(repo_root=ci2, run_date=day, non_interactive=True)

    kept = rerun("2026-11-22")
    assert kept["since_last_run"]["gates_lost"] is None
    verdict = evaluate(kept, load_gate_config(ci2))
    assert verdict["failed"] is False and "gates_not_compared" not in verdict
    (ci2 / "CLAUDE.md").unlink()
    _commit(ci2, "2026-11-05T10:00:00Z", "drop CLAUDE.md")
    lost = rerun("2026-11-23")
    verdict = evaluate(lost, load_gate_config(ci2))
    assert verdict["failed"] is True
    assert "FAIL gate lost: instructions" in format_verdict(verdict)
