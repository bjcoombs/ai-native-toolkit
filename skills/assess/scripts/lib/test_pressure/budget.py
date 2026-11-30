"""The mutation pass's time budget and the stage a run was in when it ran out.

``[mutation] budget_seconds`` in ``.assess/config.toml`` sets the budget the
opt-in pass (``assess_core.py --opt-in-mutation``) spends across every copy,
snapshot, environment build and run; ``load_mutation_budget`` returns it, and
``MUTATION_TIMEOUT`` (300) when it is absent or not a positive finite number
(``true``, a string, zero, ``inf`` and ``nan`` keep the default); a value
above ``MAX_BUDGET`` (one day) is held to it, since ``subprocess.run`` refuses
a timeout near ``1e10`` with an ``OverflowError``. A run that
spends the budget names the stage it was in (``budget_reason``): ``repository
copy``, ``git snapshot``, ``environment build`` (a uv runner silent so far,
no time left once it was chosen, or spent looking for an installed
interpreter after uv lacked the pinned one), or the last phase mutmut 3 announced
on stdout before it was stopped (``run_stage``): ``mutant generation``,
``type-check filter``, ``baseline stats`` (``Running stats`` / ``Listing all
tests``), ``baseline test run`` (``Running clean tests`` / ``Running forced
fail test``) and ``mutant runs``. The phase titles are those mutmut 3.8.0
prints in ``mutmut/__main__.py``; a non-uv runner with none yet, or with no
time left once it was chosen, reads ``mutmut start-up``. The legacy mutmut 2 and stryker path reads ``mutation
run``. Each reason ends with the setting that extends the budget (issue #1762).
"""
from __future__ import annotations

import math
from pathlib import Path

from lib.assess_config import load_config

from .common import MUTATION_TIMEOUT

# One day: far past any suite, and well inside what ``subprocess.run`` accepts.
MAX_BUDGET = 86400.0

SETTING_HINT = "set [mutation] budget_seconds in .assess/config.toml to give it longer"

# mutmut 3's phase titles, in the order a run announces them; the last one
# found in the partial stdout is the stage the run was in.
_PHASES = (
    ("Generating mutants", "mutant generation"),
    ("Filtering mutations with type checker", "type-check filter"),
    ("Listing all tests", "baseline stats"),
    ("Running stats", "baseline stats"),
    ("Running clean tests", "baseline test run"),
    ("Running forced fail test", "baseline test run"),
    ("Running mutation testing", "mutant runs"),
)


def load_mutation_budget(repo_root: Path) -> float:
    """``[mutation] budget_seconds``, else ``MUTATION_TIMEOUT``."""
    section = load_config(repo_root).get("mutation")
    value = section.get("budget_seconds") if isinstance(section, dict) else None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return MUTATION_TIMEOUT
    if not math.isfinite(value) or value <= 0:
        return MUTATION_TIMEOUT
    return min(float(value), MAX_BUDGET)


def start_stage(runner: str | None) -> str:
    """The stage of a run stopped before mutmut printed anything."""
    return "environment build" if runner == "uv" else "mutmut start-up"


def run_stage(output: str | bytes | None, runner: str | None) -> str:
    """The stage a stopped mutmut run was in, from the stdout it printed
    before the stop (``TimeoutExpired.output``: bytes on POSIX, text on
    Windows) and the runner that launched it."""
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else (output or "")
    best, stage = -1, ""
    for title, name in _PHASES:
        at = text.rfind(title)
        if at > best:
            best, stage = at, name
    return stage or start_stage(runner)


def _seconds(budget: float) -> str:
    return f"{budget:g}s"


def budget_reason(budget: float, stage: str) -> str:
    """A run that spent the budget during ``stage``."""
    return (f"ran out of the {_seconds(budget)} mutation budget during the {stage}; "
            f"{SETTING_HINT}")


def spent_before_reason(budget: float) -> str:
    """A package whose turn came after earlier packages spent the budget."""
    return (f"ran out of the {_seconds(budget)} mutation budget before this package "
            f"started: an earlier package used it; {SETTING_HINT}")


def stopped_reason(budget: float, stage: str) -> str:
    """A run stopped at the budget that kept the verdicts it had saved."""
    return (f"stopped at the {_seconds(budget)} mutation budget during the {stage}; "
            f"the figures cover only the mutants tested before it; {SETTING_HINT}")
