"""The ``instruction_map`` run-context block (#1896): one record per instruction file.

Built by ``lib/instructions/instruction_map.py``; the instruction-file map (#1850) draws it.
"""
from __future__ import annotations

from typing import TypedDict

__all__ = ["InstructionMapBlock", "InstructionMapFile", "InstructionMapSection", "MapRatios"]


class MapRatios(TypedDict):
    """The ``instruction_complexity.ratios`` fields the map colours by; null with no units."""

    conditional_share: float | None
    nested_conditions: int
    nested_per_unit: float | None
    directive_density: float | None


class InstructionMapSection(TypedDict):
    heading: str
    start_line: int  # 1-based
    ratios: MapRatios


class InstructionMapFile(TypedDict):
    path: str  # repo-relative POSIX
    kind: str  # instruction | rule | skill | agent | reference
    load: str  # always | on_demand
    tokens: int
    token_family: str  # "ctok_v<family>:<version>", "estimate_chars_4" or "estimate_chars_4:ctok_<failure>"
    ratios: MapRatios
    sections: list[InstructionMapSection]
    commits: int | None  # commits in churn_window; None when git history cannot be read
    disclosure_breaks: list[str]  # skill_disclosure rules a skill or agent file breaks
    mirrors: list[str]  # CLAUDE.md paths that mirror this AGENTS.md and are not listed apart (#1907)


class InstructionMapBlock(TypedDict):
    available: bool
    proxy: bool  # always True: a reading to look at, not a grade
    token_family: str
    churn_window: str | None  # pick_churn_window's window ("last 12mo", "all-time"), None with no history
    files: list[InstructionMapFile]
