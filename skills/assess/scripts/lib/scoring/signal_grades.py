"""The producer input class and grade of every default maturity-model signal (#783).

Data whose one ``lib`` import is the check-manifest loader, so the tally engine
(``lib/scoring/level_tally.py``) and the run context's ``level`` entry can read it without
reaching the scanners. ``SIGNAL_INPUTS`` is generated at import from each signal entry's
``evidence`` in ``checks/core/`` (#953).
``lib.scoring.level_signals`` re-exports every name and documents the classes and rulings.

The classification data `level_signals.py` documents and re-exports: `InputClass`, `Grade`,
`INPUT_GRADES`, `LISTED_GRADES`, `STAGED_BLOCKS` (blocks whose signals a test model reads before
their row enters a shipped model, #1322), `SIGNAL_INPUTS`, `UNMEASURED_VALUES`, `EMPTY_DENOMINATORS` (signal
to its set's count and the code when that count is 0, read by `levels.py`: `no_source_files`,
`no_manifests`, `unchecked_instruction_claims`, `no_loaded_instructions`), `UNCHECKED_SETS` (a signal
whose empty set is a measurement when nothing in it went unchecked, #1695) and `empty_set_code`, the
rule `levels.py` applies with both, and the `DEFAULT_LEVELS` path, importing only `lib.manifest.check_manifest` (which imports only
`lib.manifest.check_validation` and `lib.manifest.manifest_whys`, neither a scanner), so `level_tally.py` and the run context's `level` entry read them
without importing the scanners (#744). Tests: `tests/test_signal_inputs.py`,
`tests/test_level_tally.py`, `tests/test_manifest_tables.py`.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable, Literal, cast

from lib.manifest.check_manifest import core_manifest, signal_inputs

DEFAULT_LEVELS = Path(__file__).resolve().parents[3] / "levels" / "default.toml"

InputClass = Literal["config_text", "head_text", "head_structure", "ci_executed",
                     "git_history", "execution_artifact", "platform"]
Grade = Literal["config_only", "declared", "measured", "verified"]

INPUT_GRADES: dict[InputClass, Grade] = {
    "config_text": "config_only",
    "head_text": "declared",
    "head_structure": "measured",
    "git_history": "measured",
    "execution_artifact": "measured",
    "ci_executed": "verified",
    "platform": "verified",
}
LISTED_GRADES: frozenset[str] = frozenset({"config_only", "declared"})

# Block -> the issue that places its row in a shipped model. A staged block's signals carry their
# evidence class so a test model grades them, while no default criterion reads them yet; the
# check-manifest and signal-input tests allow them only while the default model leaves the block
# unread, so the entry goes when the row lands. Empty: backlog_ready (#1322) was placed by #1324.
STAGED_BLOCKS: dict[str, int] = {}

# Signal path -> its producer input class: each signal entry's `evidence` in
# checks/core/ (#953), validated against `InputClass` by the loader.
SIGNAL_INPUTS: dict[str, InputClass] = cast(
    "dict[str, InputClass]", signal_inputs(core_manifest()))


# Signal -> (the value meaning "could not be measured", the tally's reason code).
UNMEASURED_VALUES: dict[str, tuple[bool, str]] = {
    "test_pressure.mutation_run": (False, "needs_full_run"),
    "promissory_markers.aging_reliable": (False, "degenerate_history"),
}

# Signal -> (its denominator's path, the tally's reason code when that count is 0). The
# denominator is a count, or a list whose length is the count.
# A statistic over an empty set is not a measurement: a p95 of no files is 0 and
# would pass any "at most" test (#906).
EMPTY_DENOMINATORS: dict[str, tuple[str, str]] = {
    # No production source file is not a small one (#820).
    "stats_summary.loc_by_class.source.p95": (
        "stats_summary.loc_by_class.source.files_scored", "no_source_files"),
    # No manifest to lock is not a lockfile check passed (#927).
    "agent_environment.pinning.unlocked_total": ("agent_environment.pinning.manifests_total", "no_manifests"),
    # No skill or agent file is not a skill that follows the guidance (#1045).
    "skill_disclosure.files_breaking": ("skill_disclosure.files_considered", "no_skill_files"),
    # No skill holding a script is not a tested skill (#1045).
    "skill_script_tests.skills_untested": ("skill_script_tests.skills_with_scripts", "no_skill_scripts"),
    # No skill file scanned is not a skill free of personal data (#1045).
    "skill_personal_data.files_with_personal_data": ("skill_personal_data.files_considered", "no_skill_files"),
    # No model-backed CI job is not a gated one (#1242).
    "ci_model_jobs.ungated": ("ci_model_jobs.model_jobs", "no_model_jobs"),
    # No instruction claim checked, beside a claim that could not be, is not an instruction set
    # with no false claim (#827); with nothing unchecked, see UNCHECKED_SETS (#1695).
    "instruction_claims.failed": ("instruction_claims.total", "unchecked_instruction_claims"),
    # No file loaded at launch is not an instruction set within its budget (#827). The set is
    # the loaded file list, counted by its length (lib/scoring/levels.py `_empty_set`).
    "nested_instructions.budget.claude_code.lines": (
        "nested_instructions.budget.claude_code.files", "no_loaded_instructions"),
}

# Signal -> the path of its set's unchecked count (#1695). With the set's count 0, an unchecked
# count of exactly 0 means there was nothing to check, so the statistic is a measurement: an
# instruction file that makes no checkable claim has no failed claim. Any other value (a claim
# found that the repository could not settle, or a block from before the count) keeps the code.
UNCHECKED_SETS: dict[str, str] = {"instruction_claims.failed": "instruction_claims.unchecked"}


def _zero(count: object) -> bool:
    count = len(count) if isinstance(count, list) else count  # a set given as its members (#827)
    return isinstance(count, (int, float)) and not isinstance(count, bool) and count == 0


def empty_set_code(signal: str, resolve: Callable[[str], object]) -> str | None:
    """The ``EMPTY_DENOMINATORS`` code when ``signal``'s set has a count of exactly 0 and, for an
    ``UNCHECKED_SETS`` signal, its unchecked count is not exactly 0. ``resolve`` reads a path."""
    rule = EMPTY_DENOMINATORS.get(signal)
    if rule is None or not _zero(resolve(rule[0])):
        return None
    unchecked = UNCHECKED_SETS.get(signal)
    return None if unchecked is not None and _zero(resolve(unchecked)) else rule[1]
