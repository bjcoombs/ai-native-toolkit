"""Executable architecture contract for the /assess deterministic core.

`CLAUDE.md` states the layering: the deterministic core in
`skills/assess/scripts/lib/` does all the data work, and the orchestrator
scripts in `skills/assess/scripts/` (assess_core, assess_finalize, ...) call
into it and assemble `run-context.json`. Dependencies point **inward**: a lib
module may import other lib modules and third-party libraries, but it must never
import an orchestrator. That keeps the core independently testable and reusable -
the property the decomposition-parity test relies on.

This was a convention enforced only by review (the L4 "Partial" the tool's own
self-assessment flagged). This test makes it a contract: an `ast` scan over every
module in `lib/` asserts none imports an orchestrator. The forbidden set is
*derived* from disk - every `.py` directly under `scripts/` (not in `lib/`) - so
a newly added orchestrator is forbidden automatically, with no edit here.

Pure stdlib (`ast`, `pathlib`); no import side effects.
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

# tests/ -> assess/ ; the deterministic core and its orchestrators live under scripts/.
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
LIB_DIR = SCRIPTS_DIR / "lib"
ASSESS_DIR = SCRIPTS_DIR.parent

# #917 moved lib modules into subpackages; 5.0.0 removed the old-path alias shims and
# the two package ``__init__.py`` forwards (#1399). Every package ``__init__.py`` is
# empty: an eager import there would turn the lazy cycles between lib modules into
# import-time ones.
# Packages that predate #917, whose ``__init__.py`` is a documented facade that
# re-exports the package's names (and holds its module docstring, #981).
FACADE_PACKAGES = {"test_pressure"}
# The Python files that import the deterministic core as ``lib``: the orchestrators,
# the core itself, its tests and the /fleet scripts. Test fixtures build throwaway
# repositories with packages of their own, so they are not scanned.
LIB_IMPORTERS = (SCRIPTS_DIR, ASSESS_DIR / "tests", ASSESS_DIR.parent / "fleet" / "scripts")
# Calls whose first argument names a module path as a string: a patch target or a
# dynamic import, which an old path would otherwise reach without an import statement.
PATH_STRING_CALLS = {"setattr", "delattr", "patch", "import_module", "run_module"}
LIB_PATH = re.compile(r"lib(\.\w+)+")
# A ``scripts/lib/<path>.py`` run line in a skill or reference doc names a real file.
# The co-change experiment is a measured table of the paths at the commit it ran on.
DOC_RUN_LINE = re.compile(r"scripts/lib/[\w/]+\.py")
DATED_RECORDS = {"hotspot-cochange-experiment.md"}


def _orchestrator_modules() -> set[str]:
    """Importable module names of the orchestrator layer: every ``*.py`` directly
    under ``scripts/`` (excluding the ``lib/`` package). Hyphenated run-only
    scripts (``complexity-treemap.py``) are kept for completeness - their stems
    are not valid identifiers, so they can never appear as an import anyway."""
    return {p.stem for p in SCRIPTS_DIR.glob("*.py")}


def _lib_modules() -> list[Path]:
    """Every Python module in the deterministic core, recursively (includes the
    ``test_pressure/`` subpackage)."""
    return sorted(LIB_DIR.rglob("*.py"))


def _imported_names(tree: ast.AST) -> set[str]:
    """Collect the dotted module path of every ``import`` / ``from ... import``
    in a parsed module (absolute imports only; relative imports stay in-package
    by construction and cannot reach an orchestrator)."""
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            # level > 0 is a relative import (``from . import x``) - in-package,
            # never an orchestrator. Only absolute imports can cross the boundary.
            if node.level == 0 and node.module:
                names.add(node.module)
    return names


def _parse(path: Path) -> ast.Module:
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _sets_sys_modules(node: ast.AST) -> bool:
    """``sys.modules[__name__] = ...``: the alias an old-path shim was made of."""
    return isinstance(node, ast.Assign) and any(
        isinstance(t, ast.Subscript) and ast.unparse(t) == "sys.modules[__name__]"
        for t in node.targets
    )


def _package_init_problems(init: Path) -> list[str]:
    """A package ``__init__.py`` holds a docstring and nothing else."""
    package = init.parent.relative_to(LIB_DIR).as_posix()
    if package.split("/")[0] in FACADE_PACKAGES:
        return []
    tree = _parse(init)
    doc = ast.get_docstring(tree)
    body = [n for n in tree.body[1 if doc is not None else 0:]
            if ast.unparse(n) != "from __future__ import annotations"]
    rel = init.relative_to(LIB_DIR.parent).as_posix()
    return [f"{rel}: a package __init__.py holds no code"] if body else []


def _unresolved(dotted: str, names: tuple[str, ...] = ()) -> str | None:
    """Why ``lib.<...>`` does not name a real module, or None when it does. Each
    component walks into a package directory until one names a ``.py`` file; what
    follows a file is an attribute. ``names`` are the names a ``from`` import takes
    from ``dotted``: from a package (whose ``__init__.py`` is empty) each must be one
    of its modules or packages."""
    parts = dotted.split(".")
    if parts[0] != "lib":
        return None
    here = LIB_DIR
    for part in parts[1:]:
        if (here / part).is_dir():
            here = here / part
        elif (here / f"{part}.py").is_file():
            return None
        else:
            return f"{dotted}: no module {here.relative_to(LIB_DIR.parent).as_posix()}/{part}.py"
    init = here / "__init__.py"
    defined = {t.id for n in (_parse(init).body if init.is_file() else []) if isinstance(n, ast.Assign)
               for t in n.targets if isinstance(t, ast.Name)}
    missing = [n for n in names if n not in defined and not ((here / n).is_dir() or (here / f"{n}.py").is_file())]
    if missing and here.name not in FACADE_PACKAGES:
        return f"from {dotted} import {', '.join(missing)}: not a module of the package"
    return None


def _old_path_references(path: Path) -> list[str]:
    """Each ``lib`` module path in ``path`` that names no real module: an absolute
    import, or the string first argument of a patch or dynamic-import call."""
    repo = ASSESS_DIR.parent.parent
    rel = path.relative_to(repo).as_posix() if repo in path.parents else path.name
    problems = []
    for node in ast.walk(_parse(path)):
        why = None
        if isinstance(node, ast.Import):
            why = next((w for a in node.names if (w := _unresolved(a.name))), None)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            why = _unresolved(node.module, tuple(a.name for a in node.names))
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            first = node.args[0]
            if (name in PATH_STRING_CALLS and isinstance(first, ast.Constant)
                    and isinstance(first.value, str) and LIB_PATH.fullmatch(first.value)):
                why = _unresolved(first.value)
        elif isinstance(node, (ast.List, ast.Tuple)):
            # ``[python, "-m", "lib.<path>"]``: a module run in a child interpreter.
            values = [e.value if isinstance(e, ast.Constant) else None for e in node.elts]
            why = next((w for flag, arg in zip(values, values[1:])
                        if flag == "-m" and isinstance(arg, str) and LIB_PATH.fullmatch(arg)
                        and (w := _unresolved(arg))), None)
        if why:
            problems.append(f"{rel}:{getattr(node, 'lineno', 0)}: {why}")
    return problems


def _importer_files() -> list[Path]:
    fixtures = ASSESS_DIR / "tests" / "fixtures"
    return sorted(p for d in LIB_IMPORTERS for p in d.rglob("*.py")
                  if fixtures not in p.parents and ".venv" not in p.parts)


def test_fixture_paths_resolve() -> None:
    """Guard against a path bug making the boundary test vacuously pass."""
    orchestrators = _orchestrator_modules()
    libs = _lib_modules()
    assert LIB_DIR.is_dir(), f"lib package not found at {LIB_DIR}"
    assert "assess_core" in orchestrators, "expected assess_core.py among the orchestrators"
    assert libs, "expected at least one module in the deterministic core"


def test_core_does_not_import_orchestrators() -> None:
    """No `lib/` module may import an orchestrator script - dependencies point
    inward. A failure means the deterministic core grew an upward dependency."""
    orchestrators = _orchestrator_modules()
    violations: list[str] = []

    for module in _lib_modules():
        tree = ast.parse(module.read_text(encoding="utf-8"), filename=str(module))
        for imported in _imported_names(tree):
            # Match an orchestrator stem appearing as any dotted component, so
            # both ``import assess_core`` and ``import scripts.assess_core`` are
            # caught.
            hit = next((o for o in orchestrators if o in imported.split(".")), None)
            if hit:
                rel = module.relative_to(LIB_DIR.parent)
                violations.append(f"{rel} imports orchestrator '{hit}' (via '{imported}')")

    assert not violations, (
        "deterministic core must not import the orchestrator layer "
        "(dependencies point inward - see docs/contributing/assess-architecture.md):\n  "
        + "\n  ".join(violations)
    )


def test_every_lib_package_init_is_empty() -> None:
    """Every package ``__init__.py`` stays empty (#917), so no import edge, alias or
    lazy forward hides in one."""
    problems = [p for init in sorted(LIB_DIR.glob("*/**/__init__.py")) for p in _package_init_problems(init)]
    assert not problems, "lib subpackage rules (#917) broken:\n  " + "\n  ".join(problems)


def test_no_old_path_shim_or_import_comes_back() -> None:
    """5.0.0 removed the #917 old-path shims (#1399). None comes back: no lib module
    aliases itself through ``sys.modules``, no root module repeats the name of a
    subpackage module (the shape every shim had), and no import or patch string
    names a lib path that is not a real module."""
    shims = [p.relative_to(LIB_DIR).as_posix() for p in _lib_modules()
             if any(_sets_sys_modules(n) for n in ast.walk(_parse(p)))]
    moved = {p.name for p in LIB_DIR.glob("*/*.py") if p.name != "__init__.py"}
    twins = sorted(p.name for p in LIB_DIR.glob("*.py") if p.name in moved)
    assert (shims, twins) == ([], [])
    files = _importer_files()
    assert len(files) > 300, "the scan must reach the core, its tests and the fleet scripts"
    problems = [p for f in files for p in _old_path_references(f)]
    assert not problems, "imports of lib paths that are not modules:\n  " + "\n  ".join(problems)


def test_every_lib_run_line_in_a_skill_doc_names_a_real_file() -> None:
    """An agent runs ``scripts/lib/<path>.py`` as a skill doc tells it, so a run line
    left on a removed path fails only at run time. Each one names a file on disk."""
    skills = ASSESS_DIR.parent
    docs = sorted([*skills.glob("*/SKILL.md"), *skills.glob("*/references/*.md")])
    lines = [(d, m) for d in docs if d.name not in DATED_RECORDS
             for m in DOC_RUN_LINE.findall(d.read_text(encoding="utf-8"))]
    assert lines, "expected a scripts/lib run line in a skill doc"
    # A SKILL.md sits in its skill dir and a reference one level below; /assess's
    # tree is the fallback for a doc that runs an /assess script.
    def skill_dir(doc: Path) -> Path:
        return doc.parent if doc.name == "SKILL.md" else doc.parent.parent
    missing = sorted({f"{d.relative_to(skills).as_posix()}: {m}" for d, m in lines
                      if not (skill_dir(d) / m).is_file() and not (ASSESS_DIR / m).is_file()})
    assert missing == []


def test_the_old_path_guard_catches_each_form(tmp_path: Path) -> None:
    """The guard bites on every form an old path took: a plain import, a ``from``
    import of the module or from its old package, a patch target string and a
    ``-m`` argument."""
    assert _unresolved("lib.ci.ci_includes") is None
    assert _unresolved("lib.ci.ci_includes.merged_config") is None
    assert _unresolved("lib.fleet", ("fleet_view",)) is None
    assert _unresolved("lib.ci_includes") is not None
    assert _unresolved("lib.fleet", ("FleetRow",)) is not None
    assert _unresolved("lib.counts_only", ("render_doc",)) is not None
    probe = tmp_path / "probe.py"
    probe.write_text("import lib.review_reality\nfrom lib.fleet_view import x\nfrom lib import ci_lines\n"
                     "monkeypatch.setattr('lib.gh_cli.run', None)\nrun([sys.executable, '-m', 'lib.fleet_schema'])\n"
                     "from lib.hosting import review_reality\nrun([sys.executable, '-m', 'lib.fleet.fleet_schema'])\n",
                     encoding="utf-8")
    problems = _old_path_references(probe)
    assert sorted(p.split(":")[1] for p in problems) == ["1", "2", "3", "4", "5"], problems


# A summary line is one sentence: it ends a sentence (optionally followed by a
# parenthesised issue reference) and no sentence ends before that.
_ONE_SENTENCE = re.compile(r"^[^\s].*[.?!](?: \([^()]*\))?$")
_SENTENCE_BREAK = re.compile(r"[.?!] +[A-Z]")
# A module too long to hold its whole reference keeps a summary and points at
# its own file under lib/docs/ (one file per module, so no shared hotspot).
_POINTER = re.compile(r"Full reference: lib/docs/([\w.-]+\.md)")


def _docstring_problem(path: Path, docs_dir: Path = LIB_DIR / "docs") -> str | None:
    """Why ``path`` fails the docstring rule, or None when it passes. An
    ``__init__.py`` holding nothing but a docstring marks a package and is exempt.
    A ``Full reference: lib/docs/<name>.md`` pointer must name a file in ``docs_dir``."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    doc = ast.get_docstring(tree)
    if path.name == "__init__.py" and all(
        (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))
        or (isinstance(n, ast.ImportFrom) and n.module == "__future__")
        for n in tree.body
    ):
        return None
    if not doc or not doc.strip():
        return "no module docstring"
    first = doc.splitlines()[0]
    if not _ONE_SENTENCE.match(first) or _SENTENCE_BREAK.search(first[:-1]):
        return f"first line is not a single sentence: {first!r}"
    missing = [name for name in _POINTER.findall(doc) if not (docs_dir / name).is_file()]
    if missing:
        return f"points at a missing reference: lib/docs/{missing[0]}"
    return None


def test_every_lib_module_has_a_docstring() -> None:
    """Each ``lib/`` module documents itself in its module docstring (issue #981,
    replacing the per-module index once kept in ``lib/README.md``, which every
    feature PR edited and so serialised merges). Every module at any depth needs a
    non-empty docstring whose first line is a one-sentence summary, followed by
    the details. An agent that trusts the map finds a module's contract beside
    its code (issue #412 was two modules merged with no entry)."""
    modules = _lib_modules()
    assert any(len(p.relative_to(LIB_DIR).parts) > 1 for p in modules), "the scan must reach lib subpackages"
    problems = [f"{p.relative_to(LIB_DIR).as_posix()}: {why}" for p in modules
                if (why := _docstring_problem(p)) is not None]
    assert not problems, "lib modules need a one-sentence docstring summary:\n  " + "\n  ".join(problems)


def test_every_lib_docs_file_is_one_modules_reference() -> None:
    """Each ``lib/docs/<name>.md`` is the full reference of exactly one module,
    whose docstring points at it, so no file there is orphaned or shared."""
    pointed: dict[str, list[str]] = {}
    for module in _lib_modules():
        for name in _POINTER.findall(ast.get_docstring(_parse(module)) or ""):
            pointed.setdefault(name, []).append(module.relative_to(LIB_DIR).as_posix())
    docs = _module_references()
    assert docs, "expected the long module references under lib/docs/"
    assert [d for d in docs if len(pointed.get(d, [])) != 1] == [], pointed


def _module_references() -> list[str]:
    """The long module references under ``lib/docs/``: every ``.md`` there but the
    folder's own ``README.md``, which describes the folder rather than one module."""
    return sorted(p.name for p in (LIB_DIR / "docs").glob("*.md") if p.name != "README.md")


def test_every_lib_docs_reference_is_linked_from_the_lib_readme() -> None:
    """``lib/README.md`` links every module reference under ``lib/docs/`` (issue
    #1212). A docstring pointer is plain text, so without the link a reference is an
    orphan in the doc graph and a reader starting at ``docs/index.md`` never reaches it."""
    readme = (LIB_DIR / "README.md").read_text(encoding="utf-8")
    linked = set(re.findall(r"\]\(docs/([\w.-]+\.md)\)", readme))
    assert [d for d in _module_references() if d not in linked] == []


def test_lib_readme_subpackage_file_lists_match_disk() -> None:
    """Each subpackage bullet in ``lib/README.md`` lists exactly the ``.py`` files in
    that package (issue #1220): 21 modules had gone missing from the lists unnoticed."""
    readme = (LIB_DIR / "README.md").read_text(encoding="utf-8")
    bullets = re.findall(r"^- \*\*`(\w+)/`\*\*(.*?)Files: ((?:`[\w.]+`[,.]\s*)+)", readme, re.M | re.S)
    assert bullets, "expected the subpackage bullets in lib/README.md"
    drift = {}
    for pkg, _, files in bullets:
        listed = sorted(re.findall(r"`([\w.]+)`", files))
        on_disk = sorted(p.name for p in (LIB_DIR / pkg).glob("*.py"))
        if listed != on_disk:
            drift[pkg] = sorted(set(listed) ^ set(on_disk))
    packages = sorted(p.parent.name for p in LIB_DIR.glob("*/__init__.py"))
    assert sorted(pkg for pkg, _, _ in bullets) == packages
    assert drift == {}


def test_the_docstring_check_fails_on_a_missing_or_run_on_summary(tmp_path: Path) -> None:
    """The rule bites: no docstring, an empty one, a wrapped summary and two
    sentences on the first line each fail; a package marker passes."""
    cases = {
        "none.py": "x = 1\n",
        "empty.py": '""" """\nx = 1\n',
        "wrapped.py": '"""Parse a report into the shape\nthe scan reads."""\n',
        "two.py": '"""Parse a report. Then grade it."""\n',
    }
    for name, body in cases.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
        assert _docstring_problem(tmp_path / name) is not None, name
    good = {
        "ok.py": '"""Parse a report into the shape the scan reads.\n\nDetails."""\n',
        "question.py": '"""Does CI run the coverage gate? (issue #921)"""\n',
    }
    for name, body in good.items():
        (tmp_path / name).write_text(body, encoding="utf-8")
        assert _docstring_problem(tmp_path / name) is None, name
    pointer = tmp_path / "pointer.py"
    pointer.write_text('"""Parse a report.\n\nFull reference: lib/docs/pointer.md."""\n', encoding="utf-8")
    assert _docstring_problem(pointer, tmp_path) == "points at a missing reference: lib/docs/pointer.md"
    (tmp_path / "pointer.md").write_text("# pointer\n", encoding="utf-8")
    assert _docstring_problem(pointer, tmp_path) is None
    pkg = tmp_path / "pkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    assert _docstring_problem(pkg / "__init__.py") is None
    (pkg / "__init__.py").write_text("X = 1\n", encoding="utf-8")
    assert _docstring_problem(pkg / "__init__.py") == "no module docstring"
