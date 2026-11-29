"""Run-context shape for the ``blocker_actions`` block (#1646).

A sibling of ``lib/run_context_types.py``, which is at its line budget. Built by
``lib/report/blocker_actions.py``.
"""
from __future__ import annotations

from typing import TypedDict


class BlockerAction(TypedDict):
    """The next Step's unmet gate as a ready Top 3 action: the first one holds slot 1."""

    condition: str  # the gate's first unmet condition, an id ``level.conditions`` lists
    gate: str  # the Step gate id
    step: int  # the Step the gate holds back
    action: str  # the check manifest's fix of the condition's criteria
    done_when: str  # the gate's end state, then the next run reading the condition met
    why: str  # the condition's why from the level result; "" when it has none
