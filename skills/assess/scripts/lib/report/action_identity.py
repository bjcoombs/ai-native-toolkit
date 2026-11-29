"""Which entry of the previous ``actions.json`` an action is, for status carry-forward.

``assess_finalize.py`` keeps ``status``, ``claimed_by`` and ``completed_sha`` across runs.
``read_prior_action_status(assess_dir)`` indexes the previous contract's entries by identity (a
blocker action's gate and condition, else the finding plus its files) and by directive text, and
``match_prior_action(prior, action)`` returns the entry an action matches, ``{}`` for none.
``action_paths(entry)`` is the files an action names, read by ``action_scope`` too.
Moved from ``assess_finalize.py`` (#1746). Tests: ``tests/test_assess_finalize.py``
(``test_action_identity_*``) and ``tests/test_blocker_actions.py``.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from lib.report.reviewed_findings import action_entries

__all__ = ["action_paths", "match_prior_action", "read_prior_action_status"]

JsonDict = dict[str, Any]


def action_paths(entry: Mapping[str, Any]) -> frozenset[str]:
    """The files an action names, as a set.

    The ``files`` list is the source; a singular ``path`` is accepted as a
    fallback. A set, so order and a repeated entry make no difference. Empty
    when the entry names no file - which is what an action with no deterministic
    fields at all looks like, and what the refusal in ``match_prior_action``
    reads to tell "different work" from "nothing to compare".
    """
    files = entry.get("files")
    paths = (
        {f for f in files if isinstance(f, str) and f}
        if isinstance(files, list)
        else set()
    )
    if not paths:
        single = entry.get("path")
        if isinstance(single, str) and single:
            paths = {single}
    return frozenset(paths)


def _action_identity_key(entry: JsonDict) -> str | None:
    """The deterministic identity of an action: a blocker action's gate and condition, else its
    finding plus its paths.

    Rank reshuffles between runs and the directive text is written afresh by the
    model each run, but "the hidden_coupling between src/foo.go and src/bar.go"
    is the same piece of work under either. The paths come from the entry's
    ``files`` list, falling back to a singular ``path``; they are sorted, so a
    reordered list is still the same identity. ``None`` when the entry carries
    no finding or no path - a judgement-filled slot has no deterministic fields,
    and its text remains the only identity available.

    A blocker action (``blocker_gate``, stamped by ``blocker_actions.stamp_blockers``, #1746) is
    the same work while it holds one gate and condition: its text carries measured values, so it
    changes with every partial fix.
    """
    gate, condition = entry.get("blocker_gate"), entry.get("condition")
    if isinstance(gate, str) and gate and isinstance(condition, str) and condition:
        return "\x00".join(["blocker", gate, condition])
    finding = entry.get("finding")
    if not isinstance(finding, str) or not finding:
        return None
    paths = action_paths(entry)
    if not paths:
        return None
    return "\x00".join(["finding", finding, *sorted(paths)])


def _action_text_key(entry: JsonDict) -> str | None:
    """The fallback identity: the action directive text, as written.

    ``None`` for an empty directive: ``ACTION_REQUIRED_KEYS`` checks that the
    key is present, not that it says anything, and every empty string would
    otherwise index into one bucket.
    """
    text = entry.get("action")
    return "\x00".join(["action", text]) if isinstance(text, str) and text else None


def read_prior_action_status(assess_dir: Path) -> dict[str, list[JsonDict]]:
    """Prior actions indexed for status carry-forward, by identity and by text.

    Each prior entry is registered under every key it can be found by: its
    identity (a blocker action's gate and condition, else finding plus paths) when it has one,
    and always its ``action`` text. Registering both is what lets a contract written before identity keys
    existed - it carries no finding at all - still match on text on the first
    run after the upgrade, while a contract that does carry those fields matches
    on them even when the text was reworded. The two key spaces are prefixed, so
    a text can never collide with an identity.

    A key maps to a **list**, in the order the entries appear (the contract is
    written sorted by rank). Text keys genuinely collide: the core renders one
    canned directive per finding type, so two prior actions on different files
    routinely carry byte-identical text, and keeping only one of them would hide
    the other from carry-forward and leave which one survives to file order.

    Reads v1 and v2 contracts alike - a v1 entry simply carries no lifecycle
    fields, so a re-run over a v1 actions.json initialises every action to
    pending (backward compatible). A missing or unreadable prior contract yields
    no carry-forward, not an error.
    """
    path = assess_dir / "actions.json"
    if not path.exists():
        return {}
    try:
        prior = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    out: dict[str, list[JsonDict]] = {}
    for a in action_entries(prior, tag_completed=True):  # ``actions`` then ``completed``
        for key in (_action_identity_key(a), _action_text_key(a)):
            if key is not None:
                out.setdefault(key, []).append(a)
    return out


def match_prior_action(prior: dict[str, list[JsonDict]], action: JsonDict) -> JsonDict:
    """The prior entry for this action: identity first, then the text fallback.

    Identity wins because it survives a rewording. Text is tried second because
    a pre-change prior has no identity to match, and because an action with no
    finding has none either.

    A text hit is refused when the two entries share no file. The directive is
    not free text per file: the core renders one canned phrase per finding type
    (``FINDING_ACTIONS`` in ``lib/keyhole/keyhole_signals.py``) with the path in its own
    column, so two hotspots sharing a finding carry byte-identical directives.
    Without the refusal a newly flagged file would inherit the completed status
    of a different file that happened to share the phrase - the very false carry
    the identity key exists to prevent.

    A blocker action never takes the entry of another gate's blocker action by text: two gates can
    block on one condition with one text (#1746).

    The test is disjointness, not inequality. ``files`` is transcribed by the
    model, so the same piece of work can gain or lose a path between runs - a
    coupling action that named two files and now names three is still that
    action, and refusing it would reset completed work, which is the defect this
    change exists to remove. One file in common is enough to call it the same
    work; none at all is what says otherwise.

    The refusal reads the paths, not the identity keys, so it holds on both
    sides even where no identity exists: ``finding`` is recommended and not
    required, so either entry may name files while carrying no finding. An entry
    naming no file at all is not evidence of different work - it is the shape a
    pre-change contract and a judgement slot both have - so the text match
    stands whenever either side has nothing to compare.

    Where several prior entries share a directive, the one sharing a file wins
    outright; an entry with nothing to compare is taken only if no candidate
    shares a file, and the earliest such entry is taken, so the result follows
    the contract's rank order rather than its file order.
    """
    identity = _action_identity_key(action)
    if identity is not None and prior.get(identity):
        return prior[identity][0]
    text = _action_text_key(action)
    if text is None:
        return {}
    new_paths = action_paths(action)
    nothing_to_compare: JsonDict = {}
    gate = action.get("blocker_gate")
    for candidate in prior.get(text, []):
        if gate and candidate.get("blocker_gate") not in (None, gate):
            continue  # another gate's blocker action that shares the condition's text
        prior_paths = action_paths(candidate)
        if new_paths and prior_paths:
            if not new_paths.isdisjoint(prior_paths):
                return candidate
        elif not nothing_to_compare:
            nothing_to_compare = candidate
    return nothing_to_compare
