"""The card and the blocker action name each failing criterion of the instructions gate (#1746)."""
from __future__ import annotations

import copy
from typing import Any

import pytest

from lib.counts_only.content_free import counts_only
from lib.plain_english import critical_words, lint
from lib.profiles import run_level
from lib.report.blocker_actions import build_blocker_actions
from lib.scoring.level_tally import default_model, level_result
from lib.top_card import card_lines

MODEL = default_model()

ABSENT = "commit an instruction file"
NO_CHECK = "check command"
CLAIM = "claim"
BUDGET = "loaded at launch"


def _ctx(*, present: bool = True, named: int = 1, claims: tuple[tuple[str, int], ...] = (),
         lines: int = 100, files: tuple[str, ...] = ("AGENTS.md",)) -> dict[str, Any]:
    return {
        "layer_grades": {"instruction_file_present": present, "instructions_grade": "A" if present else None},
        "agent_environment": {"available": True, "check": {"named_total": named}},
        "instruction_claims": {"total": max(len(claims), 1), "verified": 0 if claims else 1, "failed": len(claims),
                               "unchecked": 0,
                               "failures": [{"file": f, "line": n, "kind": "pin"} for f, n in claims]},
        "nested_instructions": {"available": True, "budget": {"claude_code": {"lines": lines, "files": list(files)}}},
    }


def _card(ctx: dict[str, Any]) -> tuple[str, str, str]:
    """The Blocks line, the Start here line and the blocker action."""
    level = run_level(ctx, None)
    lines = card_lines(level, MODEL, None)
    blocks = next(x for x in lines if x.startswith("Blocks Step 2:"))
    start = next(x for x in lines if x.startswith("Start here:"))
    [action] = build_blocker_actions(level)[:1]
    return blocks, start, action["action"]


def test_over_budget_only_says_how_many_lines_to_remove() -> None:
    blocks, start, action = _card(_ctx(lines=230, files=("AGENTS.md", "docs/rules.md")))
    assert blocks == "Blocks Step 2: the instructions loaded at launch are 230 lines, 30 over the 200 limit."
    task = "Shorten the instructions loaded at launch by 30 lines (230 of 200)"
    assert start.startswith(f"Start here: [{task}](")
    assert action == f"{task}."
    for text in (blocks, start, action):
        assert NO_CHECK not in text and "commit" not in text.lower() and CLAIM not in text
        assert "AGENTS.md" not in text  # two files make up the total: neither is named alone


def test_a_single_loaded_file_over_budget_is_named() -> None:
    blocks, start, action = _card(_ctx(lines=201))
    assert blocks == "Blocks Step 2: `AGENTS.md`, loaded at launch, is 201 lines, 1 over the 200 limit."
    assert action == "Shorten `AGENTS.md`, loaded at launch, by 1 line (201 of 200)."
    assert "Shorten `AGENTS.md`" in start


def test_no_named_check_only() -> None:
    blocks, start, action = _card(_ctx(named=0))
    assert blocks == "Blocks Step 2: the instruction files name 0 check commands."
    assert action == "Name the command that checks a change, such as `make check`, in an instruction file (0 named)."
    assert action.rstrip(".") in start
    for text in (blocks, start, action):
        assert BUDGET not in text and CLAIM not in text and "commit" not in text.lower()


def test_a_failed_claim_names_its_file_and_line() -> None:
    blocks, start, action = _card(_ctx(claims=(("AGENTS.md", 12),)))
    assert blocks == "Blocks Step 2: 1 instruction claim does not hold, at `AGENTS.md:12`."
    assert action == "Correct 1 instruction claim that does not hold, at `AGENTS.md:12`."
    assert action.rstrip(".") in start
    for text in (blocks, start, action):
        assert NO_CHECK not in text and BUDGET not in text and "commit" not in text.lower()


def test_many_failed_claims_name_the_first_five_and_count_the_rest() -> None:
    blocks, _, _ = _card(_ctx(claims=tuple(("CLAUDE.md", n) for n in range(1, 8))))
    assert blocks.startswith("Blocks Step 2: 7 instruction claims do not hold, at `CLAUDE.md:1`, ")
    assert "`CLAUDE.md:5` and 2 more." in blocks and "`CLAUDE.md:6`" not in blocks


def test_all_three_failing_are_each_named() -> None:
    blocks, start, action = _card(_ctx(named=0, claims=(("AGENTS.md", 3), ("AGENTS.md", 9)), lines=230))
    for text in (blocks, start, action):
        assert "check" in text and "`AGENTS.md:3` and `AGENTS.md:9`" in text and "230" in text
        assert "commit an instruction file" not in text.lower()


def test_no_instruction_file_asks_only_for_one() -> None:
    ctx = _ctx(present=False, named=0, lines=0, files=())
    blocks, start, action = _card(ctx)
    assert blocks == "Blocks Step 2: no instruction file is committed."
    assert action == "Commit an instruction file, such as AGENTS.md, that names the agent's check."
    assert ABSENT in start.lower() and BUDGET not in start


@pytest.mark.parametrize("ctx", [
    _ctx(lines=230), _ctx(named=0), _ctx(claims=(("AGENTS.md", 12),)), _ctx(present=False, named=0),
    _ctx(named=0, claims=(("AGENTS.md", 3),), lines=230),
])
def test_the_words_are_plain(ctx: dict[str, Any]) -> None:
    blocks, _, action = _card(ctx)
    for text in (blocks, action):
        assert lint(text) == []
        assert critical_words(text.replace("`", "")) == []


def test_a_held_gate_records_no_gaps() -> None:
    assert "instruction_gaps" not in run_level(_ctx(), None)


def test_counts_only_keeps_the_signal_and_the_numbers() -> None:
    level = run_level(_ctx(lines=230), None)
    assert level["instruction_gaps"] == [{"criterion": "budget", "actual": 230, "limit": 200, "file": "AGENTS.md"}]
    [kept] = counts_only({"level": level})["level"]["instruction_gaps"]
    assert {k: kept[k] for k in ("criterion", "actual", "limit")} == {"criterion": "budget", "actual": 230, "limit": 200}


def test_a_criterion_not_measured_is_said_on_the_blocks_line_and_gives_no_task() -> None:
    ctx = _ctx(named=0)
    ctx["nested_instructions"] = {"available": False, "reason": "not_registered"}
    blocks, start, action = _card(ctx)
    assert blocks == ("Blocks Step 2: the instruction files name 0 check commands; "
                      "the launch budget was not measured.")
    assert "budget" not in start + action and "200" not in start + action
    assert lint(blocks) == []


def test_a_path_that_would_close_its_code_span_is_left_out() -> None:
    blocks, start, _ = _card(_ctx(claims=(("a`](x)/AGENTS.md", 3),), lines=230, files=("b`](y).md",)))
    assert "](x)" not in blocks + start and "](y)" not in blocks + start
    assert "1 instruction claim does not hold;" in blocks and "the instructions loaded at launch are" in blocks


def test_a_caller_model_that_wants_exactly_one_failed_claim_reads_the_fixed_words() -> None:
    model = copy.deepcopy(MODEL)
    for row in model["rows"]:
        for level in row["levels"]:
            for c in level["criteria"]:
                if c["signal"] == "instruction_claims.failed":
                    c["value"] = 1
    assert "instruction_gaps" not in level_result(model, _ctx())


def test_the_claims_not_named_are_counted_from_the_measured_number() -> None:
    claims = (("a`.md", 1), ("a`.md", 2), ("AGENTS.md", 3), ("AGENTS.md", 4))
    blocks, _, _ = _card(_ctx(claims=claims))
    assert blocks == "Blocks Step 2: 4 instruction claims do not hold, at `AGENTS.md:3`, `AGENTS.md:4` and 2 more."
    many = run_level(_ctx(claims=tuple(("CLAUDE.md", n) for n in range(1, 41))), None)
    assert len(many["instruction_gaps"]) == 5
    assert {g["actual"] for g in many["instruction_gaps"]} == {40}
