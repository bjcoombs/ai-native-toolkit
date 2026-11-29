"""The marathon scripts run on the oldest `python3` the lead may have (issue #1765).

`references/ways-of-working.md` invokes `merge_gate.py` and `flow_metrics.py`
with a bare `python3`, which on some machines is 3.8. `from __future__ import
annotations` defers annotations only: a builtin or `collections.abc` generic
subscripted anywhere else (a module-level type alias, a `cast`, a default) is
evaluated at run time and raises `TypeError: 'type' object is not subscriptable`
before 3.9. The static test catches that on whatever interpreter CI has; the
live test runs `--help` under every older `python3.x` found on PATH. Below the
floor, the gate exits with one line naming the version it needs.
"""
import ast
import importlib.util
import shutil
import subprocess
from pathlib import Path
from typing import Any, Iterator, List, Set

import pytest

REPO = Path(__file__).resolve().parent.parent
SCRIPTS = sorted((REPO / "skills" / "marathon" / "scripts").glob("*.py"))
GATE = REPO / "skills" / "marathon" / "scripts" / "merge_gate.py"

BUILTIN_GENERICS = {"list", "dict", "set", "frozenset", "tuple", "type"}
ABC_GENERICS = {"Callable", "Sequence", "Mapping", "MutableMapping", "Iterable", "Iterator",
                "Collection", "Set", "MutableSequence", "Generator", "Awaitable"}


def _annotation_ids(tree: ast.AST) -> Set[int]:
    """ids of every node inside an annotation, which the future import never evaluates."""
    roots: List[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
            roots.append(node.returns)
        elif isinstance(node, ast.arg) and node.annotation:
            roots.append(node.annotation)
        elif isinstance(node, ast.AnnAssign):
            roots.append(node.annotation)
    return {id(n) for root in roots for n in ast.walk(root)}


def _runtime_generics(path: Path) -> Iterator[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    skip = _annotation_ids(tree)
    abc_names = {alias.asname or alias.name for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module == "collections.abc"
                 for alias in node.names if alias.name in ABC_GENERICS}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Subscript) or id(node) in skip:
            continue
        base = node.value
        if isinstance(base, ast.Name) and (base.id in BUILTIN_GENERICS or base.id in abc_names):
            yield f"{path.name}:{node.lineno} {base.id}[...]"


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_no_generic_is_subscripted_at_run_time(script: Path) -> None:
    found = list(_runtime_generics(script))
    assert not found, ("subscripted at run time, a TypeError before Python 3.9; "
                       f"use the typing alias (typing.List, typing.Callable): {found}")


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_parses_as_python_3_8(script: Path) -> None:
    ast.parse(script.read_text(encoding="utf-8"), feature_version=(3, 8))


OLDER = [name for name in ("python3.8", "python3.9", "python3.10") if shutil.which(name)]


@pytest.mark.skipif(not OLDER, reason="no python3.8-3.10 on PATH")
@pytest.mark.parametrize("script", SCRIPTS, ids=lambda p: p.name)
def test_help_runs_on_each_older_python_on_path(script: Path) -> None:
    for name in OLDER:
        proc = subprocess.run([name, str(script), "--help"], capture_output=True,
                              encoding="utf-8", errors="replace", check=False)
        assert proc.returncode == 0, f"{name}: {proc.stderr.strip().splitlines()[-1:]}"


def _gate() -> Any:
    spec = importlib.util.spec_from_file_location("merge_gate_floor", GATE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_an_interpreter_below_the_floor_gets_one_line_naming_the_version() -> None:
    message = _gate().python_floor_message((3, 7, 9))
    assert message == "merge_gate.py needs Python 3.8 or newer; this python3 is 3.7"
    assert "\n" not in message


def test_the_floor_is_silent_on_a_supported_interpreter() -> None:
    gate = _gate()
    assert gate.python_floor_message((3, 8, 0)) is None
    assert gate.python_floor_message((3, 13, 1)) is None


def test_main_exits_with_the_floor_line_before_parsing(monkeypatch: pytest.MonkeyPatch,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    gate = _gate()
    monkeypatch.setattr(gate.sys, "version_info", (3, 7, 0))
    assert gate.main(["7", "--no-closes", "--no-review-check"]) == 1
    assert capsys.readouterr().out.strip() == "merge_gate.py needs Python 3.8 or newer; this python3 is 3.7"
