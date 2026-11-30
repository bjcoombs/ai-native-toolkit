"""Blind the repeat runs of an A/B equivalence check and turn the judge's marks into verdicts (issue #1844).

A single runner transcript per version cannot tell a lost behaviour from
runner-to-runner variation: an unchanged copy of a document, compared with
itself one run each, reads "regressed" whenever one run happens to leave a
detail out. This script holds the two deterministic steps of the repeat
method in `../SKILL.md`:

`blind` reads `<runs>/<case>/{original,candidate,control}-<i>.md` (k runs of
each version per case; the control is a byte-identical copy of the original,
run the same way), checks every group has the same k >= 2, copies each
transcript to a shuffled neutral label `<out>/<case>/R<n>.md` and writes the
label-to-run key to `--key`, a path outside `<out>`. The judge reads only
`<out>`, so it never learns which run came from which version. It refuses a
key inside `<out>` and a case directory that already holds files, so neither
the key nor a stale run from an earlier round reaches the judge. The shuffle
is seeded per case, so a seed reproduces it.

`aggregate` reads the key and one judge file per case,
`<judgements>/<case>.json`:

    {"case_id": "C1",
     "behaviours": [{"id": "b1", "text": "...", "present_in": ["R2", "R7"]}],
     "runs": {"R1": {"directness": 4, "notes": "..."}, ...}}

maps the labels back and counts, per behaviour, the runs of each version
that show it. With k runs per version, "most" is more than k/2 and "few" is
fewer than k/2:

- a behaviour is in the original's baseline when most original runs show it;
- `lost`: a baseline behaviour most candidate runs miss and few control runs
  miss;
- `gained`: a non-baseline behaviour most candidate runs show and few
  control runs show;
- `noisy`: the candidate or the control departs from the original's majority
  but the control does not stay on the original's side - variation, not a
  change;
- `unchanged`: otherwise.

The case verdict is `candidate-regressed` on any `lost`, else
`candidate-diverged` on any `gained`, else `equivalent`. Every case carries
its noise floor: the control's and the candidate's miss rates over the
baseline behaviours and the number of behaviours where the control itself
departed from the original. Directness per version is the low median of its
runs' scores. `suspects` names each `noisy` behaviour that no candidate run
shows although some original run does: a real loss the control's noise hid
reads this way, so the caller re-runs at a higher k before trusting a pass.
`summary.pass` is true iff no case regressed.

Exit 0 on a result, 2 on a usage error or a malformed input.

Python 3.8 compatible and stdlib only.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import shutil
import statistics
import sys
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Sequence, Tuple, TypedDict

GROUPS = ("original", "candidate", "control")
_RUN_NAME = re.compile(r"^(original|candidate|control)-([0-9]+)\.md$")


class BehaviourCount(TypedDict):
    id: str
    text: str
    original: int
    candidate: int
    control: int
    status: str


class NoiseFloor(TypedDict):
    control_miss_rate: float
    candidate_miss_rate: float
    control_departures: int


class EfficiencySignal(TypedDict):
    original_directness: int
    candidate_directness: int
    interpretation_notes: str


class CaseResult(TypedDict):
    case_id: str
    verdict: str
    behaviour_delta: str
    efficiency_signal: EfficiencySignal
    repeats: int
    noise_floor: NoiseFloor
    behaviours: List[BehaviourCount]
    suspects: List[str]


class Key(TypedDict):
    seed: int
    repeats: int
    cases: Dict[str, Dict[str, str]]


# --- blind -----------------------------------------------------------------


def _case_runs(case_dir: Path) -> Tuple[int, List[str]]:
    counts: Dict[str, List[int]] = {g: [] for g in GROUPS}
    for path in sorted(case_dir.iterdir()):
        match = _RUN_NAME.match(path.name)
        if match:
            counts[match.group(1)].append(int(match.group(2)))
    sizes = {g: len(v) for g, v in counts.items()}
    for group, size in sizes.items():
        if size == 0:
            raise ValueError(f"{case_dir.name}: no {group} runs ({group}-1.md ...)")
    if len(set(sizes.values())) != 1:
        raise ValueError(f"{case_dir.name}: every version needs the same number of runs, got {sizes}")
    k = sizes["original"]
    if k < 2:
        raise ValueError(f"{case_dir.name}: repeats must be at least 2, got {k}")
    for group, numbers in counts.items():
        if sorted(numbers) != list(range(1, k + 1)):
            raise ValueError(f"{case_dir.name}: {group} runs must be numbered 1..{k}")
    return k, [f"{g}-{i}" for g in GROUPS for i in range(1, k + 1)]


def blind(runs: Path, out: Path, key_path: Path, seed: int) -> Key:
    """Copy every case's runs to shuffled neutral labels and write the key apart from them."""
    out_root, key_abs = out.resolve(), key_path.resolve()
    if key_abs == out_root or out_root in key_abs.parents:
        raise ValueError(f"the key must sit outside {out}, where the judge reads")
    case_dirs = sorted(p for p in runs.iterdir() if p.is_dir())
    if not case_dirs:
        raise ValueError(f"{runs}: no case directories")
    key: Key = {"seed": seed, "repeats": 0, "cases": {}}
    repeats: Optional[int] = None
    for case_dir in case_dirs:
        k, sources = _case_runs(case_dir)
        if repeats is not None and k != repeats:
            raise ValueError(f"{case_dir.name}: every case needs the same number of runs ({repeats}), got {k}")
        repeats = k
        order = list(sources)
        random.Random(f"{seed}:{case_dir.name}").shuffle(order)
        target = out / case_dir.name
        if target.exists() and any(target.iterdir()):
            raise ValueError(f"{target} is not empty; blind each round into a fresh directory")
        target.mkdir(parents=True, exist_ok=True)
        labels: Dict[str, str] = {}
        for n, source in enumerate(order, start=1):
            label = f"R{n}"
            shutil.copyfile(case_dir / f"{source}.md", target / f"{label}.md")
            labels[label] = source
        key["cases"][case_dir.name] = labels
    key["repeats"] = repeats or 0
    key_path.parent.mkdir(parents=True, exist_ok=True)
    key_path.write_text(json.dumps(key, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return key


# --- aggregate -------------------------------------------------------------


def classify(original: int, candidate: int, control: int, k: int) -> str:
    """Return lost / gained / noisy / unchanged for one behaviour's per-version run counts."""
    baseline = original * 2 > k
    if baseline:
        cand_departs = (k - candidate) * 2 > k
        ctrl_departs = (k - control) * 2 > k
        ctrl_few = (k - control) * 2 < k
    else:
        cand_departs = candidate * 2 > k
        ctrl_departs = control * 2 > k
        ctrl_few = control * 2 < k
    if cand_departs and ctrl_few:
        return "lost" if baseline else "gained"
    if cand_departs or ctrl_departs:
        return "noisy"
    return "unchanged"


def _directness(runs: Mapping[str, object], label: str, case_id: str) -> Tuple[int, str]:
    entry = runs.get(label)
    if not isinstance(entry, dict):
        raise ValueError(f"{case_id}: judge file has no runs entry for {label}")
    score = entry.get("directness")
    if not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 5:
        raise ValueError(f"{case_id}: {label} directness must be an integer 1-5")
    notes = entry.get("notes", "")
    return score, notes if isinstance(notes, str) else ""


def _parse_behaviours(case_id: str, judgement: Mapping[str, object], labels: Mapping[str, str]) -> List[Tuple[str, str, Dict[str, int]]]:
    raw = judgement.get("behaviours")
    if not isinstance(raw, list):
        raise ValueError(f"{case_id}: judge file needs a behaviours list")
    parsed: List[Tuple[str, str, Dict[str, int]]] = []
    for n, item in enumerate(raw, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"{case_id}: behaviour {n} is not an object")
        present = item.get("present_in")
        if not isinstance(present, list):
            raise ValueError(f"{case_id}: behaviour {n} needs a present_in list")
        counts = {g: 0 for g in GROUPS}
        for label in present:
            if not isinstance(label, str):
                raise ValueError(f"{case_id}: behaviour {n} has a present_in entry that is not a label string")
        for label in set(present):
            if label not in labels:
                raise ValueError(f"{case_id}: behaviour {n} names {label}, which is not in the key")
            counts[labels[label].split("-")[0]] += 1
        parsed.append((str(item.get("id", f"b{n}")), str(item.get("text", "")), counts))
    return parsed


def _control_departs(b: BehaviourCount, k: int) -> bool:
    if b["original"] * 2 > k:
        return (k - b["control"]) * 2 > k
    return b["control"] * 2 > k


def _rate(misses: int, total: int) -> float:
    return round(misses / total, 3) if total else 0.0


def aggregate_case(case_id: str, key: Key, judgement: Mapping[str, object]) -> CaseResult:
    """Map one case's blind judge marks back to versions and decide its verdict."""
    k = key["repeats"]
    labels = key["cases"].get(case_id)
    if labels is None:
        raise ValueError(f"{case_id}: not in the key")
    raw_runs = judgement.get("runs")
    runs: Mapping[str, object] = raw_runs if isinstance(raw_runs, dict) else {}
    unknown = sorted(str(label) for label in runs if label not in labels)
    if unknown:
        raise ValueError(f"{case_id}: judge file scores runs not in the key: {', '.join(unknown)}")
    scores: Dict[str, List[int]] = {g: [] for g in GROUPS}
    notes: Dict[str, List[str]] = {g: [] for g in GROUPS}
    for label in sorted(labels, key=lambda s: int(s[1:])):
        score, note = _directness(runs, label, case_id)
        group = labels[label].split("-")[0]
        scores[group].append(score)
        if note:
            notes[group].append(note)

    behaviours: List[BehaviourCount] = []
    for bid, text, counts in _parse_behaviours(case_id, judgement, labels):
        status = classify(counts["original"], counts["candidate"], counts["control"], k)
        behaviours.append(
            {
                "id": bid,
                "text": text,
                "original": counts["original"],
                "candidate": counts["candidate"],
                "control": counts["control"],
                "status": status,
            }
        )
    baseline = [b for b in behaviours if b["original"] * 2 > k]
    if not baseline:
        raise ValueError(f"{case_id}: no behaviour is shown by most original runs; the judgement is empty")

    lost = [b for b in behaviours if b["status"] == "lost"]
    gained = [b for b in behaviours if b["status"] == "gained"]
    verdict = "candidate-regressed" if lost else "candidate-diverged" if gained else "equivalent"
    shown = lost if lost else gained
    prefix = "Lost" if lost else "Gained"
    delta = "; ".join(
        f"{prefix}: {b['text']} (original {b['original']}/{k}, candidate {b['candidate']}/{k}, control {b['control']}/{k})"
        for b in shown
    )
    total = len(baseline) * k
    noise: NoiseFloor = {
        "control_miss_rate": _rate(sum(k - b["control"] for b in baseline), total),
        "candidate_miss_rate": _rate(sum(k - b["candidate"] for b in baseline), total),
        "control_departures": sum(1 for b in behaviours if _control_departs(b, k)),
    }
    signal: EfficiencySignal = {
        "original_directness": int(statistics.median_low(scores["original"])),
        "candidate_directness": int(statistics.median_low(scores["candidate"])),
        "interpretation_notes": f"original: {' | '.join(notes['original'])}; candidate: {' | '.join(notes['candidate'])}",
    }
    return {
        "case_id": case_id,
        "verdict": verdict,
        "behaviour_delta": delta,
        "efficiency_signal": signal,
        "repeats": k,
        "noise_floor": noise,
        "behaviours": behaviours,
        "suspects": [b["text"] for b in behaviours if b["status"] == "noisy" and b["candidate"] == 0 and b["original"] > 0],
    }


def _load_key(raw: object) -> Key:
    """Validate a key file read back from disk: repeats >= 2 and every label mapping to `<version>-<i>`."""
    if not isinstance(raw, dict) or not isinstance(raw.get("cases"), dict):
        raise ValueError("key file needs repeats and cases")
    repeats = raw.get("repeats")
    if not isinstance(repeats, int) or isinstance(repeats, bool) or repeats < 2:
        raise ValueError("key file repeats must be an integer of at least 2")
    cases: Dict[str, Dict[str, str]] = {}
    for case_id, labels in raw["cases"].items():
        if not isinstance(labels, dict):
            raise ValueError(f"key file case {case_id} must map labels to runs")
        for label, source in labels.items():
            if not isinstance(source, str) or not _RUN_NAME.match(f"{source}.md"):
                raise ValueError(f"key file case {case_id} label {label} names an unknown run")
        cases[str(case_id)] = {str(k): str(v) for k, v in labels.items()}
    seed = raw.get("seed", 0)
    return {"seed": seed if isinstance(seed, int) else 0, "repeats": repeats, "cases": cases}


def aggregate(key: Key, judgements: Path) -> Dict[str, object]:
    """Aggregate every case in the key; the output keeps the single-run schema's fields and adds the noise floor."""
    cases: List[CaseResult] = []
    for case_id in sorted(key["cases"]):
        path = judgements / f"{case_id}.json"
        if not path.is_file():
            raise ValueError(f"{case_id}: no judge file at {path}")
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"{case_id}: judge file is not an object")
        cases.append(aggregate_case(case_id, key, raw))
    verdicts = [c["verdict"] for c in cases]
    summary: Dict[str, object] = {
        "pass": "candidate-regressed" not in verdicts,
        "regressions": verdicts.count("candidate-regressed"),
        "divergences": verdicts.count("candidate-diverged"),
        "equivalents": verdicts.count("equivalent"),
        "repeats": key["repeats"],
        "control_departures": sum(c["noise_floor"]["control_departures"] for c in cases),
        "suspects": sum(len(c["suspects"]) for c in cases),
    }
    return {"cases": cases, "summary": summary}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("blind", help="copy runs to shuffled neutral labels and write the key")
    b.add_argument("--runs", type=Path, required=True)
    b.add_argument("--out", type=Path, required=True)
    b.add_argument("--key", type=Path, required=True)
    b.add_argument("--seed", type=int, required=True)
    a = sub.add_parser("aggregate", help="turn the blind judge marks into verdicts")
    a.add_argument("--key", type=Path, required=True)
    a.add_argument("--judgements", type=Path, required=True)
    a.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "blind":
            key = blind(args.runs, args.out, args.key, args.seed)
            print(f"blinded {len(key['cases'])} case(s), {key['repeats']} run(s) per version; key at {args.key}")
            return 0
        key = _load_key(json.loads(args.key.read_text(encoding="utf-8")))
        report = aggregate(key, args.judgements)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError) as exc:
        print(f"ab_aggregate: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report["summary"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
