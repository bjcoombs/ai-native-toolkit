"""The published field descriptions of the ``tracker_evidence`` block (#1710).

Kept beside ``lib/run/scan_block_schemas.py``, which is near the file-size ceiling, and read
into its ``BLOCK_SCHEMAS``, so ``signals.schema.json`` and ``repos.schema.json`` describe the
block alike. A count that was not read is null with a ``reason`` code, never 0. Tests:
``tests/test_scan_block_schemas.py``.
"""
from __future__ import annotations

from lib.run_context_types import JsonDict

_COUNT_OR_NULL: JsonDict = {"type": ["integer", "null"]}
_STRINGS: JsonDict = {"type": ["array", "integer"], "items": {"type": "string"}}


def _counts(source: str, what: str) -> JsonDict:
    return {
        "type": "object",
        "description": what,
        "properties": {
            "source": {"type": "string", "enum": [source],
                       "description": "The evidence class of the counts."},
            "changes_read": {**_COUNT_OR_NULL,
                             "description": "Changes read: first-parent commits for history (one "
                                            "per merged change on a squash or merge-commit "
                                            "branch), sampled merged changes for platform; null "
                                            "when none could be read."},
            "changes_with_key": {**_COUNT_OR_NULL,
                                 "description": "Changes carrying a key of a counted family, one seen "
                                                "on at least two changes; a change whose only key "
                                                "is a one-off is not counted. Null when none could "
                                                "be read."},
            "capped": {"type": "boolean",
                       "description": "The read stopped at its cap, so older changes were not read."},
            "families": {
                "type": "array",
                "description": "Each counted project-key family, most changes first; counts-only "
                               "output drops the family name and keeps its counts.",
                "items": {"type": "object", "properties": {
                    "family": {"type": "string",
                               "description": "The key prefix (ABC of ABC-123); dropped in "
                                              "counts-only output."},
                    "changes": {"type": "integer",
                                "description": "Changes carrying a key of the family."},
                    "tracker": {"type": "string",
                                "description": "The one tracker kind found, else unattributed."},
                }},
            },
            "reason": {"type": "string",
                       "description": "Why the counts are null, a reason code. History: "
                                      "not_a_repo, no_commits, shallow_clone, shallow_unknown, "
                                      "no_git or git_timeout. Platform: the sample's code, such "
                                      "as network, offline, no_remote or unsupported_host."},
        },
    }


TRACKER_EVIDENCE: JsonDict = {
    "description": (
        "Which outside issue trackers the repository shows evidence of and how many merged "
        "changes carry their project keys (lib/tracker_evidence.py, #1710). Counts, tracker kinds "
        "and key families only: no subject, title, branch name or author is kept."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": {"type": "string", "description": "Why the block is unavailable."},
        "trackers": {
            "type": "array",
            "description": "Each outside tracker kind with the evidence kinds it matched.",
            "items": {"type": "object", "properties": {
                "kind": {"type": "string", "description": "The tracker: jira or linear."},
                "evidence": {**_STRINGS,
                             "description": "Evidence kinds, sorted: ci, config, mcp, sdk. A list "
                                            "of strings; counts-only output keeps it."},
            }},
        },
        "history": _counts("git_history", "First-parent commit subjects of the history window, "
                                          "and the branch a merge subject names; read offline."),
        "platform": _counts("platform", "The merged-change sample's titles and head branches, "
                                        "read through gh or glab on the platform pass."),
    },
}
