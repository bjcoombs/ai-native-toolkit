"""The report line the ``change_controls`` block gives: code owner review that asks no one (#1750).

A branch rule can require code owner review while no CODEOWNERS file on the branch names an
owner. GitHub then has no owner to request, so the rule requires nothing, though it reads as a
control. ``code_owner_finding(block)`` names every branch where ``code_owner_review`` is true and
``code_owners_present`` is false, in block order, in one line; it returns ``""`` for an
unavailable or absent block and for a branch where either field is null, so an unread setting
or file never reads as a finding. ``assess_report.render_report`` adds the line under the
cross-practice findings. No maturity-model row reads it: it has no Step effect.
Tests: ``tests/test_change_controls_code_owners.py``.
"""
from __future__ import annotations

from typing import Any


def code_owner_finding(block: Any) -> str:
    """The code-owner-review line for a ``change_controls`` block, or ``""`` (see the module doc)."""
    if not isinstance(block, dict) or block.get("available") is not True:
        return ""
    branches = block.get("branches")
    names = [b.get("name") for b in branches if isinstance(b, dict)
             and b.get("code_owner_review") is True and b.get("code_owners_present") is False
             and isinstance(b.get("name"), str)] if isinstance(branches, list) else []
    if not names:
        return ""
    listed = ", ".join(f"`{n}`" for n in names)
    noun = "Branch" if len(names) == 1 else "Branches"
    verb = "requires" if len(names) == 1 else "require"
    return (f"**Code owner review with no code owners:** {noun} {listed} {verb} code owner "
            "review, but no CODEOWNERS file there names an owner, so the rule has no one to ask "
            "and adds no review. Add a CODEOWNERS file that names an owner, or drop the setting.")
