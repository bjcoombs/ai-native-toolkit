"""Read whether a job-level ``if:`` lets only trusted authors start an agent job (#1753).

``trusted_author_guard(expr, events)`` is true when the expression, read literally, holds only
when the ``author_association`` of the person who started the event is ``OWNER``, ``MEMBER`` or
``COLLABORATOR``:

- a leaf ``contains(fromJSON('[...]'), github.event.<object>.author_association)`` whose JSON
  list is non-empty and names only those three, or ``github.event.<object>.author_association
  == '<one of them>'`` (either side);
- ``<object>`` must belong to the person who started the event on every one of the workflow's
  ``events`` that carries it (``actor_objects``): ``comment`` on the comment events, ``review``
  on ``pull_request_review``, ``issue`` on ``issues``, ``pull_request`` on the pull request
  events, ``discussion`` on ``discussion``. ``github.event.issue.author_association`` on an
  ``issue_comment`` job names the issue's author, not the commenter, so it reads unguarded. An
  event that carries none of these objects leaves the expression null and the job skipped.
  ``events`` None (an ``on:`` that could not be read) or naming ``workflow_call`` (where
  ``github.event`` is whatever a caller's payload is) reads unguarded; a job read through a
  local caller is read against the caller's events instead (``lib.agents.agent_job_scope``);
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
from collections.abc import Iterable

__all__ = ["TRUSTED", "actor_objects", "trusted_author_guard"]

TRUSTED = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})
# The payload objects with an author_association on each event; the first is the event's starter.
_PAYLOAD: dict[str, tuple[str, ...]] = {
    "issue_comment": ("comment", "issue"),
    "pull_request_review_comment": ("comment", "pull_request"),
    "discussion_comment": ("comment", "discussion"),
    "commit_comment": ("comment",),
    "pull_request_review": ("review", "pull_request"),
    "issues": ("issue",),
    "pull_request": ("pull_request",),
    "pull_request_target": ("pull_request",),
    "discussion": ("discussion",),
}
_ALLOW_LIST = re.compile(r"contains\(\s*fromjson\(\s*'(\[[^']*\])'\s*\)\s*,\s*"
                         r"github\.event\.(\w+)\.author_association\s*\)", re.IGNORECASE)
_EQUALS = re.compile(r"(?:github\.event\.(\w+)\.author_association\s*==\s*'(\w+)'"
                     r"|'(\w+)'\s*==\s*github\.event\.(\w+)\.author_association)", re.IGNORECASE)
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


def actor_objects(events: Iterable[str]) -> frozenset[str]:
    """The payload objects whose ``author_association`` is the starter's on every event of
    ``events`` that carries them (module doc)."""
    names = list(events)
    if "workflow_call" in names:  # github.event is then any caller's payload
        return frozenset()
    carried = {o for e in names for o in _PAYLOAD.get(e, ())}
    return frozenset(o for o in carried
                     if all(_PAYLOAD[e][0] == o for e in names if o in _PAYLOAD.get(e, ())))


def _leaf(expr: str, actors: frozenset[str]) -> bool:
    allow = _ALLOW_LIST.fullmatch(expr)
    if allow:
        try:
            names = json.loads(allow.group(1))
        except ValueError:
            return False
        return (allow.group(2).lower() in actors and isinstance(names, list) and bool(names)
                and all(isinstance(n, str) and n.upper() in TRUSTED for n in names))
    equals = _EQUALS.fullmatch(expr)
    if equals is None:
        return False
    obj, value = (equals.group(1), equals.group(2)) if equals.group(1) else (equals.group(4), equals.group(3))
    return obj.lower() in actors and value.upper() in TRUSTED


def _guarded(expr: str, actors: frozenset[str]) -> bool:
    expr = expr.strip()
    if not expr:
        return False
    either = _split(expr, "||")
    if len(either) > 1:
        return all(_guarded(e, actors) for e in either)
    both = _split(expr, "&&")
    if len(both) > 1:
        return any(_guarded(b, actors) for b in both)
    if _wrapped(expr):
        return _guarded(expr[1:-1], actors)
    return _leaf(expr, actors)


def trusted_author_guard(expr: str, events: Iterable[str] | None) -> bool:
    """Whether the job-level ``if:`` value ``expr`` admits only trusted starters of the
    workflow's ``events`` (module doc)."""
    if events is None:
        return False
    actors = actor_objects(events)
    value = expr.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        value = (value[1:-1].replace("''", "'") if value[0] == "'"
                 else value[1:-1].replace('\\"', '"'))
    wrapper = _WRAPPER.fullmatch(value.strip())
    return _guarded(wrapper.group(1) if wrapper else value, actors)
