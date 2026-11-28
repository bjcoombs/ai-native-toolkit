"""The ``decides`` and ``blind_to`` lines on a maturity model's rows and Steps (#1643, part of #1344).

Each row (a practice) and each ``[[steps]]`` entry may carry two lines of text:

- ``decides``: the decision the result supports, in plain words;
- ``blind_to``: what the evidence cannot show, and which evidence class (``static``,
  ``runtime`` or ``practice``, ``lib.scoring.evidence_classes``) would show it.

``lib.scoring.levels`` reads both keys through ``apply_lines``. Each is optional for the loader,
so a caller's own ``--levels`` model without them loads and scores as before; when present it
must be a non-empty string. Neither line changes a level, a condition, a tally or a Step.
The shipped models (``levels/default.toml`` and both profiles) carry both on every row and
Step, which ``tests/test_decision_lines.py`` requires (maintainer decision on #1344), along with
plain English, no critical word and an evidence class named in each ``blind_to``. Rendering
the lines in the report and on the fleet page is #1644.
"""
from __future__ import annotations

from typing import Any, Literal, Mapping, TypedDict

from lib.scoring.levels_fields import LevelsError

LineKey = Literal["decides", "blind_to"]
LINE_KEYS: tuple[LineKey, ...] = ("decides", "blind_to")


class DecisionLines(TypedDict, total=False):
    decides: str
    blind_to: str


def apply_lines(target: DecisionLines, entry: Mapping[str, Any], where: str) -> None:
    """Copy each line ``entry`` carries onto ``target``; raise ``LevelsError`` on an empty or non-text one."""
    for key in LINE_KEYS:
        if key not in entry:
            continue
        value = entry[key]
        if not isinstance(value, str) or not value.strip():
            raise LevelsError(f"{where}: '{key}' must be a non-empty string")
        target[key] = value
