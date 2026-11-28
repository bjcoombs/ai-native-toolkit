"""The top card's headline kinds and the disclosures each kind carries, as code constants (#1697).

A run's card (``lib/top_card.py``) leads with one of four headlines, a closed set
(``HEADLINE_KINDS``):

- ``step``: the Step the repository holds (``Step 3 of 4: unattended agent changes.``), the
  default run's headline, unchanged;
- ``readiness``: whether every practice of the run's model holds (``Ready for handover
  (profile: handover).``), the profile run's headline and that of a model with no Steps, so
  such a model never opens on a Step it does not have;
- ``rollup``: the run's conditions counted in four states (``Roll-up of 15 conditions: held 9,
  not held 3, not measured 2, excluded by the owner 1.``), with no share or grade;
- ``level``: the highest level every practice holds (``Level 1 of 2: every practice holds
  level 1.``).

``kind_for(choice_kind, model)`` is the kind a run gets from its model choice: ``readiness``
for a profile or a model with no Steps, else ``step``. A lens (``lib/lenses.py``, #1698) names
its kind instead; ``require_kind(value)`` is the one check every kind passes, raising
``HeadlineKindError`` naming the four kinds for any other value, so an unknown kind is an
error, never a default.

``DISCLOSURES`` holds the text of every disclosure, keyed by id, and nowhere else does;
``KIND_DISCLOSURES`` gives each kind its ordered ids. ``step`` carries none: its caveats are
the card's own gate lines (a gate not measured is worded so, #1640), and the default card stays
as it was. The card ends with its kind's disclosures, one paragraph each
(``disclosure_facts``), so both report paths paste them with the card; a lens (#1698) names
its own ordered ids, which hold every id of its kind and may add others. ``assess_finalize.py``
calls ``disclosure_errors(headline, report_path)`` before it writes anything and stops the
run, naming each disclosure id the report does not carry byte for byte. A headline block
without ``kind`` (written before #1697) or without a card (counts-only, unavailable) needs
none. Tests: ``tests/test_headline_kinds.py``.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import get_args

from lib.card_facts import CardFact, top_step
from lib.scoring.headline import GLOSSARY_URL
from lib.scoring.level_result_types import HeadlineKind
from lib.scoring.levels import MaturityModel

__all__ = ["DISCLOSURES", "HEADLINE_KINDS", "KIND_DISCLOSURES", "HeadlineKind", "HeadlineKindError",
           "disclosure_errors", "disclosure_facts", "kind_for", "require_kind"]

HEADLINE_KINDS: tuple[HeadlineKind, ...] = get_args(HeadlineKind)

_CATALOG_URL = "https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/what-we-measure.md"
_NOT_MEASURED = f"[not measured]({GLOSSARY_URL}#not-measured)"

# The one home of each disclosure's words; finalize checks each byte for byte.
DISCLOSURES: dict[str, str] = {
    "not_attestation": (f"Not an attestation: this report states what the repository and its CI show, read by "
                        f"[the checks /assess runs]({_CATALOG_URL}); no auditor has examined it."),
    "unmeasured_not_met": (f"Not measured is not met: a condition the run could not read stays {_NOT_MEASURED}, "
                           "with its reason, and never counts as met."),
    "token_scope": (f"Token scope: the run reads only what its token can see; a setting outside that scope "
                    f"reads {_NOT_MEASURED}."),
    "plan_gates": (f"Plan gates: a setting the hosting plan does not offer reads {_NOT_MEASURED}, "
                   "never met and never not met."),
    "model_scope": (f"Model scope: this verdict covers only the practices the [maturity model]"
                    f"({GLOSSARY_URL}#maturity-model) lists."),
}

KIND_DISCLOSURES: dict[HeadlineKind, tuple[str, ...]] = {
    "step": (),
    "readiness": ("unmeasured_not_met", "model_scope"),
    "rollup": ("not_attestation", "unmeasured_not_met", "token_scope", "plan_gates"),
    "level": ("not_attestation", "unmeasured_not_met", "model_scope"),
}


class HeadlineKindError(ValueError):
    """A headline kind outside ``HEADLINE_KINDS``, or a kind the model cannot carry."""


def require_kind(value: object) -> HeadlineKind:
    """``value`` when it is one of ``HEADLINE_KINDS``; ``HeadlineKindError`` naming them otherwise."""
    for kind in HEADLINE_KINDS:
        if value == kind and isinstance(value, str):
            return kind
    raise HeadlineKindError(f"unknown headline kind {value!r}; the kinds are: {', '.join(HEADLINE_KINDS)}")


def kind_for(choice_kind: str, model: MaturityModel) -> HeadlineKind:
    """The kind a run gets from its model choice (``profiles.ModelChoice.kind``): ``readiness``
    for a profile or a model with no Steps, else ``step``."""
    return "readiness" if choice_kind == "profile" or top_step(model) is None else "step"


def disclosure_facts(kind: HeadlineKind, ids: Sequence[str] | None = None) -> list[CardFact]:
    """The disclosures of ``kind`` in order, each a card fact ``disclosure:<id>``; a lens's own
    ``ids`` (``lib/lenses.py``, which holds every id of the kind) in their order instead."""
    return [{"fact_id": f"disclosure:{d}", "text": DISCLOSURES[d]} for d in (KIND_DISCLOSURES[kind] if ids is None else ids)]


def disclosure_errors(block: object, report: Path) -> list[str]:
    """One error per disclosure the ``headline`` block's kind requires that ``report`` does not
    carry byte for byte; one for an unknown kind, card or not, or an absent report; ``[]`` for a
    block with no ``kind`` or no card."""
    if not isinstance(block, Mapping) or "kind" not in block:
        return []
    try:
        kind = require_kind(block["kind"])
    except HeadlineKindError as e:
        return [f"headline.kind in run-context.json: {e}"]
    required = KIND_DISCLOSURES[kind]
    if not required or not block.get("summary_markdown"):
        return []
    try:
        text = report.read_text(encoding="utf-8")
    except OSError:
        return [f"{report.name} was not found; a {kind} run's report carries the disclosures "
                f"{', '.join(required)}"]
    return [f"{report.name} does not carry the {d} disclosure byte for byte; paste headline.summary_markdown "
            "from run-context.json as it stands" for d in required if DISCLOSURES[d] not in text]
