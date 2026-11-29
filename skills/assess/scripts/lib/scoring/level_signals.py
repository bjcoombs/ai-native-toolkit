"""The signal namespace maturity model paths are checked against, and the default maturity model.

``lib.scoring.levels`` takes a pluggable ``PathValidator``; this module is the real
one. A maturity model row's ``scope`` picks the namespace:

- ``team`` paths read one repository's signals. The first segment is a block
  name from the published headless schema (``references/signals.schema.json``,
  ``scans.propertyNames``): the same name keys the block in a headless
  document's ``scans`` and in a full ``run-context.json``, so one maturity model reads
  either. Pass ``document["scans"]`` (or the run-context) as the repository's
  data. Where a block has a typed shape (``counts_only_schema.ROOTS``, the
  TypedDicts the counts-only allow-list is checked against) every further
  segment must name a field, may not step into a list, and must end on a
  scalar. Every block a default criterion reads is typed (#793,
  ``lib.counts_only.block_shapes``), so a misspelt sub-path under ``coverage_gate`` or
  ``agent_ops`` fails at load. A block without a typed shape is still open: any
  sub-path is accepted, so a typo there loads and evaluates ``unknown`` with the
  path named. Run-context
  keys outside the schema (``instructions_grade``, ``skills_count``) are
  rejected: a fleet run never has them. The deterministic layer grades are
  published as the ``layer_grades`` block (``lib.scoring.layer_grades``), so a maturity model
  names ``layer_grades.instructions_grade`` instead; a typed block, so an
  unknown field under it fails at load.
- ``org`` paths read one group's settings fragment from ``repostate``
  (``skills/repostate/scripts/repostate_settings.sh``, "org / group settings"):
  ``scope``, ``provider``, and ``value`` / ``reason`` under each setting.

``DEFAULT_LEVELS`` (``skills/assess/levels/default.toml``) is a deterministic
approximation of the 0-8 layers; its header says where and why it can disagree
with the ``/assess`` layer verdicts.

Signal classification (#783). ``SIGNAL_INPUTS`` records the producer input of
every signal a maturity-model criterion reads, keyed by exact signal path so a
new signal has to be classified on purpose; ``input_class`` raises
``UnclassifiedSignal`` naming the path for one that is not. The class set
(``InputClass``) uses the #789 check-manifest evidence names plus the #783
``ci_executed`` class, and each class maps to one confidence grade
(``INPUT_GRADES``, ``config_only < declared < measured < verified``):

- ``config_text``: a value from a config file at HEAD (a threshold, a
  CODEOWNERS pattern, a settings key). Grade ``config_only``.
- ``head_text``: text at HEAD that states a practice (an instruction file, a CI
  line naming a check). Grade ``declared``.
- ``head_structure``: a measurement of the code at HEAD (import graph, LOC,
  claims checked against the tree). Grade ``measured``.
- ``git_history`` and ``execution_artifact``: commit history, and the output of
  running something at the commit. Grade ``measured``.
- ``ci_executed``: a CI line that CI runs on every change; the pipeline
  enforces its result. Grade ``verified``. ``ci_checks.enforced_test_runs``
  (#775, #1775) has it: a test line counts only when its exit code can fail the job
  (``lib/ci/ci_masking.py``) and its workflow or job runs on ordinary changes
  (``lib/ci/ci_triggers.py``: a GitHub ``push`` / ``pull_request`` /
  ``merge_group`` event, a GitLab job no ``when: manual``, ``only:`` or
  ``rules:`` keeps off ordinary pipelines); triggers it cannot settle read
  null. ``ci_checks.lint_runs`` (#782) reads lint lines under the same
  rules, so it has the class too. ``ci_checks.test_or_lint_configured`` reads
  neither and would be ``head_text``.
- ``platform``: read from the GitHub or GitLab API (``review_reality``,
  ``agent_environment.ci_duration``). Grade ``verified``.

Config-only names (#783). A signal read from configuration text says so in its name,
never that something ran or was enforced: ``ci_checks.test_or_lint_configured`` (was
``test_or_lint_runs``) and ``coverage_gate.configured`` (was ``enforced``). Both are pure
renames, so ``lib.signal_aliases.SIGNAL_ALIASES`` reads a stored scan's old path under the
new name, and a maturity model naming an old path loads under the new one with a deprecation
line (``lib.signal_aliases``, #970).

``criterion_grade`` grades one criterion: the grade of its signal's input
class, whatever the operator. Per the #789 grades design, the grade comes from
the evidence and is never derived per criterion, so no operator raises it: a
threshold or an absence test on a text count (``observability.rung gte 3``,
``agent_environment.check.named_total gte 2``, ``... lte 0``) is still text, and
stays ``declared`` (or ``config_only``). This supersedes the presence-test rule
in #783 requirement 2, under which text alone could reach a counted grade.
``is_declared`` is true when the grade is ``config_only`` or ``declared``: under
#744 those conditions are listed, not counted. A signal one collector sets from two inputs takes the
weaker (``review_evidence.present`` is ``head_text``; #789 3.4 splits it).
``lib.scoring.level_tally`` (#744) reads it to count conditions; ``lib.scoring.levels`` does not.

``UNMEASURED_VALUES`` names the signals whose value says the practice could not
be measured, rather than that it is absent, with the reason code the tally
gives: ``test_pressure.mutation_run`` is false until the opt-in mutation pass
runs (``needs_full_run``, never unmet: #740 decision), and
``promissory_markers.aging_reliable`` is false on a history too thin to age a
suppression (``degenerate_history``; the huddle's "stale-suppression aging
requires reliable history").

``EMPTY_DENOMINATORS`` names the signals that are a statistic over a set, with
the count of that set and the reason code the tally gives when the count is 0:
``stats_summary.loc_by_class.source.p95`` over that class's ``files_scored``
(``no_source_files``, #906, #820). A p95 of no files would pass an "at most
500 lines" test, so the condition reads not measured instead. A count over a set
is the same: ``nested_instructions.budget.claude_code.lines`` over its loaded
``files`` list (``no_loaded_instructions``, #827), since no file loaded is not an
instruction set that fits. ``instruction_claims.failed`` over its ``total``
(``unchecked_instruction_claims``) is also in ``UNCHECKED_SETS`` (#1695): with
``instruction_claims.unchecked`` 0 the files make no checkable claim, so none failed
and the criterion is measured; a claim found but not settled keeps it not measured.

Maintainer rulings (#783 and #789 triage decisions, 2026-11-21):

- Platform-read signals are their own class, ``platform``, not an execution
  artifact: verified when measured, ``not_measured`` otherwise (the block
  reports itself unavailable, and an unknown never counts).
- Instruction files stay declared (``layer_grades.instruction_file_present`` is
  ``head_text``) but still satisfy a Step gate. Only ``measured`` and
  ``verified`` conditions count toward a level.

Tests: ``tests/test_signal_inputs.py`` (one case per default criterion signal,
so an unclassified one names itself).

Pack paths (#1273). ``signal_path_validator(packs)`` accepts a team path
``pack.<pack>.<check>`` only for a check of one of ``packs``, the run's ``--pack`` files
(``lib/packs.py``), and refuses every other ``pack.`` path, so the load error names
``--pack``. A pack signal has no entry in ``SIGNAL_INPUTS``, so its condition carries no grade
and is listed, never counted.

The real `PathValidator` for `levels.py`, and the default maturity model. A `team` path's first
segment must be a block name the published headless schema lists
(`references/signals.schema.json`, `scans.propertyNames`, generated from
`signals.known_scans`), so one maturity model reads a headless document's `scans` or a full
`run-context.json`; run-context keys outside the schema (`instructions_grade`) are
rejected, and the deterministic layer grades are read through the `layer_grades` block
instead (`layer_grades.instructions_grade`). Where `counts_only_schema.ROOTS` types the block, every further segment must
name a field and end on a scalar (no list, no object); an untyped block is open.
Every block a default criterion reads is typed (#793), so **a misspelt sub-path under
`agent_ops`, `coverage_gate`, `instruction_claims`, `promissory_markers`,
`review_reality` or `structure_drift` in a `--levels` file now fails at load**
(`agent_ops.summary.permissions_encodd`, `coverage_gate.enforcd`) where it used to load
and evaluate `unknown`; the default model loads unchanged and its results do not move. An
`org` path must be a field of `repostate`'s settings fragment (`scope`, `provider`,
`<setting>.value` / `.reason`). `load_default_levels` loads
`skills/assess/levels/default.toml`: one team row per layer 0-8, level 1 for
Partial and 2 for Present. Layers 2-4 have no deterministic grade, so their rows read
proxies from the `structure`, `promissory_markers`, `structure_drift` and `stats_summary`
blocks, which full and headless runs both produce (import-graph modularity and front doors; lint
suppressions; an ownership map and file size), each starting from positive evidence
so an absent signal is never credited (the practice /assess looks for can still be
absent: the header says where). It can disagree with the `/assess` layer verdicts (the file header lists
where); no instruction file reads level 0 through the never-null
`layer_grades.instruction_file_present`, not `unknown`. Tests:
`tests/test_level_signals.py`, on headless runs of the golden fixture repositories
and the golden `run-context.json`.

Signal classification (#783): `SIGNAL_INPUTS` gives every signal a default criterion reads
its producer input class (`InputClass`: `config_text`, `head_text`, `head_structure`,
`ci_executed`, `git_history`, `execution_artifact`, `platform`), keyed by exact path;
`input_class` raises `UnclassifiedSignal` naming an unclassified one. `INPUT_GRADES` maps
each class to a grade (`config_only < declared < measured < verified`); `criterion_grade`
returns the signal's class grade whatever the operator (the #789 grades design: no
threshold or absence test lifts text to a counted grade). `is_declared(criterion)` is true for `config_only` and `declared`, the
conditions #744 lists without counting. The module doc records the rulings (platform
reads are their own class; instruction files stay declared but still gate Steps).
`level_tally.py` reads it to count conditions; `levels.py` does not.
`counts_toward_level(grade)` is that rule for a grade (`measured` and `verified` count;
`lib/report/catalog.py` reads it). `UNMEASURED_VALUES`
names the values that mean "could not be measured" with the tally's reason code
(`test_pressure.mutation_run` false: `needs_full_run`; `promissory_markers.aging_reliable`
false: `degenerate_history`). A new criterion signal needs its own signal entry with an `evidence` class in `checks/core/`, which generates `SIGNAL_INPUTS` (#953), and a removed one loses it (the table holds exactly the default signals, plus those of a `STAGED_BLOCKS` block, #1322).
Tests: `tests/test_signal_inputs.py`, one case per default criterion signal.

`published_paths(scope)` (#1151) lists the paths a criterion can name: `ORG_PATHS` for `org`; for `team`,
every scalar field of a typed block plus each block's `available`. A load error's "did you mean"
hint reads it: this module registers it with `lib/scoring/levels_hints.py` on import. Tests: `tests/test_levels_hints.py`.
"""
from __future__ import annotations

import json
import types
import typing
from collections.abc import Sequence
from functools import lru_cache
from typing import Any, Literal, Union, get_args, get_origin, get_type_hints

from lib.counts_only.counts_only_schema import ROOTS
from lib.scoring.levels import Criterion, PathValidator, MaturityModel, Scope, load_levels
from lib.scoring.levels_hints import register_names
from lib.packs import SIGNAL_PREFIX, Pack
from lib.run.signals_schema import SCHEMA_PATH
from lib.scoring.signal_grades import DEFAULT_LEVELS as DEFAULT_LEVELS
from lib.scoring.signal_grades import EMPTY_DENOMINATORS as EMPTY_DENOMINATORS
from lib.scoring.signal_grades import INPUT_GRADES as INPUT_GRADES
from lib.scoring.signal_grades import LISTED_GRADES as LISTED_GRADES
from lib.scoring.signal_grades import SIGNAL_INPUTS as SIGNAL_INPUTS
from lib.scoring.signal_grades import UNCHECKED_SETS as UNCHECKED_SETS
from lib.scoring.signal_grades import STAGED_BLOCKS as STAGED_BLOCKS
from lib.scoring.signal_grades import UNMEASURED_VALUES as UNMEASURED_VALUES
from lib.scoring.signal_grades import Grade as Grade
from lib.scoring.signal_grades import InputClass as InputClass


# repostate's settings fragment: {scope, provider, <setting>: {value, reason}}.
ORG_SETTINGS = ("two_factor", "push_rules", "default_branch_protection", "rulesets")
ORG_PATHS = frozenset(
    {"scope", "provider"}
    | {f"{name}.{leaf}" for name in ORG_SETTINGS for leaf in ("value", "reason")}
)

# Every block may report itself unavailable, typed or not.
_BLOCK_STATUS = frozenset({"available", "reason"})
_UNIONS = (Union, types.UnionType)
_SCALARS = (str, int, float, bool, type(None))


@lru_cache(maxsize=1)
def scan_names() -> frozenset[str]:
    """The block names the published headless schema allows under ``scans``, less the ``--pack``
    block (#1276): a ``pack.<pack>.<check>`` path is valid only for a run's own packs, which
    ``signal_path_validator`` checks, so the bare block is never a scan a criterion can name."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return frozenset(schema["properties"]["scans"]["propertyNames"]["enum"]) - {SIGNAL_PREFIX}


def _typed_roots() -> dict[str, list[Any]]:
    roots: dict[str, list[Any]] = {}
    for pattern, shape in ROOTS:
        if "{}" not in pattern:
            roots.setdefault(pattern, []).append(shape)
    return roots


_ROOTS = _typed_roots()


def _fits(tp: Any, rest: list[str]) -> bool:
    """True when ``rest`` walks ``tp`` down to a scalar (or into an open value)."""
    if tp is Any or tp is object:
        return True
    origin = get_origin(tp)
    if origin in _UNIONS:
        return any(_fits(arm, rest) for arm in get_args(tp))
    if origin is typing.NotRequired or origin is typing.Required:
        return _fits(get_args(tp)[0], rest)
    if tp in _SCALARS or origin is Literal:
        return not rest
    if origin is list or tp is list:
        return False  # a criterion cannot index a list, nor compare one
    if origin is dict:
        return bool(rest) and _fits(get_args(tp)[1], rest[1:])
    if typing.is_typeddict(tp):
        if not rest:
            return False  # an object never compares to a scalar
        hints = get_type_hints(tp)
        return rest[0] in hints and _fits(hints[rest[0]], rest[1:])
    return False


def team_path_ok(path: str) -> bool:
    """A dotted path into one repository's signals (see the module doc)."""
    parts = path.split(".")
    if parts[0] not in scan_names():
        return False
    if len(parts) == 2 and parts[1] in _BLOCK_STATUS:
        return True
    # The shortest typed prefix decides: a typed block is walked from its top,
    # an untyped block from the deepest typed field it declares (if any).
    for cut in range(1, len(parts) + 1):
        shapes = _ROOTS.get(".".join(parts[:cut]))
        if shapes:
            return any(_fits(shape, parts[cut:]) for shape in shapes)
    return True


def _leaves(tp: Any, prefix: str, depth: int = 0) -> set[str]:
    """Every path below ``prefix`` that ``_fits`` accepts and that ends on a scalar or an open value."""
    origin = get_origin(tp)
    if origin in _UNIONS or origin is typing.NotRequired or origin is typing.Required:
        return set().union(*(_leaves(arm, prefix, depth) for arm in get_args(tp)))
    if tp is Any or tp is object or tp in _SCALARS or origin is Literal:
        return {prefix}
    if typing.is_typeddict(tp) and depth < 8:  # the bound stops a self-referencing shape
        hints = get_type_hints(tp)
        return set().union(*(_leaves(hints[key], f"{prefix}.{key}", depth + 1) for key in hints))
    return set()  # a list or an open mapping: no path a criterion can name ends here


@lru_cache(maxsize=2)
def published_paths(scope: str) -> tuple[str, ...]:
    """The signal paths a criterion can name in ``scope``, sorted: the ``ORG_PATHS`` for ``org``;
    for ``team``, every scalar field of a typed block plus each block's ``available``.

    An untyped block accepts any sub-path, so it adds only its ``available`` flag here. The
    list feeds the "did you mean" hint of a load error (``lib.scoring.levels_hints``, #1151)."""
    if scope == "org":
        return tuple(sorted(ORG_PATHS))
    names = scan_names()
    paths = {f"{name}.available" for name in names}
    for root, shapes in _ROOTS.items():
        if root.split(".")[0] in names:
            for shape in shapes:
                paths |= _leaves(shape, root)
    return tuple(sorted(p for p in paths if team_path_ok(p)))


register_names(published_paths)  # the "did you mean" names of a load error


PACK_PREFIX = f"{SIGNAL_PREFIX}."


def signal_path_validator(packs: Sequence[Pack] = ()) -> PathValidator:
    """The ``PathValidator`` for ``lib.scoring.levels.load_levels``. A team path
    ``pack.<pack>.<check>`` is accepted only for a check of one of ``packs`` (the run's
    ``--pack`` files, #1273); any other ``pack.`` path is refused, and the load error names
    ``--pack`` (``lib.scoring.levels_hints``)."""
    pack_paths = frozenset(check["signal"] for pack in packs for check in pack["checks"])

    def validate(scope: Scope, path: str) -> bool:
        if scope == "team" and path.startswith(PACK_PREFIX):
            return path in pack_paths
        return path in ORG_PATHS if scope == "org" else team_path_ok(path)

    return validate


def load_default_levels() -> MaturityModel:
    """The shipped default maturity model, paths checked against the schema."""
    return load_levels(DEFAULT_LEVELS, signal_path_validator())


# --- signal classification (#783; see the module doc) -------------------------

class UnclassifiedSignal(KeyError):
    """A criterion reads a signal ``SIGNAL_INPUTS`` has no producer input class for."""


def input_class(signal: str) -> InputClass:
    """The producer input class of ``signal``; raises ``UnclassifiedSignal`` naming it."""
    try:
        return SIGNAL_INPUTS[signal]
    except KeyError:
        raise UnclassifiedSignal(
            f"{signal}: no producer input class in level_signals.SIGNAL_INPUTS") from None


def criterion_grade(criterion: Criterion) -> Grade:
    """The confidence grade of one criterion: its signal's input-class grade, whatever the op."""
    return INPUT_GRADES[input_class(criterion["signal"])]


def counts_toward_level(grade: str) -> bool:
    """True when a condition at ``grade`` counts toward a level (``measured``, ``verified``);
    ``config_only`` and ``declared`` are listed, not counted, and any other value never counts."""
    return grade in INPUT_GRADES.values() and grade not in LISTED_GRADES


def is_declared(criterion: Criterion) -> bool:
    """True when the criterion grades ``config_only`` or ``declared``: listed, not counted."""
    return criterion_grade(criterion) in LISTED_GRADES
