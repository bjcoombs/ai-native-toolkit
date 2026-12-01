"""Shared fixture history for tests that need a reliable accretion ratchet reading."""
from __future__ import annotations

from pathlib import Path


def background_history(repo: Path, commit) -> None:
    """Lay 30 small doc commits, one a day from 90 to 61 days ago.

    Takes the walk past the accretion ratchet's short-history minimums (30 days
    and 30 commits, #1758) so the scan reads reliable and its finding is ranked.
    A markdown file is never flagged as accretion.
    """
    log = repo / "docs" / "log.md"
    log.parent.mkdir(parents=True, exist_ok=True)
    for i in range(30):
        log.write_text(f"entry {i}\n", encoding="utf-8")
        commit(f"log {i}", days_ago=90 - i)
