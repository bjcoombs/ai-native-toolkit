"""Named maturity-model profiles and the model choice a single-repository run uses (#1150).

A profile is a shipped maturity model under ``levels/profiles/<name>.toml``, selected by
name with ``--profile <name>`` on ``assess_core.py`` and ``fleet.py``; ``--levels FILE``
selects a custom model instead, and neither flag keeps the default
(``levels/default.toml``). ``add_model_arguments`` adds both flags, mutually exclusive;
``resolve`` turns them into a ``ModelChoice`` (the loaded model, its ``kind`` -
``default``, ``profile`` or ``file`` - and its name), raising ``ProfileError`` on an unknown
profile, a malformed model, or a profile with no verdict words in ``READY_WORDS`` (#1696:
fail closed, so a new profile never reads as a generic pass). ``profile_path`` gives a profile's file, so ``/fleet``
turns ``--profile`` into its ``--levels`` and every later ``--levels`` check holds.

A profile may hold rows the default model lacks (#1667); ``resolve`` checks two rules on
every profile it loads (``check_profile``) and raises ``ProfileError`` naming what breaks
one: each of its Steps is the default model's Step of the same number, unchanged, so a Step
means the same under every profile; and each row reads only blocks some collector produces
(``collector_blocks``, the names ``level_signals.scan_names`` reads; an ``eq_signal``
criterion's second path too), so a row never reads a block that cannot exist. A row
sharing a default row's id keeps that row's title and criteria, cut to fewer levels, so a
profile never redefines a default practice (``tests/test_profiles.py``). The corpus rule
(``references/scoring-model.md``) governs entry to the default model only; profile rows are
exempt. ``handover`` is the bar a production team expects before it takes a repository
over; ``citizen`` is the lighter bar while a citizen developer builds. Each file justifies
every practice it holds in one line. A profile edit records a version note in
``skills/assess/changes/<issue>.profile_<name>.md`` (``changes/README.md``).

A single-repository run evaluates the chosen model over the run context's ``level``
reads (``level_tally.LEVEL_READS``: the blocks the default model reads, then those the
shipped profiles read beyond them, ``level_tally.PROFILE_BLOCKS``), so
``single_repo_choice`` refuses a model whose criteria read any other block, naming
it, rather than reporting its criteria as not measured (the ``pack`` block of the run's
``--pack`` checks is the one addition, #1273); over those blocks the run gives
the same Step as ``/fleet --levels`` for the same repository.

``model_lines(level, choice)`` are the lines the executive summary (``lib/exec_summary.py``)
adds for a model that is not the default, ``[]`` for the default; ``model_facts`` returns the
same lines as ``card_facts.CardFact`` entries with the fact ids ``model``, ``model_holds`` and
``model_extra`` (#1253); ``readiness_fact`` is line 2 alone, which a ``readiness`` headline over
the default model leads with (#1697):

1. ``Maturity model: profile handover, not the default.`` (``Maturity model: my.toml, a
   custom file, not the default.`` for ``--levels``). A custom file's ``version`` may not
   start ``default-`` or ``profile-`` (``RESERVED_PREFIXES``, refused by ``resolve``):
   those name the shipped models, and the report tells models apart by version;
2. the readiness line: ``Ready for handover (profile: handover).`` when every practice
   holds, else ``Not ready for handover (profile: handover). Missing: <practice> (<state>).
   Missing: ...``, one sentence per practice, (``READY_WORDS`` for a profile, which every
   profile must have: ``resolve`` refuses one it does not name, #1696; ``Every practice met``
   and ``Not every practice met``, ``GENERIC_READY_WORDS``, for the default model and a
   ``--levels`` file only), naming each condition that does not hold, in model order. A positive condition
   holds only when met, a hazard only when unmet; not measured, excluded by the owner and
   a ``requires`` not met are missing, each with its reason, so unknown never reads ready.
   A practice is its row's title, with ``, level N`` above level 1: like the rest of the
   summary, the lines name no condition id;
3. when the model holds practices the default model does not define the same way, ``Not
   in the default model: <practice>; ...``; a missing practice among them carries ``[not in
   the default model]`` on line 2 too.

Practice packs (#1274). ``single_repo_choice`` layers each ``--pack``'s rows onto the chosen
model (``lib.pack_layering.layer_packs``), so the choice keeps its kind and name and its model
holds the pack rows, each with its ``source``. A practice from a pack reads ``<title> [pack
<name>]`` on every line above, and one more fact, ``model_packs``, follows them, for the
default model too: ``Practice packs company, team: <practice> [pack company] (in place);
<practice> [pack team] (not met).``, every pack condition in model order with its state.
With no pack row the lines are as before.

``model_for_level(level)`` is the model a ``level`` block names, the default or a shipped profile
(None for a custom model); ``since_last_run``, the committed baseline and the gate read a run's
own Steps through it (#1184). ``model_rows(choice)`` is the run's own rows, pack rows layered in,
which the evidence waffle titles its rows from (#1315).

``run_level(ctx, choice)`` is the ``level`` block under the choice and ``chosen_model`` its
model; the ``level`` scan and the ``--opt-in-mutation`` recount both call them, as
``exec_summary.run_headline`` for the headline.

Tests: ``tests/test_profiles.py``.
"""
from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from lib.card_facts import CardFact, holds
from lib.scoring.headline import reason_word
from lib.scoring.level_result_types import ConditionResult, LevelResult
from lib.scoring.level_tally import DEFAULT_BLOCKS, PROFILE_BLOCKS, default_model, level_result, model_blocks, run_context_level
from lib.scoring.level_tally import row_blocks, run_exclusions
from lib.scoring.levels import LevelsError, MaturityModel, PathValidator, Row, load_levels
from lib.pack_layering import layer_packs, pack_sources, row_source
from lib.packs import SIGNAL_PREFIX as PACK_BLOCK
from lib.packs import Pack, PackError
from lib.prior_level import base_model_key
from lib.scoring.signal_grades import DEFAULT_LEVELS

__all__ = ["CUSTOM_MODEL_SUFFIX", "GENERIC_READY_WORDS", "check_profile", "collector_blocks", "PROFILES_DIR", "RESERVED_PREFIXES", "READY_WORDS", "ModelChoice", "ProfileError", "add_model_arguments",
           "chosen_model", "model_for_level", "model_rows", "model_facts", "model_lines", "non_default_ids", "profile_names", "profile_path", "readiness_fact", "resolve",
           "run_level", "single_repo_choice"]

PROFILES_DIR = DEFAULT_LEVELS.parent / "profiles"

# What a run reads, before "(profile: <name>)", when every practice of a profile holds and
# when one does not. Every profile needs an entry: one without fails at load (#1696).
READY_WORDS = {"handover": ("Ready for handover", "Not ready for handover"),
               "citizen": ("Meets the citizen bar", "Below the citizen bar")}
# The words for the default model and a --levels file; never a profile's fallback.
GENERIC_READY_WORDS = ("Every practice met", "Not every practice met")

ModelKind = Literal["default", "profile", "file"]

# How the summary's first line ends for a custom --levels model (lib/model_change.custom_run).
CUSTOM_MODEL_SUFFIX = ", a custom file, not the default."
# Version prefixes that name the shipped models (lib/model_change.model_name): a custom file
# may not use them, or the report would read it as the shipped model.
RESERVED_PREFIXES = ("default-", "profile-")


class ProfileError(ValueError):
    """An unknown profile, a malformed model, or a model a single-repository run cannot read."""


@dataclass(frozen=True)
class ModelChoice:
    """The maturity model a run evaluates, and how it was chosen."""

    model: MaturityModel
    kind: ModelKind
    name: str  # the profile name, the --levels file name, or "default"

    @property
    def label(self) -> str:
        """``profile: handover``, ``model: my.toml``, or ``model: default``."""
        return f"profile: {self.name}" if self.kind == "profile" else f"model: {self.name}"


def _ready_words(choice: ModelChoice) -> tuple[str, str]:
    """The verdict words of ``choice``: its ``READY_WORDS`` entry for a profile, ``ProfileError``
    when it has none (fail closed, #1696); the generic words for the default and a file."""
    if choice.kind != "profile":
        return GENERIC_READY_WORDS
    if choice.name not in READY_WORDS:
        raise ProfileError(
            f"profile {choice.name!r} has no verdict words: add its ready and not-ready words to "
            "READY_WORDS in skills/assess/scripts/lib/profiles.py, so the report never reads a "
            "generic pass for it")
    return READY_WORDS[choice.name]


def chosen_model(choice: ModelChoice | None) -> MaturityModel:
    """The model a run evaluates: ``choice``'s, or the default model when it is None."""
    return default_model() if choice is None else choice.model


def run_level(ctx: Mapping[str, Any], choice: ModelChoice | None) -> LevelResult:
    """The run context's ``level`` block under ``choice`` (the default model when None), with
    the owner's exclusions from its ``owner_exclusions`` block."""
    if choice is None:
        return run_context_level(ctx)
    return level_result(choice.model, ctx, run_exclusions(ctx))


def model_rows(choice: ModelChoice | None) -> list[Row] | None:
    """The rows of the run's model, any ``--pack`` rows layered in (#1315), for the evidence
    waffle's row titles; None for the default run (``choice`` None), whose diagrams read the
    model the ``level`` block names (``model_for_level``)."""
    return None if choice is None else list(choice.model["rows"])


def model_for_level(level: Any) -> MaturityModel | None:
    """The model a ``level`` block was computed with, when it is the default or a shipped profile
    (``prior_level.base_model_key``: any practice pack layered onto it aside); None for a custom ``--levels`` model or a profile not shipped."""
    version = level.get("levels_version") if isinstance(level, Mapping) else None
    key = base_model_key(level) if isinstance(version, str) else None
    if key == "default":
        return default_model()
    if key is None or key not in profile_names():
        return None
    try:
        return load_levels(profile_path(key))
    except LevelsError:
        return None


def profile_names() -> tuple[str, ...]:
    """The shipped profile names, sorted."""
    return tuple(sorted(p.stem for p in PROFILES_DIR.glob("*.toml")))


def profile_path(name: str) -> Path:
    """The file of profile ``name``; ``ProfileError`` naming the known profiles otherwise."""
    if name not in profile_names():
        raise ProfileError(f"unknown profile {name!r}; the profiles are: {', '.join(profile_names())}")
    return PROFILES_DIR / f"{name}.toml"


def add_model_arguments(parser: argparse.ArgumentParser, *, levels: bool = True) -> None:
    """``--profile NAME`` and (unless ``levels`` is False) ``--levels FILE``, mutually exclusive."""
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--profile", metavar="NAME",
        help=f"Evaluate a shipped maturity-model profile ({', '.join(profile_names())}) instead of "
             "the default model. The report's summary names it and says whether every practice holds.")
    if levels:
        group.add_argument(
            "--levels", metavar="FILE",
            help="Evaluate a custom maturity model (TOML, lib/scoring/levels.py format) instead of the default.")


# The published headless schema, whose ``scans`` names are the blocks the collectors produce.
SIGNALS_SCHEMA = DEFAULT_LEVELS.parent.parent / "references" / "signals.schema.json"


def collector_blocks() -> frozenset[str]:
    """The blocks some collector produces: the ``scans`` names of the published headless schema,
    less the ``--pack`` block, as ``level_signals.scan_names`` reads them. Read from the file so
    this module never imports the scan registry, which reaches the platform clients."""
    schema = json.loads(SIGNALS_SCHEMA.read_text(encoding="utf-8"))
    return frozenset(schema["properties"]["scans"]["propertyNames"]["enum"]) - {PACK_BLOCK}


def check_profile(name: str, model: MaturityModel) -> None:
    """``ProfileError`` naming the first rule profile ``name`` breaks (#1667): a Step that is not
    the default model's Step of the same number, unchanged, or a row reading a block no
    collector produces. A row the default model lacks is allowed."""
    default_steps = {step["step"]: step for step in default_model()["steps"]}
    for step in model["steps"]:
        if default_steps.get(step["step"]) != step:
            raise ProfileError(f"profile {name}: Step {step['step']} is not the default model's Step "
                               f"{step['step']}; a profile keeps the default Steps unchanged")
    produced = collector_blocks()
    for row in model["rows"]:
        unknown = sorted(set(row_blocks(row)) - produced)
        if unknown:
            raise ProfileError(f"profile {name}: row {row['id']} reads {', '.join(unknown)}, which no "
                               "collector produces")


def resolve(profile: str | None, levels: str | Path | None,
            validator: PathValidator | None = None) -> ModelChoice:
    """The model ``--profile`` or ``--levels`` names, else the default; ``ProfileError`` on a
    bad name, both flags at once, or a model ``lib.scoring.levels`` refuses."""
    if profile is not None and levels is not None:
        raise ProfileError("--profile and --levels each choose the model: pass one")
    try:
        if profile is not None:
            model = load_levels(profile_path(profile), validator)
            check_profile(profile, model)
            choice = ModelChoice(model, "profile", profile)
            _ready_words(choice)  # a profile without verdict words fails here, at load (#1696)
            return choice
        if levels is not None:
            path = Path(levels)
            model = load_levels(path, validator)
            if model["version"].startswith(RESERVED_PREFIXES) or model["version"] in ("default", *profile_names()):
                raise ProfileError(
                    f"{path.name} has version {model['version']!r}: 'default', a profile name and versions "
                    f"starting {' or '.join(RESERVED_PREFIXES)} name the shipped models, so give a custom "
                    "model its own")
            return ModelChoice(model, "file", path.name)
    except (LevelsError, OSError) as e:
        raise ProfileError(str(e)) from e
    return ModelChoice(default_model(), "default", "default")


def single_repo_choice(profile: str | None, levels: str | Path | None,
                       validator: PathValidator | None = None, packs: Sequence[Pack] = ()) -> ModelChoice:
    """``resolve``, refusing a model that reads a block the single-repository level does not.
    With ``packs`` (``--pack``, #1273) the level also reads the ``pack`` block, so a model may
    read ``pack.<pack>.<check>``; ``lib.scoring.level_signals.signal_path_validator(packs)`` refuses a
    path of a pack that was not passed, naming ``--pack``. Each pack's rows are layered onto
    the model (``lib.pack_layering.layer_packs``, #1274); a layering error is a ``ProfileError``."""
    choice = resolve(profile, levels, validator)
    try:
        choice = ModelChoice(layer_packs(choice.model, choice.name, packs, validator), choice.kind, choice.name)
    except PackError as e:
        raise ProfileError(str(e)) from e
    readable = {*DEFAULT_BLOCKS, *PROFILE_BLOCKS, *((PACK_BLOCK,) if packs else ())}
    outside = sorted(set(model_blocks(choice.model)) - readable)
    if outside:
        raise ProfileError(
            f"{choice.label} reads {', '.join(outside)}, which the single-repository level does not "
            f"read (it reads the default model's and the shipped profiles' blocks: {', '.join(sorted(readable))}); "
            "use /fleet --levels for this model")
    return choice


def _definitions(model: MaturityModel) -> dict[str, tuple[object, ...]]:
    """Each condition id with what defines it: the row's title and scope and the level's fields."""
    return {f"{row['id']}.{level['level']}": (row["title"], row["scope"], sorted(level.items()))
            for row in model["rows"] for level in row["levels"]}


def non_default_ids(model: MaturityModel) -> list[str]:
    """The condition ids ``model`` defines that the default model does not define the same way."""
    default = _definitions(default_model())
    return [cid for cid, d in _definitions(model).items() if default.get(cid) != d]


def _state_words(condition: ConditionResult) -> str:
    state = condition["state"]
    if condition.get("disposition") == "excluded_by_owner":
        return f"excluded by owner: {condition.get('exclusion_kind', 'other').replace('_', ' ')}"
    reason = condition.get("reason", "no_value")
    if reason.startswith("requires:"):
        return reason_word(reason)
    if state == "not_measured":
        return f"not measured: {reason_word(reason)}"
    if condition.get("polarity") == "hazard":
        return "hazard present"
    return "not met"


def _practice(cid: str, model: MaturityModel) -> str:
    """A condition in words: its row's title, with the level when it is above 1."""
    row_id, _, number = cid.rpartition(".")
    title = next((row["title"] for row in model["rows"] if row["id"] == row_id), row_id)
    source = row_source(model, row_id)
    if source is not None and source in pack_sources(model):
        title = f"{title} [pack {source}]"
    return title if number == "1" else f"{title}, level {number}"


def _readiness(level: LevelResult, choice: ModelChoice, foreign: set[str]) -> str:
    ready, not_ready = _ready_words(choice)
    missing = [c for c in level["conditions"] if not holds(c)]
    if not missing:
        return f"{ready} ({choice.label})."
    parts = [f"{_practice(c['id'], choice.model)} ({_state_words(c)})"
             + (" [not in the default model]" if c["id"] in foreign else "") for c in missing]
    # one short sentence per missing practice, so the line stays plain however many are missing
    return " ".join([f"{not_ready} ({choice.label}).", *(f"Missing: {part}." for part in parts)])


def _packs_fact(level: LevelResult, model: MaturityModel, packs: list[str]) -> CardFact:
    """Every condition of a pack row with its state, naming its pack (#1274)."""
    parts = [f"{_practice(c['id'], model)} ({'in place' if holds(c) else _state_words(c)})"
             for c in level["conditions"] if c.get("source") in packs]
    return {"fact_id": "model_packs", "text": f"Practice packs {', '.join(packs)}: {'; '.join(parts)}."}


def model_facts(level: LevelResult, choice: ModelChoice | None) -> list[CardFact]:
    """The summary lines naming a non-default model and whether it holds, each with its fact
    id, then the practice packs line when a pack added rows; ``[]`` for the default alone."""
    packs = pack_sources(choice.model) if choice is not None else []
    if choice is None or choice.kind == "default":
        return [_packs_fact(level, choice.model, packs)] if choice is not None and packs else []
    first = (f"Maturity model: profile {choice.name}, not the default." if choice.kind == "profile"
             else f"Maturity model: {choice.name}{CUSTOM_MODEL_SUFFIX}")
    foreign = non_default_ids(choice.model)
    facts: list[CardFact] = [{"fact_id": "model", "text": first},
                             {"fact_id": "model_holds", "text": _readiness(level, choice, set(foreign))}]
    if foreign:
        facts.append({"fact_id": "model_extra", "text": "Not in the default model: "
                      f"{'; '.join(_practice(c, choice.model) for c in foreign)}."})
    if packs:
        facts.append(_packs_fact(level, choice.model, packs))
    return facts


def readiness_fact(level: LevelResult, choice: ModelChoice | None) -> CardFact:
    """The readiness line alone as the ``model_holds`` fact, for a ``readiness`` headline over
    the default model (``lib/headline_kinds.py``, #1697), whose ``model_facts`` holds no such line."""
    choice = choice or ModelChoice(default_model(), "default", "default")
    return {"fact_id": "model_holds", "text": _readiness(level, choice, set(non_default_ids(choice.model)))}


def model_lines(level: LevelResult, choice: ModelChoice | None) -> list[str]:
    """``model_facts`` as plain text."""
    return [f["text"] for f in model_facts(level, choice)]
