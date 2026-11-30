"""The published field descriptions of the ``change_controls`` block (#1665).

Kept beside ``lib/run/scan_block_schemas.py``, which is near the file-size ceiling, and read
into its ``BLOCK_SCHEMAS``, so ``signals.schema.json`` and ``repos.schema.json`` describe the
block alike. Each branch setting is a value or null, and a null carries a ``<field>_reason``
code. Tests: ``tests/test_scan_block_schemas.py``.
"""
from __future__ import annotations

from lib.run_context_types import JsonDict

_BOOL_OR_NULL: JsonDict = {"type": ["boolean", "null"]}
_INT_OR_NULL: JsonDict = {"type": ["integer", "null"]}

# (field, kind, what it reads); a null means the setting could not be read.
_SETTINGS: tuple[tuple[str, JsonDict, str], ...] = (
    ("pr_required", _BOOL_OR_NULL,
     "A change must arrive through a pull or merge request (a pull_request rule or required "
     "reviews on GitHub; no role may push on GitLab)."),
    ("required_approvals", _INT_OR_NULL,
     "Approvals a change needs: the larger of the ruleset and protection counts on GitHub, the "
     "largest covering approval rule on GitLab; null with tier_not_enforceable on GitLab Free."),
    ("last_push_approval", _BOOL_OR_NULL,
     "The most recent pusher cannot approve (GitHub require_last_push_approval). Null with "
     "not_equivalent on GitLab (tier_not_enforceable on Free), which has no such setting: barring committers from approving "
     "still lets a person who pushed someone else's commits approve."),
    ("dismiss_stale_reviews", _BOOL_OR_NULL,
     "A new push dismisses earlier approvals (GitHub dismiss_stale_reviews; GitLab "
     "reset_approvals_on_push)."),
    ("required_status_checks", _INT_OR_NULL,
     "Distinct status check contexts a merge waits for (GitHub only; null with not_supported "
     "on GitLab)."),
    ("force_push_blocked", _BOOL_OR_NULL, "A force push to the branch is refused."),
    ("deletion_blocked", _BOOL_OR_NULL, "The branch cannot be deleted by a push."),
    ("enforce_admins", _BOOL_OR_NULL,
     "The rules bind administrators too: classic protection's flag, or with no classic "
     "protection whether a ruleset applies; null with mixed_sources when classic protection "
     "exempts administrators and a ruleset also applies (GitHub only; null with not_supported "
     "on GitLab)."),
    ("bypass_defined", _BOOL_OR_NULL,
     "Some actor may bypass the rules: a listed bypass actor or allowance, or administrators "
     "when classic protection does not bind them and no ruleset applies; null when a ruleset's "
     "bypass list was not returned (it needs write access to the ruleset), or with "
     "mixed_sources when classic protection exempts administrators and a ruleset also applies."),
    ("bypass_actor_count", _INT_OR_NULL,
     "Actors allowed to bypass: ruleset bypass actors and classic bypass allowances on GitHub, "
     "push grants naming a user, group or deploy key on GitLab. A count, never a list."),
    ("code_owner_review", _BOOL_OR_NULL,
     "A change needs a code owner's approval (the rules' require_code_owner_review or classic "
     "protection's require_code_owner_reviews; GitHub only, null with not_supported on GitLab)."),
    ("code_owners_present", _BOOL_OR_NULL,
     "A CODEOWNERS file on the branch (root, .github/ or docs/) names an owner: the checkout's for "
     "the default branch, a contents read for a configured one; false when none does, so a "
     "required code owner review has no one to ask (GitHub only, null with not_supported on "
     "GitLab)."),
)


def _branch() -> JsonDict:
    props: JsonDict = {
        "name": {"type": "string", "description": "The branch name; dropped in counts-only output."},
        "default": {"type": "boolean", "description": "True for the repository's default branch."},
    }
    for field, kind, what in _SETTINGS:
        props[field] = {**kind, "description": what}
        props[f"{field}_reason"] = {"type": "string",
                                    "description": f"Why {field} is null (a reason code)."}
    return {"type": "object", "properties": props}


CHANGE_CONTROLS: JsonDict = {
    "description": (
        "The branch settings an auditor tests (lib/hosting/change_controls.py, #1665), read "
        "through gh or glab for the default branch and each branch [change_controls] branches "
        "names. A platform block: a refused repository read is available false with a reason; a "
        "setting the token, scope or plan cannot read is null with its reason code, never false."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": {"type": "string", "description": "Why the block is unavailable."},
        "provider": {"type": "string", "enum": ["github", "gitlab"], "description": "The platform read."},
        "configured": {"type": "boolean",
                       "description": "True when [change_controls] branches named a branch."},
        "branches": {"type": "array", "items": _branch(),
                     "description": "One entry per branch read, the default branch first."},
    },
}
