"""Named maturity-model profiles and the model choice of a single-repository run (lib/profiles.py, #1150).

Pins that every shipped profile keeps the default rows it shares and the default Steps
unchanged, that a profile may add a row the default model lacks but not change a Step or read
a block no collector produces (#1667), that a run
meeting every handover practice reads "Ready for handover" and that the same run without CI
running the tests names that one gap, that a custom model's own practices are marked, that a
single-repository run gives the Step /fleet gives for the same model and blocks, and the
command-line refusals.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

import pytest

from lib.run import core_scans
from lib.fleet.fleet_level import repo_level
from lib.scoring.level_signals import signal_path_validator
from lib.scoring.level_tally import LEVEL_READS, default_model
from lib.scoring.step_reading import step_reading
from lib.top_card import PROFILES_URL
from lib.profiles import (PROFILES_DIR, ModelChoice, ProfileError, add_model_arguments, model_lines,
                          non_default_ids, profile_names, profile_path, resolve, single_repo_choice)
from test_headline import ci2  # noqa: F401 - ci2 is a fixture

# Run-context blocks that meet every handover practice.
HANDOVER_MET: dict[str, Any] = {
    "layer_grades": {"instruction_file_present": True},
    "ci_checks": {"lint_runs": True, "enforced_check_runs": True},
    "coverage_gate": {"enforced_meets_minimum": True},
    "review_evidence": {"present": True},
    "doc_staleness": {"summary": {"stale_pct": 10}},
    "secrets_guard": {"configured": True, "enforcement": {"available": True, "present": True, "source": "ci"}},
    # the rows the cumulative gates read (#1641): a named check, a kept claim, the line budget,
    # wide review, committed agent permissions and a boundary map
    "agent_environment": {"available": True, "check": {"named_total": 1}},
    "instruction_claims": {"total": 1, "verified": 1, "failed": 0},
    "nested_instructions": {"available": True, "budget": {"claude_code": {"files": ["CLAUDE.md"], "lines": 40}}},
    "review_reality": {"reviewed_share": 0.9, "approved_share": 0.7},
    "agent_ops": {"summary": {"permissions_encoded": True}},
    "structure_drift": {"tier_0": {"boundary_patterns": 2}},
}

CUSTOM = """version = "my-1"

[[rows]]
id = "layer-0-instructions"
title = "Agent instructions"
scope = "team"
aggregation = "min"

  [[rows.levels]]
  level = 1
  truth = ["agent_context"]
  criteria = [{ signal = "layer_grades.instruction_file_present", op = "eq", value = true }]

[[rows]]
id = "fresh-docs"
title = "Very fresh docs"
scope = "team"
aggregation = "min"

  [[rows.levels]]
  level = 1
  truth = ["docs"]
  criteria = [{ signal = "doc_staleness.summary.stale_pct", op = "lte", value = 5 }]

[[steps]]
step = 1
name = "Assisted"

[[steps]]
step = 2
name = "Supervised agent changes"
gates = [{ id = "instructions", row = "layer-0-instructions", level = 1 }]
"""


def _blocks(**over: Any) -> dict[str, Any]:
    ctx = {**HANDOVER_MET, **over}
    return {k: v for k, v in ctx.items() if v is not None}


def _summary(ctx: dict[str, Any], choice: ModelChoice | None) -> list[str]:
    level = core_scans.level(*(ctx.get(k) for k in LEVEL_READS), choice)
    return list(core_scans.headline(level, None, choice)["summary_lines"])


def _custom(tmp_path: Path) -> Path:
    path = tmp_path / "my.toml"
    path.write_text(CUSTOM, encoding="utf-8")
    return path


def test_the_shipped_profiles_are_handover_and_citizen() -> None:
    assert profile_names() == ("citizen", "handover")


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_a_profile_keeps_the_default_rows_it_shares_and_the_default_steps(name: str) -> None:
    choice = resolve(name, None, signal_path_validator())
    assert choice.kind == "profile" and choice.label == f"profile: {name}"
    # a profile may add rows (#1667), but a row sharing a default row's id redefines nothing
    default_ids = {row["id"] for row in default_model()["rows"]}
    assert [cid for cid in non_default_ids(choice.model) if cid.rpartition(".")[0] in default_ids] == []
    default_steps = {s["step"]: s for s in default_model()["steps"]}
    for step in choice.model["steps"]:
        assert step == default_steps[step["step"]]
    assert choice.model["version"].startswith(f"profile-{name}-")


EXTRA_ROW = """
[[rows]]
id = "fresh-docs"
title = "Very fresh docs"
scope = "team"
aggregation = "min"

  [[rows.levels]]
  level = 1
  truth = ["docs"]
  criteria = [{ signal = "SIGNAL", op = "lte", value = 5 }]
"""


def _profiles_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    """A profiles directory holding one invented profile, ``extra``, with its own verdict words
    (a profile without them fails at load, #1696), which the loader reads."""
    import lib.profiles

    directory = tmp_path / "profiles"
    directory.mkdir()
    (directory / "extra.toml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(lib.profiles, "PROFILES_DIR", directory)
    monkeypatch.setitem(lib.profiles.READY_WORDS, "extra", ("Meets the extra bar", "Below the extra bar"))


def _extra(signal: str = "doc_staleness.summary.stale_pct", steps_from: str = "", steps_to: str = "") -> str:
    """The handover profile with one row the default model lacks, as profile ``extra``."""
    import re

    text = re.sub(r'(?m)^version = ".*"$', 'version = "profile-extra-2026.11.28"',
                  profile_path("handover").read_text(encoding="utf-8"))
    return text.replace(steps_from, steps_to) + EXTRA_ROW.replace("SIGNAL", signal)


def test_a_profile_may_hold_a_row_the_default_model_lacks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _profiles_dir(tmp_path, monkeypatch, _extra())
    for choice in (resolve("extra", None, signal_path_validator()), single_repo_choice("extra", None)):
        assert choice.kind == "profile"
        assert non_default_ids(choice.model) == ["fresh-docs.1"]
    lines = _summary(_blocks(), resolve("extra", None))
    assert lines[1] == ("Below the extra bar (profile: extra). "
                        "Missing: Very fresh docs (not met) [not in the default model].")


def test_a_profile_whose_steps_differ_from_the_default_is_refused(tmp_path: Path,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    _profiles_dir(tmp_path, monkeypatch, _extra(steps_from='name = "Supervised agent changes"',
                                                steps_to='name = "Handover ready"'))
    with pytest.raises(ProfileError, match="profile extra: Step 2 is not the default model's Step 2"):
        resolve("extra", None)


def test_a_profile_row_reading_a_block_no_collector_produces_is_refused(tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    _profiles_dir(tmp_path, monkeypatch, _extra(signal="change_ledger.unlinked_count"))
    with pytest.raises(ProfileError, match="profile extra: row fresh-docs reads change_ledger, "
                                           "which no collector produces"):
        resolve("extra", None)


def test_the_second_path_of_an_eq_signal_row_is_checked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = _extra().replace('criteria = [{ signal = "doc_staleness.summary.stale_pct", op = "lte", value = 5 }]',
                            'criteria = [{ signal = "doc_staleness.summary.stale_pct", op = "eq", '
                            'eq_signal = "change_ledger.stale_pct" }]')
    _profiles_dir(tmp_path, monkeypatch, text)
    with pytest.raises(ProfileError, match="row fresh-docs reads change_ledger, which no collector produces"):
        resolve("extra", None)


def test_the_collector_blocks_are_the_scan_names() -> None:
    from lib.profiles import collector_blocks
    from lib.scoring.level_signals import scan_names

    assert collector_blocks() == scan_names()


def test_the_level_reads_every_block_a_shipped_profile_reads() -> None:
    from lib.scoring.level_tally import DEFAULT_BLOCKS, PROFILE_BLOCKS, model_blocks

    shipped = {b for name in profile_names() for b in model_blocks(resolve(name, None).model)}
    assert set(PROFILE_BLOCKS) == shipped - set(DEFAULT_BLOCKS)
    assert set(PROFILE_BLOCKS) <= set(LEVEL_READS)


def test_profile_blocks_are_the_blocks_outside_the_default_model(tmp_path: Path) -> None:
    from lib.scoring.level_tally import profile_blocks

    (tmp_path / "extra.toml").write_text(_extra(signal="ai_usage.agent_share"), encoding="utf-8")
    assert profile_blocks(tmp_path) == ("ai_usage",)
    assert profile_blocks(tmp_path / "none") == ()


def test_a_single_repository_run_reads_a_profile_block(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.profiles

    _profiles_dir(tmp_path, monkeypatch, _extra(signal="ai_usage.agent_share"))
    with pytest.raises(ProfileError, match="profile: extra reads ai_usage"):
        single_repo_choice("extra", None)
    monkeypatch.setattr(lib.profiles, "PROFILE_BLOCKS", ("ai_usage",))
    assert non_default_ids(single_repo_choice("extra", None).model) == ["fresh-docs.1"]


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_a_profile_justifies_each_practice_in_one_line(name: str) -> None:
    text = profile_path(name).read_text(encoding="utf-8")
    for cid in (f"{r['id']}.{lv['level']}" for r in resolve(name, None).model["rows"] for lv in r["levels"]):
        assert f"# - {cid}: " in text, cid


def test_handover_met_reads_ready_for_handover() -> None:
    lines = _summary(_blocks(), resolve("handover", None))
    assert lines[:2] == ["Maturity model: profile handover, not the default.",
                         "Ready for handover (profile: handover)."]
    assert lines[2].startswith("Holding Step 4 of 4")


def test_without_ci_running_the_tests_the_one_gap_is_named() -> None:
    lines = _summary(_blocks(ci_checks={"lint_runs": True, "enforced_check_runs": False}),
                     resolve("handover", None))
    assert lines[1] == ("Not ready for handover (profile: handover). "
                        "Missing: CI and the agent's local check (not met).")
    assert lines[2].startswith("Step 2 of 4: ")


def test_a_practice_not_measured_is_missing_with_its_reason() -> None:
    lines = _summary(_blocks(review_evidence=None), resolve("handover", None))
    assert lines[1] == ("Not ready for handover (profile: handover). "
                        "Missing: Review on merged pull requests (not measured: scan did not run). "
                        "Missing: Review on merged pull requests, level 2 (waits on layer-7-review.1).")


def test_an_owner_exclusion_does_not_read_ready() -> None:
    excluded = {"exclusions": [{"id": "layer-7-review.1", "kind": "not_applicable", "source": "config"}]}
    lines = _summary(_blocks(owner_exclusions=excluded), resolve("handover", None))
    assert lines[1].startswith("Not ready for handover (profile: handover). Missing: "
                               "Review on merged pull requests (excluded by owner: ")


def test_citizen_has_its_own_words() -> None:
    choice = resolve("citizen", None)
    assert _summary(_blocks(), choice)[1] == "Meets the citizen bar (profile: citizen)."
    lines = _summary(_blocks(layer_grades={"instruction_file_present": False}), choice)
    assert lines[1] == "Below the citizen bar (profile: citizen). Missing: Agent instructions (not met)."
    hook_only = _blocks(secrets_guard={"configured": True,
                                       "enforcement": {"available": True, "present": False, "source": None}})
    assert _summary(hook_only, choice)[1] == ("Below the citizen bar (profile: citizen). "
                                              "Missing: Secrets guard, level 2 (not met).")


def test_a_custom_model_marks_the_practices_the_default_does_not_define(tmp_path: Path) -> None:
    choice = single_repo_choice(None, _custom(tmp_path), signal_path_validator())
    assert choice.kind == "file" and choice.label == "model: my.toml"
    lines = _summary(_blocks(), choice)
    assert lines[0] == "Maturity model: my.toml, a custom file, not the default."
    assert lines[1] == ("Not every practice met (model: my.toml). "
                        "Missing: Very fresh docs (not met) [not in the default model].")
    assert lines[2] == "Not in the default model: Very fresh docs."


def test_a_level_above_one_is_named() -> None:
    model = default_model()
    choice = ModelChoice(model, "file", "copy.toml")
    failed = _blocks(instruction_claims={"total": 1, "verified": 0, "failed": 1})
    lines = model_lines(core_scans.level(*(failed.get(k) for k in LEVEL_READS), choice), choice)
    assert "Agent instructions, level 2 (" in lines[1]


def test_the_default_model_adds_no_lines() -> None:
    choice = resolve(None, None)
    assert choice.kind == "default" and choice.label == "model: default"
    level = core_scans.level(*(_blocks().get(k) for k in LEVEL_READS), None)
    assert model_lines(level, choice) == [] and model_lines(level, None) == []
    assert not any("Maturity model" in line for line in _summary(_blocks(), None))


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_the_single_repository_step_is_the_fleet_step(name: str, tmp_path: Path) -> None:
    for choice in (resolve(name, None), single_repo_choice(None, _custom(tmp_path))):
        for ctx in (_blocks(), _blocks(ci_checks={"enforced_check_runs": False}), {}):
            mine = core_scans.level(*(ctx.get(k) for k in LEVEL_READS), choice)
            fleet = repo_level(choice.model, {"scans": ctx})  # type: ignore[typeddict-item]
            assert mine == fleet


def test_a_model_reading_a_block_the_level_does_not_read_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "wide.toml"
    path.write_text(CUSTOM.replace("doc_staleness.summary.stale_pct", "ai_usage.agent_share"), encoding="utf-8")
    assert resolve(None, path).kind == "file"
    with pytest.raises(ProfileError, match="model: wide.toml reads ai_usage, which the single-repository"):
        single_repo_choice(None, path)


def test_resolve_refusals(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="unknown profile 'nope'; the profiles are: citizen, handover"):
        resolve("nope", None)
    with pytest.raises(ProfileError, match="pass one"):
        resolve("handover", tmp_path / "x.toml")
    with pytest.raises(ProfileError):
        resolve(None, tmp_path / "missing.toml")
    bad = tmp_path / "bad.toml"
    bad.write_text('version = "x"\nunknown = 1\n', encoding="utf-8")
    with pytest.raises(ProfileError):
        resolve(None, bad)


def test_the_flags_are_mutually_exclusive() -> None:
    parser = argparse.ArgumentParser()
    add_model_arguments(parser)
    assert vars(parser.parse_args(["--profile", "handover"])) == {"profile": "handover", "levels": None}
    with pytest.raises(SystemExit):
        parser.parse_args(["--profile", "handover", "--levels", "x.toml"])
    only = argparse.ArgumentParser()
    add_model_arguments(only, levels=False)
    assert vars(only.parse_args([])) == {"profile": None}


def test_the_profiles_directory_holds_only_profiles() -> None:
    assert sorted(p.name for p in PROFILES_DIR.iterdir()) == ["citizen.toml", "handover.toml"]


def test_assess_core_refuses_an_unknown_profile(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    from assess_core import main

    assert main([str(tmp_path), "--profile", "nope"]) == 2
    assert "unknown profile 'nope'" in capsys.readouterr().err


def test_a_mutation_refresh_needs_the_runs_model() -> None:
    from assess_core import _model_differs

    handover = resolve("handover", None)
    profile_level = {"levels_version": handover.model["version"]}
    assert _model_differs(profile_level, None)
    assert not _model_differs(profile_level, handover)
    assert not _model_differs({"levels_version": default_model()["version"]}, None)
    assert not _model_differs({"levels_version": "default-2026.11.10"}, None)  # an older default
    assert not _model_differs({"available": False}, handover)


def test_a_profile_run_names_the_profile_at_the_top_of_the_report(ci2: Path) -> None:  # noqa: F811
    from assess_core import build_and_publish_run

    choice = single_repo_choice("handover", None, signal_path_validator())
    ctx = build_and_publish_run(repo_root=ci2, run_date="2026-11-23", non_interactive=True, model=choice)
    assert ctx["level"]["levels_version"] == choice.model["version"]
    lines = ctx["headline"]["summary_lines"]
    assert lines[0] == "Maturity model: profile handover, not the default."
    assert lines[1].startswith("Not ready for handover (profile: handover). Missing: ")
    # the markdown links the profile to its file (#1253)
    assert ctx["headline"]["summary_markdown"].startswith(
        f"Maturity model: [profile handover]({PROFILES_URL}/handover.toml), not the default.")


def _fleet_cli() -> Any:
    from test_fleet_cli import fleet_cli

    return fleet_cli


def test_fleet_profile_is_the_profiles_levels_file() -> None:
    fleet_cli = _fleet_cli()
    args = fleet_cli._parse_args(["root", "--out", "o", "--profile", "handover"])
    assert args.levels == str(profile_path("handover"))
    for argv in (["--profile", "nope"], ["--profile", "handover", "--levels", "x.toml"]):
        with pytest.raises(SystemExit) as exc:
            fleet_cli._parse_args(["root", "--out", "o", *argv])
        assert exc.value.code == 2


@pytest.mark.parametrize("flags", [["--profile", "handover"], ["--levels", "my.toml"]])
def test_assess_and_fleet_give_one_step_for_one_model(flags: list[str], ci2: Path,  # noqa: F811
                                                      tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import json

    from assess_core import build_and_publish_run

    _custom(tmp_path)
    monkeypatch.chdir(tmp_path)
    listing = tmp_path / "list.txt"
    listing.write_text(f"{ci2}\n", encoding="utf-8")
    assert _fleet_cli().main(["--from-list", str(listing), *flags, "--out", "out", "--no-history"]) == 0
    fleet = json.loads((tmp_path / "out" / "level.json").read_text(encoding="utf-8"))
    (repo_result,) = fleet["repos"].values()
    choice = single_repo_choice(*((flags[1], None) if flags[0] == "--profile" else (None, flags[1])))
    ctx = build_and_publish_run(repo_root=ci2, run_date="2026-11-23", non_interactive=True, model=choice)
    assert fleet["levels_version"] == ctx["level"]["levels_version"] == choice.model["version"]
    assert ctx["level"]["step"] == repo_result["step"]
    assert {c["id"]: c["state"] for c in ctx["level"]["conditions"]} == \
        {c["id"]: c["state"] for c in repo_result["conditions"]}


def test_a_mutation_refresh_under_another_model_stops_before_mutating(tmp_path: Path,
                                                                       capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from assess_core import run_opt_in_mutation

    (tmp_path / ".assess").mkdir()
    ctx = {"level": {"levels_version": resolve("handover", None).model["version"]},
           "test_focus": {"targets": [{"path": "a.py", "tests": ["test_a.py"]}]}}
    (tmp_path / ".assess" / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    assert run_opt_in_mutation(tmp_path) == 2
    assert "needs the --profile or --levels the run used" in capsys.readouterr().err


def test_the_step_line_keeps_its_glossary_link_under_a_profile() -> None:
    choice = resolve("handover", None)
    level = core_scans.level(*(_blocks().get(k) for k in LEVEL_READS), choice)
    paragraphs = core_scans.headline(level, None, choice)["summary_markdown"].split("\n\n")
    assert paragraphs[0] == f"Maturity model: [profile handover]({PROFILES_URL}/handover.toml), not the default."
    # #1697: the readiness verdict is the bold headline; the Step line keeps its link, not bold
    assert paragraphs[1] == f"**Ready for handover ([profile: handover]({PROFILES_URL}/handover.toml)).**"
    assert paragraphs[2].startswith("Holding [Step](") and "#step) 4 of 4" in paragraphs[2]


def test_a_custom_model_may_not_take_a_shipped_version(tmp_path: Path) -> None:
    for version in (default_model()["version"], "profile-handover-2026.11.23", "default", "handover"):
        path = tmp_path / "copy.toml"
        path.write_text(CUSTOM.replace('version = "my-1"', f'version = "{version}"'), encoding="utf-8")
        with pytest.raises(ProfileError, match="name the shipped models"):
            resolve(None, path)


def test_an_unmeasured_hazard_is_missing() -> None:
    from lib.card_facts import holds as _holds

    hazard: Any = {"id": "x.1", "row": "x", "level": 1, "grade": None, "counted": False,
                   "state": "not_measured", "polarity": "hazard"}
    assert not _holds(hazard)
    assert _holds({**hazard, "state": "unmet"}) and not _holds({**hazard, "state": "met"})
    assert not _holds({**hazard, "polarity": "positive", "state": "not_applicable"})


def test_a_custom_steps_own_name_words_the_summary(tmp_path: Path) -> None:
    path = tmp_path / "named.toml"
    path.write_text(CUSTOM.replace('name = "Supervised agent changes"', 'name = "Handover ready"'), encoding="utf-8")
    # at the top Step the card holds the Step (below it, tests/test_top_card.py pins the name)
    lines = _summary(_blocks(), resolve(None, path))
    assert any(line.startswith("Holding Step 2 of 2") for line in lines)
    assert any(line.startswith("Holding Step 4 of 4") and "Handover" not in line
               for line in _summary(_blocks(), resolve("handover", None)))


def test_each_missing_practice_is_its_own_short_sentence() -> None:
    lines = _summary({}, resolve("handover", None))
    sentences = [x for x in lines[1].split(". ") if x]
    assert sentences[0] == "Not ready for handover (profile: handover)"
    assert len(sentences) == 1 + 11 and all(x.startswith("Missing: ") for x in sentences[1:])
    assert max(len(x.split()) for x in sentences) <= 25


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_a_profile_run_never_writes_an_unlabelled_badge(name: str, ci2: Path) -> None:  # noqa: F811
    import json

    from assess_core import build_and_publish_run

    choice = single_repo_choice(name, None, signal_path_validator())
    ctx = build_and_publish_run(repo_root=ci2, run_date="2026-11-23", non_interactive=True, model=choice)
    summary = ctx["headline"]["summary"]
    # a next Step not measured leads with "Step N, Step N+1 not measured" (#1640)
    lead = step_reading(ctx["level"]) or f"Step {ctx['level']['step']} · "
    assert summary.startswith(lead) and summary.endswith(f" (profile: {name})")
    badge = json.loads((ci2 / ".assess" / "badge.json").read_text(encoding="utf-8"))
    assert badge["message"] == summary
    assert f"- **Readiness:** {summary}\n" in (ci2 / ".assess" / "log.md").read_text(encoding="utf-8")


def test_a_custom_model_labels_the_summary(tmp_path: Path) -> None:
    choice = resolve(None, _custom(tmp_path))
    level = core_scans.level(*(_blocks().get(k) for k in LEVEL_READS), choice)
    assert core_scans.headline(level, None, choice)["summary"].endswith(f" ({choice.label})")


def test_the_default_runs_summary_is_unchanged() -> None:
    from lib.scoring.headline import headline

    level = core_scans.level(*(_blocks().get(k) for k in LEVEL_READS), None)
    plain = headline(level, default_model())["summary"]
    assert core_scans.headline(level, None, None)["summary"] == plain
    assert core_scans.headline(level, None, resolve(None, None))["summary"] == plain
    assert "(" not in plain


@pytest.mark.parametrize(("version", "hint"), [
    ("profile-handover-1", "the run used profile handover: pass --profile handover"),
    ("default-2026.11.10", "the run used the default model: pass neither flag"),
    ("team-1", "the run used the custom model team-1: pass --levels with that file"),
])
def test_the_mutation_refresh_error_names_the_runs_model(version: str, hint: str) -> None:
    from assess_core import _model_hint

    assert _model_hint({"levels_version": version}) == hint


# Fail-closed verdict words (#1696): a profile without words of its own never loads.

def test_a_profile_with_no_ready_words_fails_at_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.profiles as profiles
    shelf = tmp_path / "profiles"
    shelf.mkdir()
    (shelf / "audit.toml").write_text(profile_path("handover").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(profiles, "PROFILES_DIR", shelf)
    with pytest.raises(ProfileError) as info:
        resolve("audit", None)
    message = str(info.value)
    assert "'audit'" in message and "READY_WORDS" in message and "lib/profiles.py" in message
    with pytest.raises(ProfileError, match="READY_WORDS"):
        single_repo_choice("audit", None)


def test_a_hand_built_profile_choice_without_words_never_reads_ready() -> None:
    choice = ModelChoice(resolve("handover", None).model, "profile", "audit")
    with pytest.raises(ProfileError, match="READY_WORDS"):
        _summary(_blocks(), choice)


@pytest.mark.parametrize("name", ["handover", "citizen"])
def test_every_shipped_profile_has_its_own_ready_words(name: str) -> None:
    from lib.profiles import READY_WORDS
    assert name in READY_WORDS


def test_the_default_model_keeps_the_generic_words() -> None:
    choice = ModelChoice(default_model(), "file", "copy.toml")
    lines = _summary(_blocks(), choice)
    assert lines[1].startswith(("Every practice met (model: copy.toml).",
                                "Not every practice met (model: copy.toml)."))
