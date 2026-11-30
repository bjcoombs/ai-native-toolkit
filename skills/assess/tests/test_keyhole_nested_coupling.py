"""Nested hidden_coupling directories report once, at the deepest level (#1756).

A pair that crosses ``pkg/core/auth`` and reaches outside ``pkg`` crosses
``pkg/core`` and ``pkg`` too, so all three bleed through one seam. An ancestor
finding is dropped when every crossing pair it has is also a crossing pair of
one flagged descendant; the deepest directory carries the finding. Both stay
when their pairs differ. The fixtures are invented histories.
"""
from __future__ import annotations

from pathlib import Path

import lib.keyhole.keyhole_signals as ks
from lib.keyhole.coupling_nesting import explained_ancestors

_MODULAR = {"available": True, "modularity_q": 0.9, "front_door_ratio": 0.9}


def _history(spec: list[tuple[list[str], int]]) -> list[set[Path]]:
    return [{Path(f) for f in files} for files, repeats in spec for _ in range(repeats)]


def _hidden(block: dict) -> list[str]:
    return sorted(h["path"] for h in block["hidden_coupling_findings"])


def _pair(a: str, b: str) -> dict:
    return {"file_a": a, "file_b": b, "co_change_count": 5, "support_pct": 50.0}


def test_a_nested_chain_on_one_pair_reports_once_beside_a_sibling() -> None:
    """The issue's fixture: the chain gives one finding and `tools` its own."""
    # Root-level partners sit in no directory, so only the chain and tools bleed.
    commit_sets = _history(
        [(["pkg/core/auth/a.py", "setup.py"], 6), (["tools/t.py", "conftest.py"], 5)]
    )
    block = ks.build_behaviour_block(Path("/nonexistent"), commit_sets, _MODULAR)
    assert _hidden(block) == ["pkg/core/auth", "tools"]
    disagreement = sorted(
        (d["path"], d["finding"]) for d in block["static_history_disagreement"]
    )
    assert disagreement == [
        ("pkg/core/auth", "hidden_coupling"),
        ("tools", "hidden_coupling"),
    ]
    # The per-directory figures stay for every level of the chain.
    assert {"pkg", "pkg/core", "pkg/core/auth", "tools"} <= set(block["containment_by_dir"])


def test_an_ancestor_with_a_crossing_of_its_own_stays() -> None:
    """`pkg` also bleeds through `pkg/b.py`, which no descendant explains, so
    it keeps its finding; `pkg/core` has only the auth pair and folds away."""
    commit_sets = _history(
        [(["pkg/core/auth/a.py", "setup.py"], 6), (["pkg/b.py", "conftest.py"], 5)]
    )
    block = ks.build_behaviour_block(Path("/nonexistent"), commit_sets, _MODULAR)
    assert _hidden(block) == ["pkg", "pkg/core/auth"]


def test_an_ancestor_spanning_two_children_stays() -> None:
    """Each child explains half of the parent's pairs, neither explains all."""
    findings = [{"path": "src"}, {"path": "src/app"}, {"path": "src/app2"}]
    pairs = [_pair("ext.py", "src/app/a.py"), _pair("ext.py", "src/app2/x.py")]
    assert explained_ancestors(findings, pairs) == set()


def test_an_ancestor_with_no_crossing_pair_is_not_explained() -> None:
    """No recorded pair is no evidence of a shared seam, so the parent stays."""
    findings = [{"path": "pkg"}, {"path": "pkg/core"}]
    assert explained_ancestors(findings, []) == set()


def test_a_pair_inside_the_parent_does_not_count_against_it() -> None:
    """`pkg/core/a.py` with `pkg/b.py` crosses `pkg/core` but sits inside `pkg`;
    it is not one of `pkg`'s crossing pairs, so `pkg/core` still explains `pkg`."""
    findings = [{"path": "pkg"}, {"path": "pkg/core"}]
    pairs = [_pair("pkg/core/a.py", "setup.py"), _pair("pkg/b.py", "pkg/core/a.py")]
    assert explained_ancestors(findings, pairs) == {"pkg"}


def test_a_name_prefix_is_not_a_descendant() -> None:
    """`src/app2` begins with the characters of `src/app` but is not inside it."""
    findings = [{"path": "src/app"}, {"path": "src/app2"}]
    pairs = [_pair("src/app/a.py", "src/app2/x.py")]
    assert explained_ancestors(findings, pairs) == set()


def test_bleeding_module_rows_are_unchanged() -> None:
    """A nested chain with no static evidence stays as bleeding_module rows."""
    commit_sets = _history([(["notes/a/b/x.md", "setup.py"], 6)])
    block = ks.build_behaviour_block(Path("/nonexistent"), commit_sets, _MODULAR)
    rows = sorted(
        (d["path"], d["finding"]) for d in block["static_history_disagreement"]
    )
    assert rows == [
        ("notes", "bleeding_module"),
        ("notes/a", "bleeding_module"),
        ("notes/a/b", "bleeding_module"),
    ]
    assert block["hidden_coupling_findings"] == []
