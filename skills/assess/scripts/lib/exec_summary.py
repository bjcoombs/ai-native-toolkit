"""The headline block with the report's top card filled in (#1102, #1252).

``run_headline(level, since, choice, rollup, measured, assess_dir)`` is the run context's
``headline`` block: ``lib/scoring/headline.py`` words the level under the run's model, and
``summarised`` fills the three fields that block leaves empty with the top card
(``lib/top_card.py``), which states each fact about where the repository stands once:

- ``summary_lines``: the card's lines, plain text. A run under a profile or a ``--levels``
  model (#1150) leads them with ``lib.profiles.model_lines``: the model named, then whether
  every practice holds (``Ready for handover (profile: handover).``) or exactly which do not,
  then the practices the default model does not define, when there are any. A default run
  has none of them;
- ``call_to_action``: the card's one ``Start here:`` line;
- ``summary_markdown``: the lines as paragraphs, the card's lead line bold, which the
  deterministic report (``assess_report.py``) and the findings template paste verbatim at the
  very top.

- ``kind``: the card's headline kind (``lib/headline_kinds.py``, #1697), ``kind_for`` the run's
  model choice unless the caller names one: ``step`` for the default run, whose card is as it
  was, and ``readiness`` for a profile or a model with no Steps, whose bold lead is then the
  readiness line, not the Step. A ``readiness`` card over the default model gains that line
  (``profiles.readiness_fact``). The card ends with the kind's disclosures, which
  ``assess_finalize.py`` checks in the report byte for byte. A lens (``lib/lenses.py``, #1698)
  passes its own kind and its ordered disclosure ids to ``run_headline``.

``summary_facts`` returns the same lines with the fact id of each (``profiles.model_facts``
then ``top_card.card_facts``), for the construction tests (``tests/test_card_construction.py``,
#1253). The card reads the ``since_last_run`` block, the ``unit_rollup`` block (the sibling unit that
already holds the blocking gate), the measured commit and the first open action of
``<assess_dir>/actions.json`` (``top_card.read_first_action``). A headline that is unavailable
keeps the fields empty. Under counts-only the three fields are dropped.

``run_headline`` also suffixes the one-line ``summary`` with the model's label under a profile
or a ``--levels`` model (``Step 3 · all gates held (profile: citizen)``), because the badge and
the ``log.md`` readiness line carry only that line; a default run's summary is unchanged. Tests:
``tests/test_exec_summary.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from lib.scoring.headline import headline
from lib.scoring.level_result_types import DeclineRecord, Headline, LevelResult
from lib.scoring.level_tally import EXCLUSIONS_BLOCK, run_declines
from lib.scoring.levels import MaturityModel
from lib.card_facts import CardFact
from lib.headline_kinds import HeadlineKind, kind_for, require_kind
from lib.profiles import ModelChoice, chosen_model, model_facts, readiness_fact
from lib.top_card import GATE_TASK, STEP_GATES_URL, CardAction, card_facts, card_markdown, read_first_action

__all__ = ["GATE_TASK", "STEP_GATES_URL", "run_headline", "summarised", "summary_facts"]


def _kind(choice: ModelChoice | None, model: MaturityModel, kind: str | None) -> HeadlineKind:
    return kind_for("default" if choice is None else choice.kind, model) if kind is None else require_kind(kind)


def summary_facts(level: LevelResult, model: MaturityModel, since: Any, choice: ModelChoice | None = None,
                  rollup: Any = None, head_sha: str | None = None,
                  action: CardAction | None = None, kind: str | None = None,
                  disclosures: Sequence[str] | None = None) -> list[CardFact]:
    """The card's lines with their fact ids: the model lines of a profile or ``--levels`` run
    (with the readiness line for a ``readiness`` card that has none), then the card."""
    headline_kind = _kind(choice, model, kind)
    named = model_facts(level, choice)
    if headline_kind == "readiness" and not any(f["fact_id"] == "model_holds" for f in named):
        named = [readiness_fact(level, choice), *named]
    return [*named, *card_facts(level, model, since, rollup, head_sha, action, headline_kind, disclosures)]


def summarised(block: Headline, level: Any, since: Any, model: MaturityModel,
               choice: ModelChoice | None = None, rollup: Any = None, head_sha: str | None = None,
               action: CardAction | None = None, kind: str | None = None,
               disclosures: Sequence[str] | None = None) -> Headline:
    """``block`` with its summary fields holding the top card; unchanged when the headline is
    unavailable or ``level`` is not a level result. ``choice`` is the run's model choice: a
    profile or ``--levels`` model leads the lines with ``profiles.model_lines``."""
    if block.get("available") is not True or not isinstance(level, dict) or "tally" not in level:
        return block
    result = cast(LevelResult, level)  # narrowed by the tally check above
    headline_kind = _kind(choice, model, kind)
    facts = summary_facts(result, model, since, choice, rollup, head_sha, action, headline_kind, disclosures)
    lines = [f["text"] for f in facts]
    start = next((f["text"] for f in facts if f["fact_id"] == "start_here"), "")
    named = sum(1 for f in facts if f["fact_id"].startswith("model"))
    ids = [f["fact_id"] for f in facts]
    lead = ids.index("model_holds") if headline_kind == "readiness" else named
    step_at = ids.index("lead") if "lead" in ids else -1  # no Step line: no Step link
    return {**block, "summary_lines": lines, "call_to_action": start, "kind": headline_kind,
            "summary_markdown": card_markdown(lines, lead_at=lead, named=named, step_at=step_at)}


def _head_sha(measured: Any) -> str | None:
    sha = measured.get("head_sha") if isinstance(measured, Mapping) else None
    return sha if isinstance(sha, str) and sha else None


def run_headline(level: Any, since: Any, choice: ModelChoice | None, rollup: Any = None,
                 measured: Any = None, assess_dir: Path | None = None, exclusions: Any = None,
                 kind: str | None = None, disclosures: Sequence[str] | None = None) -> Headline:
    """The run context's ``headline`` block: the headline of ``level`` under the run's model
    (``choice``, the default when None), with the top card from ``since``, the unit roll-up,
    the measured commit and ``<assess_dir>/actions.json``, and the DECLINED badge's owner and
    reason from the ``owner_exclusions`` block's decline records (#828). A lens (``lib/lenses.py``,
    #1698) names its ``kind`` and its ordered ``disclosures``; None keeps the run's own."""
    model = chosen_model(choice)
    declines = cast("list[DeclineRecord]", run_declines({EXCLUSIONS_BLOCK: exclusions}))
    block = summarised(headline(level, model, declines), level, since, model, choice, rollup,
                       _head_sha(measured), read_first_action(assess_dir), kind, disclosures)
    if choice is None or choice.kind == "default":
        return block
    # the badge and the log.md line carry only the summary: it names the model it came from
    return {**block, "summary": f"{block['summary']} ({choice.label})"}
