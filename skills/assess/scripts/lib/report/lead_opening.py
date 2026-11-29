"""The written report opens with a profile's lead decisions, checked at finalize (#1825).

``.assess/assess-report.md`` is the report a person reads, and the model writes it. When the run's
maturity model names ``lead_decisions`` (a shipped profile; ``lib/scoring/lead_decisions.py``), its
first ``## `` section is ``SECTION``, and that section starts with the entries the deterministic
report prints under ``### Decisions that lead`` (``capability_section.lead_entries``), in the
model's order. ``skills/assess-findings/SKILL.md`` has the writer copy them from
``assess_report.py <repo> --stdout``.

``lead_errors(ctx, report)`` is what ``assess_finalize.py`` refuses on: ``[]`` when the report
opens that way, else one error that ends with the section to paste, so a run whose context
``--stdout`` cannot read (a ``--scope`` run) still has it. The section passes only byte for byte:
missing, below another ``## `` section, inside a ``<details>`` fold, reordered, short of an entry,
or with prose above the entries, it is refused. Text after the entries is the writer's. A heading
inside a code fence (backticks or tildes) is not read as a section, and only a line that opens
with ``<details>`` or ``</details>`` opens or closes a fold.

A model that names no lead decisions, the default model among them, and a custom ``--levels`` run,
whose model the run context does not hold, are not checked: the deterministic report names no
decisions for them either.
Tests: ``tests/test_lead_decisions_written.py``.
"""
from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from lib.report.capability_section import capability_model, lead_entries

SECTION = "## Decisions that lead"


def _opens_with(text: str, entries: str) -> bool:
    """Whether the first ``## `` section of ``text`` is ``SECTION``, unfolded, and starts with ``entries``."""
    lines = text.split("\n")
    fenced = False
    folds = 0
    for i, line in enumerate(lines):
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        if fenced:
            continue
        opening = line.lstrip()
        folds += opening.startswith("<details") - opening.startswith("</details>")
        if line.startswith("## "):
            body = "\n".join(lines[i + 1:]).lstrip("\n")
            return line.rstrip() == SECTION and folds <= 0 and f"{body}\n".startswith(f"{entries}\n")
    return False


def lead_errors(ctx: Mapping[str, Any], report: Path) -> list[str]:
    """One error when the run's model names lead decisions and ``report`` does not open with them."""
    entries = lead_entries(ctx.get("level"), capability_model(ctx))
    if not entries:
        return []
    try:
        text = report.read_text(encoding="utf-8")
    except OSError:
        problem = f"{report.name} was not found"
    else:
        if _opens_with(text, entries):
            return []
        problem = f"{report.name} does not open with the maturity model's lead decisions"
    return [f"{problem}; make this its first section, above every other '## ' heading, as it stands:"
            f"\n\n{SECTION}\n\n{entries}\n"]
