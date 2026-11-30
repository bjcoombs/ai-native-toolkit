"""The per-call cap on a git, gh or glab subprocess, and the switch that lifts it (#1729).

``call_timeout(seconds)`` gives the cap a call passes to ``subprocess.run``: ``seconds``,
or None (no cap) while ``ASSESS_NO_CALL_TIMEOUT=1`` is set. The switch is inherited by
child processes, so it reaches the scan and platform children ``fleet.py`` spawns.

The cap turns a hung call into an unavailable reading. On a loaded machine it can also
turn a slow answer into one: ``gh_cli.git_remote_url`` reads ``no_remote``, ``_run_gh``
reads ``gh_timeout`` and ``secrets_guard._on_github`` reads "not on GitHub". A run that is
already bounded from outside (``fleet --timeout`` and ``--platform-timeout`` bound each
child) can lift the per-call caps so the answer depends only on what the call returns.
The fleet platform tests set it for that reason.

Callers: ``lib.hosting.platform_cli`` (every gh and glab call), ``lib.hosting.gh_cli``
(the git remote read) and ``lib.secrets_guard`` (its git remote read). Pure stdlib; it
imports no platform client, so an offline scan may use it.
"""
from __future__ import annotations

import os

NO_CALL_TIMEOUT_ENV = "ASSESS_NO_CALL_TIMEOUT"


def call_timeout(seconds: float) -> float | None:
    """``seconds``, or None while ``NO_CALL_TIMEOUT_ENV`` is ``"1"``."""
    return None if os.environ.get(NO_CALL_TIMEOUT_ENV) == "1" else seconds
