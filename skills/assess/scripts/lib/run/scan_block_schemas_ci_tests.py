"""The published schema of the two ``ci_checks`` fields about test runs (issue #1775).

``lib.run.scan_block_schemas`` spreads ``CI_TEST_FIELDS`` into its ``ci_checks``
properties; split out for the file-size ratchet. Data only.
"""
from __future__ import annotations

from lib.run_context_types import JsonDict

CI_TEST_FIELDS: JsonDict = {
    "enforced_test_runs": {
        "type": ["boolean", "null"],
        "description": (
            "Layer 5 level 1 (#1775): true when a CI line runs tests that can fail their job on "
            "ordinary changes, null when none does but an unread command or one of the "
            "enforced_check_runs null cases may run them, else false. A linter or type checker "
            "alone reads false."),
    },
    "test_basis": {
        "enum": ["enforced_test", "included_jobs", "unknown_trigger", "check_may_pass",
                 "script_not_found", "check_target", "unread_ci_system", "external_ci",
                 "external_ci_marker", "not_enforced", "no_test_command", "no_ci"],
        "description": ("The reason for enforced_test_runs: as enforced_basis, with "
                        "enforced_test (true) and no_test_command (false)."),
    },
}
