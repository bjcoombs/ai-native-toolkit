"""Which attention rows are prescribed when scores tie (#1647).

``build_prescribed_actions`` and ``is_attention_low_signal`` in ``lib/keyhole/keyhole_signals.py``,
and that two runs of the core on one input give one Top 3.
"""
from __future__ import annotations

import time
from pathlib import Path

import pytest

import lib.keyhole.keyhole_signals as ks
from assess_core import build_and_publish_run
from assess_core_helpers import _seed_assess


def _rows(*scores: int) -> list[dict]:
    """Invented attention rows with these scores, in ranked order."""
    names = ["hidden_coupling", "lying_map", "unactioned_intent"]
    return [{"path": f"u{i}.py", "findings": names[:score], "score": score} for i, score in enumerate(scores)]


@pytest.mark.parametrize(("scores", "prescribed", "low_signal"), [
    ((2, 1, 1, 1, 1, 1, 1, 1), [0], True),  # a seven-way tie at 1 below a score-2 row
    ((1, 1), [0, 1], False),  # a two-way tie keeps both rows
    ((2, 1, 1), [0, 1, 2], False),
    ((1, 1, 1), [], True),  # three tie at the top: nothing is prescribed
    ((3, 2, 2, 2, 1), [0], True),  # the lone row under a held tie is not raised above it
    ((2, 2, 1, 1), [0, 1, 2], False),  # the three-row cap takes one of the lower pair
    ((3, 2, 1, 1, 1), [0, 1], True),
    ((4, 3, 2, 1, 1, 1), [0, 1, 2], False),  # a tie below the three slots holds nothing back
    ((), [], False),
])
def test_a_row_is_prescribed_only_when_tied_with_at_most_one_other(
    scores: tuple[int, ...], prescribed: list[int], low_signal: bool,
) -> None:
    attention = _rows(*scores)
    actions = ks.build_prescribed_actions(attention, ks.assemble_findings({}))
    assert [a["path"] for a in actions] == [f"u{i}.py" for i in prescribed]
    assert [a["rank"] for a in actions] == [i + 1 for i in prescribed]
    assert ks.is_attention_low_signal(attention) is low_signal


def test_integrate_holds_back_a_tie_and_keeps_every_attention_row(tmp_path: Path) -> None:
    """Five score-1 rows: nothing prescribed, all five still listed in attention."""
    pm = {
        "available": True, "aging_reliable": True,
        "stale_by_file": {f"u{i}.py": {} for i in range(5)},
        "top_offenders": [],
    }
    out = ks.integrate(
        repo_root=tmp_path, complexity_stats={"top_hotspots": [{"path": "u3.py"}]},
        doc_staleness={}, dead_code={}, observability={}, structure={},
        promissory_markers=pm,
    )
    assert out["attention_low_signal"] is True
    assert len(out["attention"]) == 5
    assert out["prescribed_actions"] == []


def test_two_runs_on_identical_input_give_the_same_top_three(git_repo, monkeypatch) -> None:
    """#1647: tied attention rows order by data, never by run, so the Top 3 cannot move."""
    repo, commit = git_repo
    _seed_assess(repo)
    src = repo / "src"
    src.mkdir()
    for i in range(7):  # seven invented files, each in one finding: a seven-way tie
        (src / f"mod_{i}.py").write_text(f"# TODO: remove after migration\ndef f{i}():\n    return {i}\n",
                                         encoding="utf-8")
    start = int(time.time()) - 30 * 86400
    for n in range(8):  # later edits, a day apart, leave every file's marker stale
        for key in ("GIT_AUTHOR_DATE", "GIT_COMMITTER_DATE"):
            monkeypatch.setenv(key, f"{start + n * 86400} +0000")
        for i in range(7):
            path = src / f"mod_{i}.py"
            path.write_text(path.read_text(encoding="utf-8") + f"V{n} = {n}\n", encoding="utf-8")
        commit(f"edit {n}")

    top_three = []
    for _ in range(2):
        ctx = build_and_publish_run(repo_root=repo, run_date="2026-05-28")
        top_three.append({k: ctx[k] for k in ("attention", "prescribed_actions", "blocker_actions", "gap_actions")})
    assert top_three[0] == top_three[1]
    assert [a["score"] for a in top_three[0]["attention"]] == [1] * 7  # the input does hold a tie
    assert top_three[0]["prescribed_actions"] == []
