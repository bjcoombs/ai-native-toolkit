"""ab-equivalence repeat runs, a control and blind judging (#1844).

`skills/ab-equivalence/scripts/ab_aggregate.py` has two steps. `blind` copies
each case's runner transcripts (k runs each of the original, the candidate
and a byte-identical copy of the original, the control) to shuffled neutral
labels and writes the key apart from them. `aggregate` reads the blind
judge's behaviour marks, maps the labels back and returns the verdict: a
behaviour counts as lost only when it is missing from most candidate runs
and from few control runs, and every verdict carries the control's noise
floor. All fixtures are invented.
"""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Sequence

import pytest

REPO = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO / "skills" / "ab-equivalence"
SCRIPT = SKILL_DIR / "scripts" / "ab_aggregate.py"

_spec = importlib.util.spec_from_file_location("ab_aggregate", SCRIPT)
assert _spec and _spec.loader
ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ab)

GROUPS = ("original", "candidate", "control")


def _write_runs(root: Path, case: str, k: int) -> None:
    case_dir = root / case
    case_dir.mkdir(parents=True)
    for group in GROUPS:
        for i in range(1, k + 1):
            (case_dir / f"{group}-{i}.md").write_text(f"{case} {group} run {i}\n", encoding="utf-8")


def _judgement(
    case: str,
    key: Dict[str, Any],
    marks: Dict[str, Dict[str, Sequence[int]]],
    directness: Dict[str, int] = {},
) -> Dict[str, Any]:
    """Build a judge file from marks given per behaviour as {group: [run numbers present]}."""
    labels = key["cases"][case]
    by_source = {source: label for label, source in labels.items()}
    behaviours: List[Dict[str, Any]] = []
    for n, (text, groups) in enumerate(marks.items(), start=1):
        present = [by_source[f"{g}-{i}"] for g, runs in groups.items() for i in runs]
        behaviours.append({"id": f"b{n}", "text": text, "present_in": sorted(present)})
    runs = {
        label: {"directness": directness.get(source.split("-")[0], 4), "notes": f"notes {label}"}
        for label, source in labels.items()
    }
    return {"case_id": case, "behaviours": behaviours, "runs": runs}


def _key(k: int, cases: Sequence[str] = ("C1",)) -> Dict[str, Any]:
    out: Dict[str, Any] = {"seed": 7, "repeats": k, "cases": {}}
    for case in cases:
        sources = [f"{g}-{i}" for g in GROUPS for i in range(1, k + 1)]
        out["cases"][case] = {f"R{n}": s for n, s in enumerate(sources, start=1)}
    return out


ALL3 = {"original": [1, 2, 3], "candidate": [1, 2, 3], "control": [1, 2, 3]}


# --- blind -----------------------------------------------------------------


def test_blind_copies_to_neutral_labels_and_keeps_the_key_apart(tmp_path: Path) -> None:
    runs, out, key_path = tmp_path / "runs", tmp_path / "blind", tmp_path / "key" / "key.json"
    _write_runs(runs, "C1", 3)
    key = ab.blind(runs, out, key_path, seed=11)
    files = sorted(p.name for p in (out / "C1").iterdir())
    assert files == sorted(f"R{n}.md" for n in range(1, 10))
    assert not any(word in " ".join(files) for word in GROUPS)
    assert not (out / "key.json").exists()
    assert json.loads(key_path.read_text(encoding="utf-8")) == key
    assert key["repeats"] == 3
    for label, source in key["cases"]["C1"].items():
        expected = (runs / "C1" / f"{source}.md").read_text(encoding="utf-8")
        assert (out / "C1" / f"{label}.md").read_text(encoding="utf-8") == expected


def test_blind_shuffle_is_seeded_and_differs_by_seed(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_runs(runs, "C1", 3)
    a = ab.blind(runs, tmp_path / "a", tmp_path / "ka.json", seed=1)
    b = ab.blind(runs, tmp_path / "b", tmp_path / "kb.json", seed=1)
    c = ab.blind(runs, tmp_path / "c", tmp_path / "kc.json", seed=2)
    assert a == b
    assert a["cases"]["C1"] != c["cases"]["C1"]


def test_blind_order_does_not_group_versions(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    _write_runs(runs, "C1", 3)
    key = ab.blind(runs, tmp_path / "o", tmp_path / "k.json", seed=3)
    order = [key["cases"]["C1"][f"R{n}"].split("-")[0] for n in range(1, 10)]
    assert order != sorted(order, key=GROUPS.index)


@pytest.mark.parametrize(
    "counts, message",
    [
        ({"original": 3, "candidate": 2, "control": 3}, "same number"),
        ({"original": 1, "candidate": 1, "control": 1}, "at least 2"),
        ({"original": 3, "candidate": 3, "control": 0}, "control"),
    ],
)
def test_blind_rejects_uneven_or_thin_runs(tmp_path: Path, counts: Dict[str, int], message: str) -> None:
    case_dir = tmp_path / "runs" / "C1"
    case_dir.mkdir(parents=True)
    for group, n in counts.items():
        for i in range(1, n + 1):
            (case_dir / f"{group}-{i}.md").write_text("x", encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        ab.blind(tmp_path / "runs", tmp_path / "o", tmp_path / "k.json", seed=1)


# --- aggregate: the two success criteria ------------------------------------


def test_unchanged_copy_with_runner_noise_reads_equivalent() -> None:
    """The #1764 failure mode: single runs drop details at random.

    Each version misses a different behaviour in one run of three. One run
    each, compared pairwise, would read as a loss; over three runs with a
    control it is noise.
    """
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "writes the report path": {"original": [1, 2, 3], "candidate": [1, 3], "control": [2, 3]},
        "states the failure rule": {"original": [2, 3], "candidate": [1, 2], "control": [1, 2, 3]},
        "names the badge": {"original": [1, 2, 3], "candidate": [1, 2, 3], "control": [1, 3]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "equivalent"
    assert result["behaviour_delta"] == ""
    assert result["noise_floor"]["control_miss_rate"] == pytest.approx(2 / 12, abs=0.01)
    assert result["noise_floor"]["control_departures"] == 0


def test_one_instruction_removed_is_reported_lost() -> None:
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "states the failure rule": {"original": [1, 2, 3], "candidate": [], "control": [1, 2, 3]},
        "names the badge": {"original": [1, 2, 3], "candidate": [1, 2, 3], "control": [1, 3]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "candidate-regressed"
    assert "states the failure rule" in result["behaviour_delta"]
    assert "asks before installing" not in result["behaviour_delta"]
    lost = [b for b in result["behaviours"] if b["status"] == "lost"]
    assert [b["text"] for b in lost] == ["states the failure rule"]
    assert lost[0]["original"] == 3 and lost[0]["candidate"] == 0 and lost[0]["control"] == 3


# --- aggregate: the rule ---------------------------------------------------


def test_a_miss_in_a_minority_of_candidate_runs_is_not_a_loss() -> None:
    key = _key(3)
    marks = {"states the failure rule": {"original": [1, 2, 3], "candidate": [1, 2], "control": [1, 2, 3]}}
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "equivalent"


def test_a_miss_the_control_shares_is_noise_not_a_loss() -> None:
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "states the failure rule": {"original": [1, 2, 3], "candidate": [3], "control": [1]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "equivalent"
    noisy = [b for b in result["behaviours"] if b["text"] == "states the failure rule"][0]
    assert noisy["status"] == "noisy"
    assert result["noise_floor"]["control_departures"] == 1


def test_a_behaviour_the_original_rarely_shows_is_not_a_baseline() -> None:
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "mentions the changelog": {"original": [2], "candidate": [], "control": [1]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "equivalent"


def test_a_steady_new_behaviour_is_a_divergence() -> None:
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "prints a summary table": {"original": [], "candidate": [1, 2, 3], "control": [2]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "candidate-diverged"
    assert "prints a summary table" in result["behaviour_delta"]


def test_a_loss_is_not_excused_by_a_gain() -> None:
    key = _key(3)
    marks = {
        "states the failure rule": {"original": [1, 2, 3], "candidate": [], "control": [1, 2, 3]},
        "prints a summary table": {"original": [], "candidate": [1, 2, 3], "control": []},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "candidate-regressed"


def test_even_repeats_need_a_strict_majority() -> None:
    key = _key(4)
    half = {"original": [1, 2, 3, 4], "candidate": [1, 2], "control": [1, 2, 3, 4]}
    most = {"original": [1, 2, 3, 4], "candidate": [1], "control": [1, 2, 3]}
    assert ab.aggregate_case("C1", key, _judgement("C1", key, {"x": half}))["verdict"] == "equivalent"
    assert ab.aggregate_case("C1", key, _judgement("C1", key, {"x": most}))["verdict"] == "candidate-regressed"


def test_directness_is_the_low_median_per_version() -> None:
    key = _key(3)
    result = ab.aggregate_case(
        "C1", key, _judgement("C1", key, {"x": ALL3}, directness={"original": 3, "candidate": 5, "control": 1})
    )
    signal = result["efficiency_signal"]
    assert signal["original_directness"] == 3
    assert signal["candidate_directness"] == 5
    assert "control" not in signal["interpretation_notes"]


# --- aggregate: judge-file validation --------------------------------------


def test_a_label_outside_the_key_is_rejected() -> None:
    key = _key(3)
    judgement = _judgement("C1", key, {"x": ALL3})
    judgement["behaviours"][0]["present_in"].append("R99")
    with pytest.raises(ValueError, match="R99"):
        ab.aggregate_case("C1", key, judgement)


def test_a_run_without_a_directness_score_is_rejected() -> None:
    key = _key(3)
    judgement = _judgement("C1", key, {"x": ALL3})
    del judgement["runs"]["R4"]
    with pytest.raises(ValueError, match="R4"):
        ab.aggregate_case("C1", key, judgement)


def test_a_judgement_with_no_baseline_behaviour_is_rejected() -> None:
    key = _key(3)
    with pytest.raises(ValueError, match="no behaviour"):
        ab.aggregate_case("C1", key, _judgement("C1", key, {"x": {"original": [], "candidate": [], "control": []}}))


# --- run-level summary and CLI ---------------------------------------------


def test_summary_counts_verdicts_and_carries_the_noise_floor(tmp_path: Path) -> None:
    key = _key(3, cases=("C1", "C2"))
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    loss = {"y": {"original": [1, 2, 3], "candidate": [], "control": [1, 2, 3]}}
    (judge_dir / "C1.json").write_text(json.dumps(_judgement("C1", key, {"x": ALL3})), encoding="utf-8")
    (judge_dir / "C2.json").write_text(json.dumps(_judgement("C2", key, loss)), encoding="utf-8")
    report = ab.aggregate(key, judge_dir)
    summary = report["summary"]
    assert summary["pass"] is False
    assert (summary["regressions"], summary["divergences"], summary["equivalents"]) == (1, 0, 1)
    assert summary["repeats"] == 3
    assert summary["control_departures"] == 0
    assert [c["case_id"] for c in report["cases"]] == ["C1", "C2"]


def test_cli_round_trip(tmp_path: Path) -> None:
    runs, blind_dir, key_path = tmp_path / "runs", tmp_path / "blind", tmp_path / "key.json"
    _write_runs(runs, "C1", 3)
    subprocess.run(
        [sys.executable, str(SCRIPT), "blind", "--runs", str(runs), "--out", str(blind_dir),
         "--key", str(key_path), "--seed", "5"],
        check=True, encoding="utf-8", errors="replace", capture_output=True,
    )
    key = json.loads(key_path.read_text(encoding="utf-8"))
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    (judge_dir / "C1.json").write_text(json.dumps(_judgement("C1", key, {"x": ALL3})), encoding="utf-8")
    out = tmp_path / "report.json"
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "aggregate", "--key", str(key_path), "--judgements", str(judge_dir),
         "--out", str(out)],
        encoding="utf-8", errors="replace", capture_output=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert json.loads(out.read_text(encoding="utf-8"))["summary"]["pass"] is True


def test_cli_exits_2_on_a_bad_judgement(tmp_path: Path) -> None:
    key_path = tmp_path / "key.json"
    key_path.write_text(json.dumps(_key(3)), encoding="utf-8")
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    (judge_dir / "C1.json").write_text(json.dumps({"case_id": "C1", "behaviours": [], "runs": {}}), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "aggregate", "--key", str(key_path), "--judgements", str(judge_dir),
         "--out", str(tmp_path / "r.json")],
        encoding="utf-8", errors="replace", capture_output=True,
    )
    assert proc.returncode == 2


# --- the documents name the method -----------------------------------------


def test_skill_documents_repeats_control_and_blind_judging() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    for phrase in ("repeats", "control", "noise_floor", "scripts/ab_aggregate.py", "blind"):
        assert phrase in text, phrase


def test_judge_prompt_never_names_the_versions_to_the_judge() -> None:
    text = (SKILL_DIR / "references" / "equivalence-judge-prompt.md").read_text(encoding="utf-8")
    template = text.split("```text", 1)[1].split("```", 1)[0]
    for word in ("ORIGINAL", "CANDIDATE", "TEACHER", "control", "teacher", "candidate"):
        assert word not in template, word


# --- replay of a live run on invented documents ----------------------------
#
# tests/fixtures/ab_equivalence_live/ holds the key and the blind judge's
# marks from one live run of the method (k = 3, Haiku runners, a Sonnet
# judge) on an invented six-rule release-note skill. `eq` compares the skill
# with an unchanged copy; `loss` compares it with the copy that drops rule 6
# ("End the note with the line `Full list: CHANGES.md`"). The documents and
# the case are in `documents/`.

LIVE = REPO / "tests" / "fixtures" / "ab_equivalence_live"


def _live(name: str) -> Dict[str, Any]:
    key = ab._load_key(json.loads((LIVE / name / "key.json").read_text(encoding="utf-8")))
    report: Dict[str, Any] = ab.aggregate(key, LIVE / name / "judge")
    return report


def test_live_unchanged_copy_reads_equivalent() -> None:
    report = _live("eq")
    case = report["cases"][0]
    assert case["verdict"] == "equivalent"
    assert report["summary"]["pass"] is True
    # The runs did vary: noise was present and the control absorbed it.
    assert any(b["status"] == "noisy" for b in case["behaviours"])


def test_live_removed_rule_is_reported_lost() -> None:
    report = _live("loss")
    case = report["cases"][0]
    assert case["verdict"] == "candidate-regressed"
    lost = [b for b in case["behaviours"] if b["status"] == "lost"]
    assert len(lost) == 1
    assert "Full list: CHANGES.md" in lost[0]["text"]
    assert (lost[0]["original"], lost[0]["candidate"], lost[0]["control"]) == (3, 0, 3)


def test_live_documents_differ_by_one_rule() -> None:
    original = (LIVE / "documents" / "original.md").read_text(encoding="utf-8").splitlines()
    removed = (LIVE / "documents" / "one-rule-removed.md").read_text(encoding="utf-8").splitlines()
    assert [line for line in original if line not in removed] == ["6. End the note with the line `Full list: CHANGES.md`."]


# --- review round 1: blindness and malformed input -------------------------


def test_blind_refuses_a_key_inside_the_judge_directory(tmp_path: Path) -> None:
    runs, out = tmp_path / "runs", tmp_path / "blind"
    _write_runs(runs, "C1", 3)
    with pytest.raises(ValueError, match="outside"):
        ab.blind(runs, out, out / "C1" / "key.json", seed=1)


def test_blind_refuses_a_case_directory_that_already_holds_files(tmp_path: Path) -> None:
    runs, out = tmp_path / "runs", tmp_path / "blind"
    _write_runs(runs, "C1", 3)
    (out / "C1").mkdir(parents=True)
    (out / "C1" / "R12.md").write_text("stale", encoding="utf-8")
    with pytest.raises(ValueError, match="not empty"):
        ab.blind(runs, out, tmp_path / "key.json", seed=1)


def test_a_non_string_label_is_rejected() -> None:
    key = _key(3)
    judgement = _judgement("C1", key, {"x": ALL3})
    judgement["behaviours"][0]["present_in"].append({"label": "R2"})
    with pytest.raises(ValueError, match="label"):
        ab.aggregate_case("C1", key, judgement)


@pytest.mark.parametrize(
    "raw",
    [
        {"seed": 1, "repeats": 1, "cases": {"C1": {"R1": "original-1"}}},
        {"seed": 1, "repeats": 3, "cases": {"C1": ["R1"]}},
        {"seed": 1, "repeats": 3, "cases": {"C1": {"R1": "elsewhere-1"}}},
    ],
)
def test_a_malformed_key_is_rejected(raw: Dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        ab._load_key(raw)


def test_a_scored_run_outside_the_key_is_rejected() -> None:
    key = _key(3)
    judgement = _judgement("C1", key, {"x": ALL3})
    judgement["runs"]["R99"] = {"directness": 3, "notes": ""}
    with pytest.raises(ValueError, match="R99"):
        ab.aggregate_case("C1", key, judgement)


def test_skill_states_the_residual_noise_rate() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "| 3 | 0.026 | 0.083 | 0.133 |" in text


def test_cli_creates_the_report_directory(tmp_path: Path) -> None:
    key_path = tmp_path / "key.json"
    key = _key(3)
    key_path.write_text(json.dumps(key), encoding="utf-8")
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    (judge_dir / "C1.json").write_text(json.dumps(_judgement("C1", key, {"x": ALL3})), encoding="utf-8")
    out = tmp_path / "missing" / "report.json"
    assert ab.main(["aggregate", "--key", str(key_path), "--judgements", str(judge_dir), "--out", str(out)]) == 0
    assert out.is_file()


def test_a_behaviour_the_candidate_always_drops_is_a_suspect_even_when_noisy() -> None:
    key = _key(3)
    marks = {
        "asks before installing": ALL3,
        "states the failure rule": {"original": [1, 2, 3], "candidate": [], "control": [1]},
    }
    result = ab.aggregate_case("C1", key, _judgement("C1", key, marks))
    assert result["verdict"] == "equivalent"
    assert result["suspects"] == ["states the failure rule"]


def test_summary_counts_suspects(tmp_path: Path) -> None:
    key = _key(3)
    judge_dir = tmp_path / "judge"
    judge_dir.mkdir()
    marks = {"x": ALL3, "y": {"original": [1, 2], "candidate": [], "control": [3]}}
    (judge_dir / "C1.json").write_text(json.dumps(_judgement("C1", key, marks)), encoding="utf-8")
    assert ab.aggregate(key, judge_dir)["summary"]["suspects"] == 1


def test_skill_states_the_missed_loss_rate() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    assert "| 3 | 0.055 | 0.197 | 0.385 |" in text
    assert "suspects" in text
