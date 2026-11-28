"""Symlink tests skip by capability, not by platform (#1650, part of #1487).

One probe per session makes a file link and a directory link in a temporary
directory. Where it fails, as on a Windows account without the symlink
privilege, every test that makes a link skips with the probe's reason. Where it
succeeds, on any platform, the tests run: ``windows-latest`` runners can make
links, so they run there too. In this repository's own CI a failed probe fails
the session instead, so a broken probe can never skip them silently.

A test that makes a link carries ``@pytest.mark.needs_symlink``; a helper or
fixture that makes one calls ``skip_without_symlinks()`` first. The lint at the
end of this module fails on a link made with neither.
"""
from __future__ import annotations

import ast
import inspect
import os
from pathlib import Path

import pytest
from assess_test_support import (
    SYMLINK_MARKER,
    TOOLKIT_REPOSITORY,
    WINDOWS_SKIP_MARKERS,
    gate_symlink_tests,
    probe_symlinks,
    skip_without_symlinks,
    symlink_probe_error,
    symlink_verdict,
)

TESTS = Path(__file__).resolve().parent
SUPPORT = TESTS / "assess_test_support.py"


# --- the probe ---------------------------------------------------------------------

def test_the_probe_reads_no_error_where_links_can_be_made(tmp_path: Path) -> None:
    if symlink_probe_error() is not None:
        pytest.skip("this account cannot make a symlink")
    assert probe_symlinks(tmp_path) is None
    assert list(tmp_path.iterdir()) == [], "the probe leaves nothing behind"


@pytest.mark.parametrize("exc", [
    OSError(1314, "A required privilege is not held by the client"),
    NotImplementedError("symlinks are not supported"),
])
def test_the_probe_reads_the_failure_as_its_reason(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exc: Exception) -> None:
    def refuse(self: Path, target: object, target_is_directory: bool = False) -> None:
        raise exc
    monkeypatch.setattr(Path, "symlink_to", refuse)
    reason = probe_symlinks(tmp_path)
    assert reason is not None and type(exc).__name__ in reason
    assert str(tmp_path) not in reason, "the reason names no temporary path"


def test_the_session_probe_runs_once() -> None:
    assert symlink_probe_error() is symlink_probe_error()
    assert symlink_probe_error.cache_info().currsize == 1  # type: ignore[attr-defined]


# --- the verdict ---------------------------------------------------------------------

@pytest.mark.parametrize(("error", "github_repository", "verdict"), [
    (None, None, "run"),
    (None, TOOLKIT_REPOSITORY, "run"),
    ("OSError: no privilege", None, "skip"),
    ("OSError: no privilege", "someone/downstream-marketplace", "skip"),
    ("OSError: no privilege", TOOLKIT_REPOSITORY, "fail"),
    ("OSError: no privilege", TOOLKIT_REPOSITORY.upper(), "fail"),
])
def test_the_verdict_skips_without_links_and_fails_in_this_repositorys_ci(
        error: str | None, github_repository: str | None, verdict: str) -> None:
    assert symlink_verdict(error, github_repository) == verdict


class _Item:
    """The two ``pytest.Item`` methods the gate calls."""

    def __init__(self, marked: bool) -> None:
        self.marked = marked
        self.added: list[pytest.MarkDecorator] = []

    def get_closest_marker(self, name: str) -> object | None:
        return object() if self.marked and name == SYMLINK_MARKER else None

    def add_marker(self, marker: pytest.MarkDecorator) -> None:
        self.added.append(marker)


def test_the_gate_skips_only_marked_tests_with_the_probe_reason() -> None:
    marked, plain = _Item(True), _Item(False)
    gate_symlink_tests([marked, plain], probe_error="OSError: no privilege", github_repository=None)
    assert plain.added == []
    [skip] = marked.added
    assert skip.name == "skip"
    assert "OSError: no privilege" in skip.kwargs["reason"]


def test_the_gate_runs_marked_tests_where_links_can_be_made() -> None:
    """On any platform, Windows included: the probe decides, not ``sys.platform``."""
    marked = _Item(True)
    gate_symlink_tests([marked], probe_error=None, github_repository=None)
    assert marked.added == []


def test_the_gate_fails_the_session_in_this_repositorys_ci_without_links() -> None:
    marked = _Item(True)
    with pytest.raises(pytest.UsageError, match="symlink"):
        gate_symlink_tests([marked], probe_error="OSError: no privilege",
                           github_repository=TOOLKIT_REPOSITORY)
    assert marked.added == []


def test_the_gate_does_not_fail_a_session_with_no_marked_test() -> None:
    plain = _Item(False)
    gate_symlink_tests([plain], probe_error="OSError: no privilege", github_repository=TOOLKIT_REPOSITORY)
    assert plain.added == []


def test_the_symlink_skip_takes_no_platform_input() -> None:
    assert SYMLINK_MARKER not in WINDOWS_SKIP_MARKERS
    for func in (symlink_verdict, gate_symlink_tests, skip_without_symlinks, probe_symlinks):
        source = inspect.getsource(func)
        assert "sys.platform" not in source and "os.name" not in source, func.__name__


# --- the fixture-level form ------------------------------------------------------------

def test_the_fixture_form_skips_without_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    with pytest.raises(pytest.skip.Exception, match="no privilege"):
        skip_without_symlinks(probe_error="OSError: no privilege")


def test_the_fixture_form_fails_in_this_repositorys_ci_without_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_REPOSITORY", TOOLKIT_REPOSITORY)
    with pytest.raises(pytest.fail.Exception, match="symlink"):
        skip_without_symlinks(probe_error="OSError: no privilege")


def test_the_fixture_form_passes_where_links_can_be_made() -> None:
    skip_without_symlinks(probe_error=None)


def test_this_repositorys_ci_can_make_links() -> None:
    """The live probe: in this repository's CI the symlink tests run, never skip."""
    if os.environ.get("GITHUB_REPOSITORY", "").lower() != TOOLKIT_REPOSITORY:
        pytest.skip("not this repository's CI")
    assert symlink_probe_error() is None


# --- the lint: every link is made under the marker or the fixture form -------------------

GUARD_CALL = "skip_without_symlinks"


def _is_link_call(node: ast.AST) -> bool:
    """``<path>.symlink_to(...)`` or ``os.symlink(...)``."""
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
        return False
    func = node.func
    return func.attr == "symlink_to" or (
        func.attr == "symlink" and isinstance(func.value, ast.Name) and func.value.id == "os")


def _names_marker(node: ast.AST) -> bool:
    """Whether ``node`` holds ``pytest.mark.needs_symlink`` or ``mark.needs_symlink``."""
    return any(
        isinstance(sub, ast.Attribute) and sub.attr == SYMLINK_MARKER
        and ((isinstance(sub.value, ast.Attribute) and sub.value.attr == "mark")
             or (isinstance(sub.value, ast.Name) and sub.value.id == "mark"))
        for sub in ast.walk(node))


def _calls_guard(node: ast.AST) -> bool:
    return any(isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name) and sub.func.id == GUARD_CALL
               for sub in ast.walk(node))


def _module_marked(tree: ast.Module) -> bool:
    return any(isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "pytestmark"
                                                    for t in node.targets) and _names_marker(node.value)
               for node in tree.body)


def _unguarded_links(source: str) -> list[int]:
    """Lines of links made outside a ``needs_symlink`` test and a guarded helper."""
    tree = ast.parse(source)
    if _module_marked(tree):
        return []
    lines: list[int] = []

    def visit(node: ast.AST, guarded: bool) -> None:
        for child in ast.iter_child_nodes(node):
            inner = guarded
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                inner = guarded or any(_names_marker(d) for d in child.decorator_list) or (
                    not isinstance(child, ast.ClassDef) and _calls_guard(child))
            elif _is_link_call(child) and not guarded:
                lines.append(child.lineno)
            visit(child, inner)

    visit(tree, False)
    return sorted(lines)


@pytest.mark.parametrize(("source", "lines"), [
    ('def test_x(tmp_path):\n    (tmp_path / "a").symlink_to("b")\n', [2]),
    ('import os\ndef test_x(tmp_path):\n    os.symlink("b", tmp_path / "a")\n', [3]),
    ('import pytest\n@pytest.mark.needs_symlink\ndef test_x(tmp_path):\n    (tmp_path / "a").symlink_to("b")\n', []),
    ('from pytest import mark\n@mark.needs_symlink\ndef test_x(p):\n    p.symlink_to("b")\n', []),
    ('import pytest\n@pytest.mark.parametrize("c", [pytest.param(1, marks=pytest.mark.needs_symlink)])\n'
     'def test_x(p, c):\n    p.symlink_to("b")\n', []),
    ('import pytest\n@pytest.mark.needs_symlink\nclass TestX:\n    def test_x(self, p):\n        p.symlink_to("b")\n', []),
    ('import pytest\npytestmark = [pytest.mark.needs_symlink]\ndef test_x(p):\n    p.symlink_to("b")\n', []),
    ('def _helper(p):\n    skip_without_symlinks()\n    p.symlink_to("b")\n', []),
    ('import pytest\n@pytest.fixture\ndef world(p):\n    p.symlink_to("b")\n', [4]),
    ('import pytest\n@pytest.mark.needs_posix_perms\ndef test_x(p):\n    p.symlink_to("b")\n', [4]),
    ('def test_x(p):\n    p.hardlink_to("b")\n    p.readlink()\n', []),
])
def test_the_lint_sees_an_unguarded_link(source: str, lines: list[int]) -> None:
    assert _unguarded_links(source) == lines


def test_every_assess_test_that_makes_a_link_carries_the_marker() -> None:
    """A link made without the marker fails on an account that cannot make one,
    instead of skipping with the probe's reason (#1650)."""
    uses = [
        f"{path.relative_to(TESTS).as_posix()}:{line}"
        for path in sorted(TESTS.rglob("*.py"))
        if "fixtures" not in path.relative_to(TESTS).parts and path != SUPPORT
        for line in _unguarded_links(path.read_text(encoding="utf-8"))
    ]
    assert not uses, ("a test that makes a symlink needs @pytest.mark.needs_symlink, and a helper or "
                      "fixture that makes one calls skip_without_symlinks() (#1650): " + ", ".join(uses))
