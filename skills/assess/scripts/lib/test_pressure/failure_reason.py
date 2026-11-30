"""The stored reason for a mutation run that yielded no mutant records.

A tool that exits non-zero without mutants leaves its reason in
run-context.json: the most telling line of its output (``_tool_error_line``),
and on the mutmut 3 path the first failure behind mutmut's own stop message
(``_likely_cause``): the first unresolved import, else pytest's first failing
test. pytest cuts a short-summary line to the terminal width, ending it
``...`` (``FAILED <id> - Attribute...``), so the cause is then the full
``E   <Type>: <message>`` line from that test's own traceback section that
starts with the cut text, and the test id follows it in brackets (issue
#1763). With no non-empty cut text, or no such line in the test's section,
the summary line stands as printed rather than naming another failure's
exception. Paths are cut per part (``reason_paths.cut_prefix``), then the
detail is held to ``_MAX_REASON_DETAIL`` characters, the exception first and
the test id shortened with ``...`` to what is left.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .reason_paths import cut_prefix as _cut_prefix

# Python's warnings module prints "<file>:<line>: UserWarning: <text>" and then
# the source line that raised it; neither is the reason a run failed. Anchored
# to that format, so a traceback ending in a raised Warning (a suite run with
# filterwarnings = error) still yields its last line.
_WARNING_LINE_RE = re.compile(r"^\S+:\d+: \w*Warning: |^warnings\.warn\(")

_MAX_REASON_DETAIL = 300        # chars of tool error kept in a stored reason

# The first line naming why a suite failed: an import that did not resolve (a
# test dependency missing from the environment mutmut ran in), else pytest's
# short-summary line for the first failing or erroring test.
_IMPORT_ERROR_RE = re.compile(r"^(?:E\s+)?((?:ModuleNotFoundError|ImportError): .+)$")
_PYTEST_FAILURE_RE = re.compile(r"^((?:FAILED|ERROR) \S.*)$")
# A summary line pytest cut short: status, test id, and non-empty cut text.
_CUT_SUMMARY_RE = re.compile(r"^(FAILED|ERROR) (.+?) - (\S.*)\.\.\.$")
_EXCEPTION_LINE_RE = re.compile(r"^E\s+([A-Za-z_][\w.]*: .*)$")
# A section header: ``____ test_x ____``, ``____ ERROR at setup of test_x ____``;
# not the ``_ _ _ _`` separator pytest prints between frames of one traceback.
_SECTION_RE = re.compile(r"^_+ (?![_ ]+$)(.+?) _+$")


def _tool_error_line(proc: subprocess.CompletedProcess[str]) -> str:
    """The most telling line of a failed tool run: the last non-blank stderr
    line that is not a Python warning (a traceback ends with the exception),
    else the last of stdout. mutmut 3 prints its own stop messages ("failed to
    collect stats", a test/mutant key mismatch) on stdout, behind any
    deprecation warning on stderr."""
    for stream in (proc.stderr, proc.stdout):
        lines = [ln.strip() for ln in (stream or "").splitlines()
                 if ln.strip() and not _WARNING_LINE_RE.search(ln.strip())]
        if lines:
            return lines[-1]
    return ""


def _likely_cause(proc: subprocess.CompletedProcess[str]) -> tuple[str, str]:
    """``(cause, where)``: the first unresolved import, else the first failing
    test pytest summarised; ``where`` is the test id only when the cause was
    recovered from a cut summary line. mutmut's own stop message ("failed to
    collect stats") says the baseline run failed, not why."""
    lines = [ln.strip() for stream in (proc.stdout, proc.stderr)
             for ln in (stream or "").splitlines()]
    for ln in lines:
        m = _IMPORT_ERROR_RE.match(ln)
        if m:
            return m.group(1), ""
    for ln in lines:
        m = _PYTEST_FAILURE_RE.match(ln)
        if m:
            return _recover_cut_summary(m.group(1), lines)
    return "", ""


def _owns_section(header: str, status: str, test_id: str) -> bool:
    """Whether a section header is the traceback of ``status test_id``:
    ``test_x`` or ``TestC.test_x`` for FAILED, ``ERROR at setup of test_x``
    or ``ERROR collecting <path>`` for ERROR."""
    name = test_id.rsplit("::", 1)[-1]
    if header.startswith("ERROR ") != (status == "ERROR"):
        return False
    return header == name or header.endswith(("." + name, " " + name))


def _recover_cut_summary(summary: str, lines: list[str]) -> tuple[str, str]:
    cut = _CUT_SUMMARY_RE.match(summary)
    if not cut:
        return summary, ""
    status, test_id, prefix = cut.groups()
    inside, found = False, ""
    for ln in lines:
        header = _SECTION_RE.match(ln)
        if header:
            if found:
                break
            inside = _owns_section(header.group(1), status, test_id)
            continue
        if ln.startswith("="):
            if found:
                break
            inside = False
            continue
        e = _EXCEPTION_LINE_RE.match(ln) if inside else None
        if e and e.group(1).startswith(prefix):
            found = e.group(1)  # a chain prints innermost first; keep the last
    return (found, f"{status} {test_id}") if found else (summary, "")


def _no_records_reason(tool: str, proc: subprocess.CompletedProcess[str],
                       scratch: Path | None = None,
                       labels: dict[Path, str] | None = None) -> str:
    """``scratch`` is the directory the tool ran in when that was a temporary
    copy: its prefix is cut from the detail, leaving repo-relative paths, since
    the reason is stored in run-context.json and the directory is gone.
    ``labels`` names other directories the output may cite (the scratch
    environment, the assessed package and its venv, the home directory that
    holds uv's cache and tool environments) by a stable label, so no
    home-directory path reaches the report; cut after ``scratch``, longest
    first. The detail is cut to ``_MAX_REASON_DETAIL`` after the paths, and a
    recovered exception takes that budget before its test id, which is
    shortened with ``...`` to what is left."""
    def scrub(text: str) -> str:
        if scratch is not None:
            text = _cut_prefix(text, scratch, None)
        for path, label in sorted((labels or {}).items(),
                                  key=lambda kv: len(str(kv[0])), reverse=True):
            text = _cut_prefix(text, path, label)
        return text

    reason = (f"no mutant records recovered from {tool} "
              f"output (exit code {proc.returncode})")
    if proc.returncode == 0:
        return reason
    detail = scrub(_tool_error_line(proc))
    cause, where = (scrub(part) for part in _likely_cause(proc))
    if cause and cause not in detail:
        detail = f"{detail}; first failure: {cause}" if detail else cause
        room = _MAX_REASON_DETAIL - len(detail) - len(" ()")
        if where and room >= len(where):
            detail = f"{detail} ({where})"
        elif where and room > len("..."):
            detail = f"{detail} ({where[:room - len('...')]}...)"
    detail = detail[:_MAX_REASON_DETAIL]
    return f"{reason}: {detail}" if detail else reason
