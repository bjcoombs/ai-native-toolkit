"""Read whether a job-level ``if:`` lets only trusted authors start an agent job (#1753).

``trusted_author_guard(expr)`` is true when the expression, read literally, holds only when the
event's ``author_association`` is ``OWNER``, ``MEMBER`` or ``COLLABORATOR``:

- a leaf ``contains(fromJSON('[...]'), github.event.<...>.author_association)`` whose JSON list
  is non-empty and names only those three, or ``github.event.<...>.author_association ==
  '<one of them>'`` (either side);
- ``a || b`` is guarded when every disjunct is; ``a && b`` when any conjunct is; parentheses,
  a ``${{ }}`` wrapper and YAML quotes around the whole value are read through.

Anything else reads unguarded: a negation, ``!=``, a list from a variable, a block scalar, any
other expression. The guard changes the hazard's wording only: ``agent_job_write_access`` still
counts the job (maintainer decision on #1753). ``lib.agents.agent_job_scope`` stores it as each
agent job's ``trusted_author_guard``. Pure stdlib. Tests: ``tests/test_agent_job_guard.py``.
"""
from __future__ import annotations

import json
import re

__all__ = ["TRUSTED", "trusted_author_guard"]

TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
_ASSOC = r"github\.event(?:\.[A-Za-z_]+)+\.author_association"
_ALLOW_LIST = re.compile(r"contains\(\s*fromjson\(\s*'(\[[^']*\])'\s*\)\s*,\s*" + _ASSOC + r"\s*\)",
                         re.IGNORECASE)
_EQUALS = re.compile(rf"(?:{_ASSOC}\s*==\s*'(\w+)'|'(\w+)'\s*==\s*{_ASSOC})")
_WRAPPER = re.compile(r"\$\{\{(.*)\}\}", re.DOTALL)


def _split(expr: str, op: str) -> list[str]:
    """``expr`` split on ``op`` outside quotes and parentheses."""
    parts, depth, quoted, start, i = [], 0, False, 0, 0
    while i < len(expr):
        ch = expr[i]
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch == "(":
            depth += 1
        elif not quoted and ch == ")":
            depth -= 1
        elif not quoted and depth == 0 and expr.startswith(op, i):
            parts.append(expr[start:i])
            start = i = i + len(op)
            continue
        i += 1
    parts.append(expr[start:])
    return [p.strip() for p in parts]


def _wrapped(expr: str) -> bool:
    """Whether one pair of parentheses encloses the whole of ``expr``."""
    if not (expr.startswith("(") and expr.endswith(")")):
        return False
    depth, quoted = 0, False
    for i, ch in enumerate(expr):
        if ch == "'":
            quoted = not quoted
        elif not quoted and ch in "()":
            depth += 1 if ch == "(" else -1
            if depth == 0 and i < len(expr) - 1:
                return False
    return True


def _leaf(expr: str) -> bool:
    allow = _ALLOW_LIST.fullmatch(expr)
    if allow:
        try:
            names = json.loads(allow.group(1))
        except ValueError:
            return False
        return (isinstance(names, list) and bool(names)
                and all(isinstance(n, str) and n.upper() in TRUSTED for n in names))
    equals = _EQUALS.fullmatch(expr)
    return equals is not None and (equals.group(1) or equals.group(2) or "").upper() in TRUSTED


def _guarded(expr: str) -> bool:
    expr = expr.strip()
    if not expr:
        return False
    either = _split(expr, "||")
    if len(either) > 1:
        return all(_guarded(e) for e in either)
    both = _split(expr, "&&")
    if len(both) > 1:
        return any(_guarded(b) for b in both)
    if _wrapped(expr):
        return _guarded(expr[1:-1])
    return _leaf(expr)


def trusted_author_guard(expr: str) -> bool:
    """Whether the job-level ``if:`` value ``expr`` admits only trusted authors (module doc)."""
    value = expr.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = (value[1:-1].replace("''", "'") if value[0] == "'"
                 else value[1:-1].replace('\\"', '"'))
    wrapper = _WRAPPER.fullmatch(value.strip())
    return _guarded(wrapper.group(1) if wrapper else value)
