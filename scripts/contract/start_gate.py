#!/usr/bin/env python3
"""Fail-closed start gate for an acceptance-contract run.

`start_gate.py <run-id>` is the entry-side executable enforcement of the
acceptance contract (PRD A1, success criterion 4). Each work-source command's
marathon-start step invokes it, and the run may not proceed unless one of two
doors is open:

- **Freeze evidence** recorded in `<contract-dir>/<run-id>.completion.json`
  (the contract's sha256 frozen before decomposition, with a passing kill test)
  -> exit 0. The run has a real contract to verify against at exit.
- **A signed operator skip** (`operator_signoff` recorded before the run starts)
  but no valid freeze -> exit 0 WITH a loud UNVERIFIED warning. The skip is
  *capped, not free*: `validate_completion.py` permanently caps such a run at
  UNVERIFIED - it can never certify PASS. The warning says so.
- **Neither** -> non-zero exit with an actionable message. The refusal is an
  executable code path, not skill prose.

Consistency with the exit side is deliberate: the freeze check delegates to
`validate_completion.freeze_evidence_valid`, so freeze evidence whose kill test
failed (or that lacks the frozen contract hash) is no more valid as *start*
evidence than it is as *exit* evidence. The two gates cannot drift apart.

The contract directory is resolved by `contract_location.resolve_contract_dir`,
shared with every other contract script: `--contract-dir`, then the
`ACCEPTANCE_CONTRACT_DIR` environment variable, then `.claude/contracts`
relative to the run cwd - so the gate is testable against a tmp dir.

A contract drafted from the ready queue (`draft.py`, issue #1328) is approved
by merging its pull request. When the run's `<run-id>.contract.md` carries the
draft marker, freeze evidence opens the door only once `draft_approval.py`
finds the draft on the default branch (`origin/HEAD`, or `--approved-ref`),
unchanged since the merge, and frozen at that committed hash. Otherwise the
gate refuses and names the reason. A hand-written contract skips this check.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

# Flat sibling modules (no package): put this directory on the path first.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import draft_approval  # noqa: E402
import validate_completion as vc  # noqa: E402
from contract_location import HELP_DEFAULT, resolve_contract_dir  # noqa: E402

_RULE = "=" * 70


def _load_record(contract_dir: Path, run_id: str) -> Optional[dict]:
    """Load the run's completion record, or None if absent/unreadable/malformed.

    A record we cannot read cannot back a start; the caller treats None as
    "no evidence" and refuses.
    """
    path = contract_dir / ("%s.completion.json" % run_id)
    try:
        with path.open(encoding="utf-8") as fh:
            record = json.load(fh)
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def start_gate(run_id: str, contract_dir: Path, approved_ref: Optional[str] = None) -> int:
    """Return 0 if the run may start, non-zero otherwise. Warnings go to stderr."""
    record = _load_record(contract_dir, run_id)

    if record is not None:
        freeze_valid, freeze_reason = vc.freeze_evidence_valid(record)
        unapproved = (
            draft_approval.refusal(contract_dir, run_id, record, approved_ref) if freeze_valid else None
        )
        if unapproved:
            print(
                "start gate: REFUSED - run %r cannot start: its contract is an unapproved "
                "draft: %s." % (run_id, unapproved),
                file=sys.stderr,
            )
            return 1
        if freeze_valid:
            print("start gate: OK - freeze evidence present for run %r." % run_id)
            return 0

        if vc.is_signed(record):
            # The signed door opens whenever freeze evidence is not valid - which
            # is two distinct exit outcomes, and the warning must name the right
            # one. A clean skip (no freeze evidence at all) is capped at
            # UNVERIFIED by the validator. A present-but-invalid freeze proceeding
            # under an operator sign-off is REJECTED at exit (the validator's
            # _refusal_gate sees a non-empty freeze dict and takes the
            # invalid-freeze branch, not the skip branch). Both refuse; neither can
            # certify PASS - only the verdict label differs, so state it precisely.
            if record.get("freeze_evidence"):
                headline = [
                    "UNCERTIFIABLE: run %r is starting on an operator sign-off" % run_id,
                    "despite INVALID freeze evidence (%s)." % freeze_reason,
                    "The exit validator will REJECT this run; it can NEVER certify PASS.",
                ]
            else:
                headline = [
                    "UNVERIFIED: run %r is starting WITHOUT a frozen acceptance" % run_id,
                    "contract. A signed operator skip is recorded, so the run may",
                    "proceed - but it is permanently CAPPED at UNVERIFIED and can",
                    "NEVER certify PASS.",
                ]
            print(
                "\n".join(
                    [
                        _RULE,
                        *headline,
                        "validate_completion.py enforces this at exit; the completion",
                        "record records why.",
                        _RULE,
                    ]
                ),
                file=sys.stderr,
            )
            return 0

    # No valid freeze and no signed skip: refuse, with an actionable message.
    reason = "no completion record found" if record is None else freeze_reason
    print(
        "start gate: REFUSED - run %r cannot start: %s.\n"
        "  Open one of the two doors before decomposition:\n"
        "    1. Freeze a contract (scripts/contract/freeze.py) so freeze_evidence\n"
        "       with a passing kill test is recorded, or\n"
        "    2. Record an operator_signoff skip in the completion record - a\n"
        "       capped skip that can never certify PASS (UNVERIFIED)." % (run_id, reason),
        file=sys.stderr,
    )
    return 1


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail-closed start gate for an acceptance-contract run."
    )
    parser.add_argument("run_id", help="run identifier (an issue-queue slug, or the caller's own)")
    parser.add_argument(
        "--contract-dir",
        default=None,
        help="directory holding <run-id>.completion.json (%s)" % HELP_DEFAULT,
    )
    parser.add_argument(
        "--approved-ref",
        default=None,
        help="git ref a drafted contract must be on to count as approved "
        "(default: origin/HEAD, the default branch)",
    )
    args = parser.parse_args(argv)
    return start_gate(args.run_id, resolve_contract_dir(args.contract_dir), args.approved_ref)


if __name__ == "__main__":
    sys.exit(main())
