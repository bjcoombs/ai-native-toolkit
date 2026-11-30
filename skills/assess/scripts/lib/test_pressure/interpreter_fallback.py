"""One retry of the uv runner when uv cannot obtain the pinned interpreter.

A package's ``.python-version`` can name a Python the installed ``uv``
cannot fetch (``uv`` 0.5.9 with a 3.14 pin prints ``error: No interpreter
found for Python 3.14 in managed installations or search path``) while its
``requires-python`` allows one already installed. On that failure, and only
that one, the pass asks ``uv python find`` for an installed interpreter
inside ``requires-python`` (any installed one when the package sets none),
with downloads off (``UV_PYTHON_DOWNLOADS=never``) and from the scratch
directory so no ``.python-version`` there steers it. Found, the run is
repeated once with ``--python <path>`` inside what remains of the
mutation budget (``[mutation] budget_seconds``, ``budget``), and the group records the version it ran under
as ``interpreter``, since results may differ from the pinned version. Not
found, a note for the stored reason names the pin (the nearest
``.python-version`` from the package up to the repository root) and the fix:
update uv, or install that version. With no budget left there is no search
and no note, so the reason never claims a search that did not run. A probe
that cannot read the version leaves ``interpreter`` unset; the retry still
runs. Only the wording above was observed; the match is uv's own ``error: No
interpreter found for Python <digit>...`` line on stderr, so a newer uv that
words the failure differently gets no retry (issue #1761).
"""
from __future__ import annotations

import os
import re
import subprocess
import time
import tomllib
from collections.abc import Callable
from pathlib import Path

from lib.run_context_types import MutationGroupRecord

from .common import _read

# uv's own error line on stderr, not the phrase anywhere in a suite's output.
_MISSING_RE = re.compile(r"^error: No interpreter found for Python (\d[\w.+-]*)", re.M)
_FIND_TIMEOUT = 15.0
_VERSION_PROBE = "import sys; print('%d.%d.%d' % sys.version_info[:3])"

Rerun = Callable[[tuple[str, ...], float], "subprocess.CompletedProcess[str]"]


def missing_interpreter(proc: subprocess.CompletedProcess[str]) -> str | None:
    """The Python version uv said it could not find on its own ``error:``
    line in stderr, or None."""
    m = _MISSING_RE.search(proc.stderr or "")
    return m.group(1) if m else None


def requires_python(pkg_on_disk: Path) -> str | None:
    """``[project] requires-python`` from the package's pyproject.toml."""
    try:
        project = tomllib.loads(_read(pkg_on_disk / "pyproject.toml")).get("project")
    except tomllib.TOMLDecodeError:
        return None
    spec = project.get("requires-python") if isinstance(project, dict) else None
    return spec.strip() if isinstance(spec, str) and spec.strip() else None


def _pin_file(pkg_on_disk: Path, repo_root: Path) -> str | None:
    """Repo-relative path of the nearest ``.python-version`` at or above the
    package, up to the repository root."""
    d = pkg_on_disk
    while True:
        if (d / ".python-version").is_file():
            return (d / ".python-version").relative_to(repo_root).as_posix()
        if d == repo_root or d.parent == d:
            return None
        d = d.parent


def _run(cmd: list[str], cwd: Path, deadline: float,
         env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str] | None:
    remaining = min(_FIND_TIMEOUT, deadline - time.monotonic())
    if remaining <= 0:
        return None
    try:
        return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace",
                              timeout=remaining, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return None


def _find_installed(uv: str, spec: str | None, scratch: Path,
                    deadline: float) -> str | None:
    env = {k: v for k, v in os.environ.items()
           if k not in ("VIRTUAL_ENV", "UV_PYTHON", "UV_PROJECT_ENVIRONMENT")}
    env["UV_PYTHON_DOWNLOADS"] = "never"
    proc = _run([uv, "python", "find", *([spec] if spec else [])], scratch, deadline, env)
    if proc is None or proc.returncode != 0:
        return None
    lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip()]
    return lines[-1] if lines else None


def _version(python: str, scratch: Path, deadline: float) -> str | None:
    """The interpreter's ``X.Y.Z``, or None when the probe cannot read it."""
    proc = _run([python, "-c", _VERSION_PROBE], scratch, deadline)
    out = (proc.stdout or "").strip() if proc is not None and proc.returncode == 0 else ""
    return out if re.fullmatch(r"\d+\.\d+\.\d+", out) else None


def retry_on_missing_interpreter(
        proc: subprocess.CompletedProcess[str], invocation: tuple[str, ...],
        rerun: Rerun, *, scratch: Path, pkg_on_disk: Path, repo_root: Path,
        deadline: float, record: MutationGroupRecord,
) -> tuple[subprocess.CompletedProcess[str], str]:
    """``(proc, note)``: the retried run when uv lacked the pinned interpreter
    and an installed one satisfies the package (``record`` then gains
    ``interpreter``), else ``proc`` unchanged; ``note`` is the reason text to
    append when the search ran and found none. ``invocation`` is the uv
    runner's ``(uv, "run", ...)``; ``rerun`` runs an invocation with a
    timeout."""
    pinned = missing_interpreter(proc) if proc.returncode != 0 else None
    if pinned is None or deadline - time.monotonic() <= 0:
        return proc, ""
    spec = requires_python(pkg_on_disk)
    python = _find_installed(invocation[0], spec, scratch, deadline)
    if python is None:
        if deadline - time.monotonic() <= 0:
            return proc, ""
        pin = _pin_file(pkg_on_disk, repo_root)
        where = f", pinned in {pin}," if pin else ""
        allowed = f"satisfies requires-python {spec}" if spec else "was found"
        return proc, (f"uv could not obtain Python {pinned}{where} and no installed "
                      f"interpreter {allowed}: update uv, or install Python {pinned}")
    version = _version(python, scratch, deadline)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        return proc, ""
    if version is not None:
        record["interpreter"] = version
    return rerun((invocation[0], invocation[1], "--python", python, *invocation[2:]),
                 remaining), ""
