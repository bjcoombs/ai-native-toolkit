"""Where a met hazard was found, worded for its HAZARD line (#1790).

``hazard_where(condition_id, data)`` reads the hazard's own block in ``data`` (a run context or
``scans``) and names the sources behind it, the first ``SHOWN`` joined by ``"; "`` and the rest
as a count (``a.yml; b.yml and 3 more``). ``""`` when the hazard has no located source here: a
row this module does not know, a block that is absent or a counts-only one whose paths are gone.

- ``agent-job-write-access``: each ``agent_ops.agent_jobs`` entry with a write scope and no
  split, as ``<path> job <job> (write scopes: <scopes>)``; a job id that is empty (the agent
  sign sits outside every job) names the file only. A job with a trusted-author guard (#1753)
  adds ``trusted-author guard`` inside the brackets and is named after every unguarded job;
- ``agent-rewrites-instructions``: ``agent_ops.agent_instruction_rewrite_files``;
- ``ci-skip-label``: ``ci_hazards.skip_label_files``;
- ``ci-test-failures-ignored``: ``ci_hazards.test_failure_files``;
- ``ci-instructions-unchecked``: ``ci_hazards.unchecked_instruction_files``.

``lib.scoring.level_tally`` stores it as the hazard entry's ``where`` (absent when ``""``) and
``lib.scoring.headline`` prints it. It is text drawn from repository paths, so counts-only
output drops it (``checks/core/level.toml``).
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["SHOWN", "hazard_where"]

# The sources named on one line; the rest are counted.
SHOWN = 2

_CI_FILES = {
    "ci-skip-label": "skip_label_files",
    "ci-test-failures-ignored": "test_failure_files",
    "ci-instructions-unchecked": "unchecked_instruction_files",
}


def _paths(block: Any, key: str) -> list[str]:
    values = block.get(key) if isinstance(block, Mapping) else None
    return [v for v in values if isinstance(v, str) and v] if isinstance(values, list) else []


def _write_jobs(block: Any) -> list[str]:
    jobs = block.get("agent_jobs") if isinstance(block, Mapping) else None
    out: list[tuple[bool, str]] = []
    for job in jobs if isinstance(jobs, list) else []:
        if not isinstance(job, Mapping) or job.get("scope") != "write" or job.get("split"):
            continue
        path, name = job.get("path"), job.get("job")
        if not isinstance(path, str) or not path:
            continue
        scopes = [s for s in job.get("write_scopes") or [] if isinstance(s, str)]
        guarded = job.get("trusted_author_guard") is True
        notes = ([f"write scopes: {', '.join(scopes)}"] if scopes else []) + (
            ["trusted-author guard"] if guarded else [])
        named = f"{path} job {name}" if isinstance(name, str) and name else path
        out.append((guarded, named + (f" ({'; '.join(notes)})" if notes else "")))
    return [text for _, text in sorted(out, key=lambda pair: pair[0])]


def _sources(row: str, data: Mapping[str, Any]) -> list[str]:
    if row == "agent-job-write-access":
        return _write_jobs(data.get("agent_ops"))
    if row == "agent-rewrites-instructions":
        return _paths(data.get("agent_ops"), "agent_instruction_rewrite_files")
    if row in _CI_FILES:
        return _paths(data.get("ci_hazards"), _CI_FILES[row])
    return []


def hazard_where(condition_id: str, data: Mapping[str, Any] | None) -> str:
    """The sources behind the hazard ``condition_id`` (``<row id>.<level>``), capped at ``SHOWN``
    with a count of the rest; ``""`` when none is located (module doc)."""
    sources = _sources(condition_id.rsplit(".", 1)[0], data or {})
    if not sources:
        return ""
    rest = len(sources) - SHOWN
    return "; ".join(sources[:SHOWN]) + (f" and {rest} more" if rest > 0 else "")
