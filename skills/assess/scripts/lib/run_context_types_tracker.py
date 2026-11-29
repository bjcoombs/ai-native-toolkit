"""The run context's ``tracker_evidence`` block (``lib/tracker_evidence.py``, #1710).

Kept in its own module because ``run_context_types.py`` sits at its size ceiling.
Tests: ``tests/test_tracker_evidence.py``.
"""
from __future__ import annotations

from typing import Literal, NotRequired, TypedDict

KeySource = Literal["git_history", "platform"]


class TrackerKind(TypedDict):
    """One outside tracker the repository shows evidence of."""

    kind: str  # a tracker slug of lib/agents/agent_building_vocab.py: jira, linear
    evidence: list[str]  # sorted evidence kinds: ci, config, mcp, sdk


class KeyFamily(TypedDict):
    """A project-key family (``ABC`` of ``ABC-123``) seen on at least two changes.

    ``family`` is kept in the run context and dropped from counts-only and fleet output."""

    family: str
    changes: int  # changes carrying a key of this family
    tracker: str  # the one tracker kind found, else "unattributed"


class KeyCounts(TypedDict):
    """Merged changes read from one source and how many carry a tracker key.

    Unread, both counts are null with ``reason`` (a bare reason code), never 0."""

    source: KeySource
    changes_read: int | None
    changes_with_key: int | None
    capped: bool  # the read stopped at its cap, so older changes were not read
    families: list[KeyFamily]  # most changes first, at most MAX_FAMILIES
    reason: NotRequired[str]


class TrackerEvidenceBlock(TypedDict):
    """Which outside trackers the repository shows evidence of, and how many merged
    changes carry their keys, offline from history and on the platform from the sample."""

    available: bool
    trackers: list[TrackerKind]
    history: KeyCounts
    platform: KeyCounts
    reason: NotRequired[str]
