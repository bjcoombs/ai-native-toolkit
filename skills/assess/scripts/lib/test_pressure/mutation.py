"""Mutation tier: config detection, bounded opt-in runs, survivor aggregation.

The only direct evidence that a test would catch a regression is to introduce
one and watch a test go red. We detect mutation-testing *configuration* as a
standing signal - a repo that runs mutation testing in CI has already answered
the question - and, only when explicitly opted in, run a time-boxed mutation
pass over the hottest files and report survivor density and clusters. Mutation
mutates and *runs* code, so it is never part of a default read-only assessment.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypedDict

from lib.run_context_types import (
    MutationConfig,
    MutationFileResult,
    MutationRunResult,
    SurvivorCluster,
    SurvivorDensity,
)

from .budget import budget_reason
from .common import MUTATION_TIMEOUT, _iter_files, _read
from .failure_reason import _no_records_reason
from .mutmut3 import _run_mutmut3
# Re-exported: .github/workflows/mutation.yml scores CI runs with it from here.
from .mutmut3 import _parse_mutmut3_meta as _parse_mutmut3_meta

# ── tuning constants ────────────────────────────────────────────────────────

MAX_FILES_TO_MUTATE = 5         # only the hottest files - mutation is O(mutants)
CLUSTER_MIN_SURVIVORS = 3       # files at/above this survivor count are a "cluster"
HIGH_COVERAGE = 0.80            # gap-signal threshold: line coverage this high ...
LOW_MUTATION_SCORE = 0.50       # ... paired with a mutation score this low = a gap
MAX_FINDINGS = 50               # per-heuristic cap so a pathological repo can't bloat

# ── mutation config detection ────────────────────────────────────────────────

# Exact config filenames -> tool. Presence of any of these is itself a signal
# that the project takes test strength seriously, independent of whether we run
# anything.
_MUTATION_CONFIG_FILES: dict[str, str] = {
    "stryker.conf.js": "stryker", "stryker.conf.json": "stryker",
    "stryker.conf.mjs": "stryker", "stryker.config.js": "stryker",
    "stryker.config.json": "stryker", "stryker.config.mjs": "stryker",
    "mutmut.toml": "mutmut", ".mutmut.toml": "mutmut",
    "cosmic-ray.toml": "cosmic-ray",
}

# Tokens that, when found in a CI file, indicate a mutation tool is invoked.
_MUTATION_CI_TOKENS: dict[str, str] = {
    "stryker": "stryker", "mutmut": "mutmut", "cosmic-ray": "cosmic-ray",
    "gremlins": "gremlins", "go-mutesting": "go-mutesting",
    "cargo-mutants": "cargo-mutants", "cargo mutants": "cargo-mutants",
}

_CI_FILE_NAMES = (".gitlab-ci.yml", ".gitlab-ci.yaml", "Jenkinsfile")


def detect_mutation_config(repo_root: Path) -> MutationConfig:
    """Detect mutation-testing configuration and CI integration. Never raises.

    Returns ``{present, tools, ci_integrated}``. ``present`` is true if any
    config file *or* CI invocation is found - presence of mutation testing is
    itself the signal, so a repo that merely configures it scores differently
    from one that has nothing. ``tools`` is the sorted union of tools seen in
    config files and CI; ``ci_integrated`` is true only when a CI file invokes
    one of them.
    """
    repo_root = Path(repo_root)
    config_tools: set[str] = set()
    ci_tools: set[str] = set()

    # 1. Config files at any depth.
    for path in _iter_files(repo_root):
        name = path.name
        if name in _MUTATION_CONFIG_FILES:
            config_tools.add(_MUTATION_CONFIG_FILES[name])
        elif name == "Cargo.toml":
            text = _read(path).lower()
            if "cargo-mutants" in text or "metadata.mutants" in text:
                config_tools.add("cargo-mutants")
        elif name == "pyproject.toml":
            text = _read(path).lower()
            if "[tool.mutmut]" in text:
                config_tools.add("mutmut")
            if "[tool.cosmic-ray]" in text or "[tool.cosmic_ray]" in text:
                config_tools.add("cosmic-ray")
        elif name == "setup.cfg":
            if "[mutmut]" in _read(path).lower():
                config_tools.add("mutmut")

    # 2. CI invocations.
    for ci_file in _ci_files(repo_root):
        text = _read(ci_file).lower()
        for token, tool in _MUTATION_CI_TOKENS.items():
            if token in text:
                ci_tools.add(tool)

    tools = sorted(config_tools | ci_tools)
    return {
        "present": bool(tools),
        "tools": tools,
        "ci_integrated": bool(ci_tools),
    }


def _ci_files(repo_root: Path) -> list[Path]:
    out: list[Path] = []
    wf_dir = repo_root / ".github" / "workflows"
    if wf_dir.is_dir():
        for p in wf_dir.rglob("*"):
            if p.is_file() and p.suffix.lower() in {".yml", ".yaml"}:
                out.append(p)
    for name in _CI_FILE_NAMES:
        p = repo_root / name
        if p.is_file():
            out.append(p)
    return out


# ── mutation output parsers ──────────────────────────────────────────────────

def _parse_stryker_json(stdout: str) -> list[MutationFileResult]:
    """Stryker JSON report (mutation-testing-elements schema):
    ``{"files": {"<path>": {"mutants": [{"status": "Killed"|"Survived"|...}]}}}``."""
    try:
        data = json.loads(stdout)
    except (json.JSONDecodeError, ValueError):
        return []
    out: list[MutationFileResult] = []
    for path, info in (data.get("files") or {}).items():
        killed = survived = 0
        for m in info.get("mutants", []):
            status = str(m.get("status", "")).lower()
            if status in {"killed", "timeout"}:
                killed += 1
            elif status in {"survived", "nocoverage", "no coverage"}:
                survived += 1
        total = killed + survived
        if total:
            out.append({"file": path, "killed": killed,
                        "survived": survived, "total": total})
    return out


def _parse_mutmut(stdout: str) -> list[MutationFileResult]:
    """mutmut survivor listing: lines of ``<path>:<line>``. We can only see
    survivors, so killed and total are unknown (None) - density treats them as
    missing rather than guessing."""
    out: dict[str, int] = {}
    rx = re.compile(r"^([\w./\\-]+\.py):(\d+)")
    for line in stdout.splitlines():
        m = rx.match(line.strip())
        if m:
            out[m.group(1)] = out.get(m.group(1), 0) + 1
    return [{"file": f, "killed": None, "survived": n, "total": None}
            for f, n in out.items()]


def _testcase_file(testcase: ET.Element) -> str | None:
    """Derive the source file path for a mutmut junitxml ``<testcase>``.

    mutmut 2.x emits ``<testcase ... file="src/foo.py">`` - the file attribute
    is the source path directly. Some versions/tools instead encode it in
    ``classname`` as a dotted module path (``mutmut.src.foo`` -> ``src/foo.py``),
    so we fall back to that. Returns None when neither yields a path."""
    file_attr = testcase.get("file")
    if file_attr:
        return file_attr
    classname = testcase.get("classname") or ""
    if classname.startswith("mutmut."):
        dotted = classname[len("mutmut."):]
        if dotted:
            return dotted.replace(".", "/") + ".py"
    return None


def _parse_mutmut_junitxml(xml_path: Path) -> list[MutationFileResult]:
    """Parse ``mutmut junitxml`` output into per-file killed/survived/total.

    Unlike the survivor-only stdout listing, junitxml reports *every* mutant -
    one ``<testcase>`` each - so we recover real totals. A testcase with a
    ``<failure>`` child is a survivor (the suite did not catch the mutation);
    otherwise it was killed. Returns ``list[{file, killed, survived, total}]``
    with ``total = killed + survived``. Never raises - returns ``[]`` on any
    error (missing file, malformed XML, unexpected shape) so the run degrades
    gracefully to the stdout fallback."""
    try:
        root = ET.parse(xml_path).getroot()
    except (ET.ParseError, OSError, ValueError):
        return []
    per_file: dict[str, dict[str, int]] = {}
    try:
        for testcase in root.iter("testcase"):
            fname = _testcase_file(testcase)
            if not fname:
                continue
            survived = testcase.find("failure") is not None
            agg = per_file.setdefault(fname, {"killed": 0, "survived": 0})
            agg["survived" if survived else "killed"] += 1
    except Exception:  # pragma: no cover - defensive: never crash the run
        return []
    return [{"file": f, "killed": d["killed"], "survived": d["survived"],
             "total": d["killed"] + d["survived"]}
            for f, d in per_file.items()]


def _parse_gremlins(stdout: str) -> list[MutationFileResult]:
    """gremlins per-mutant lines: ``KILLED|LIVED|TIMED OUT|NOT COVERED ... <file>:<line>``.
    LIVED / NOT COVERED == survived."""
    killed: dict[str, int] = {}
    survived: dict[str, int] = {}
    rx = re.compile(r"^(KILLED|LIVED|TIMED OUT|NOT COVERED)\s+.*?([\w./\\-]+\.go):\d+")
    for line in stdout.splitlines():
        m = rx.match(line.strip())
        if not m:
            continue
        status, fname = m.group(1), m.group(2)
        if status in {"LIVED", "NOT COVERED"}:
            survived[fname] = survived.get(fname, 0) + 1
        elif status == "KILLED":
            killed[fname] = killed.get(fname, 0) + 1
    return _merge_killed_survived(killed, survived)


def _parse_cargo_mutants(stdout: str) -> list[MutationFileResult]:
    """cargo-mutants text outcomes: ``MISSED|CAUGHT|TIMEOUT|UNVIABLE ... <file>:<line>``.
    MISSED == survived; CAUGHT == killed; UNVIABLE/TIMEOUT ignored."""
    killed: dict[str, int] = {}
    survived: dict[str, int] = {}
    rx = re.compile(r"^(MISSED|CAUGHT|TIMEOUT|UNVIABLE)\s+.*?([\w./\\-]+\.rs):\d+")
    for line in stdout.splitlines():
        m = rx.match(line.strip())
        if not m:
            continue
        status, fname = m.group(1), m.group(2)
        if status == "MISSED":
            survived[fname] = survived.get(fname, 0) + 1
        elif status == "CAUGHT":
            killed[fname] = killed.get(fname, 0) + 1
    return _merge_killed_survived(killed, survived)


def _merge_killed_survived(killed: dict[str, int],
                           survived: dict[str, int]) -> list[MutationFileResult]:
    out: list[MutationFileResult] = []
    for fname in sorted(set(killed) | set(survived)):
        k = killed.get(fname, 0)
        s = survived.get(fname, 0)
        out.append({"file": fname, "killed": k, "survived": s, "total": k + s})
    return out


# ── bounded mutation run (opt-in only) ───────────────────────────────────────

# Per-tool run spec. `cmd` builds the argv given (repo_root, scoped_files);
# `parser` maps stdout -> list[{file, killed, survived, total}]. Tried in order;
# the first whose language is present and which is on PATH wins (config-detected
# tools are preferred via _select_mutation_tool).
class _MutationToolSpec(TypedDict):
    language: str
    tool: str
    exts: set[str]
    cmd: Callable[[Path, list[str]], list[str]]
    parser: Callable[[str], list[MutationFileResult]]


_MUTATION_TOOLS: list[_MutationToolSpec] = [
    {"language": "typescript", "tool": "stryker", "exts": {".ts", ".tsx", ".js", ".jsx"},
     "cmd": lambda root, files: ["stryker", "run", "--reporters", "json"],
     "parser": _parse_stryker_json},
    {"language": "python", "tool": "mutmut", "exts": {".py"},
     "cmd": lambda root, files: ["mutmut", "run"],
     "parser": _parse_mutmut},
    {"language": "go", "tool": "gremlins", "exts": {".go"},
     "cmd": lambda root, files: ["gremlins", "unleash"],
     "parser": _parse_gremlins},
    {"language": "rust", "tool": "cargo-mutants", "exts": {".rs"},
     "cmd": lambda root, files: ["cargo", "mutants", "--no-shuffle"],
     "parser": _parse_cargo_mutants},
]


def _has_ext(repo_root: Path, exts: set[str]) -> bool:
    for _ in _iter_files(repo_root, exts):
        return True
    return False


def _select_mutation_tool(repo_root: Path,
                          detected_tools: list[str]) -> _MutationToolSpec | None:
    """Pick a tool: prefer one whose config we detected, else any whose language
    is present. Must be on PATH (first argv token). Returns the spec or None."""
    by_pref = sorted(
        _MUTATION_TOOLS,
        key=lambda s: 0 if s["tool"] in detected_tools else 1,
    )
    for spec in by_pref:
        if not _has_ext(repo_root, spec["exts"]):
            continue
        if shutil.which(spec["cmd"](repo_root, [])[0]) is None:
            continue
        return spec
    return None


# ── mutmut version probe ─────────────────────────────────────────────────────
#
# mutmut 3 changed its command line; its adapter lives in ``mutmut3.py``. The
# probe below decides which path a run takes.

# The second line of the sh trampoline written when the interpreter path is too
# long for a shebang (or holds a space). uv single-quotes the interpreter, pip
# (distlib) leaves it bare and double-quotes it only around a space:
#   '''exec' '/path/to/python' "$0" "$@"
#   '''exec' /path/to/python "$0" "$@"
#   '''exec' "/path with space/python" "$0" "$@"
_TRAMPOLINE_EXEC_RE = re.compile(
    r"""^\s*'''exec' (?:'([^']+)'|"([^"]+)"|(\S+))""")


def _launcher_interpreter(exe: str) -> str | None:
    """The Python interpreter a console-script launcher runs under: named by
    the shebang, else by the sh trampoline's exec line, else the ``python``
    beside the resolved launcher (a uv tool or pipx launcher is a symlink into
    its environment's ``bin``)."""
    try:
        with open(exe, "rb") as fh:
            head = fh.read(2048).decode("utf-8", "replace").splitlines()[:2]
    except OSError:
        return None
    candidates: list[str] = []
    if head and head[0].startswith("#!"):
        candidates.append(head[0][2:].strip().split(" ")[0])
    m = _TRAMPOLINE_EXEC_RE.match(head[1]) if len(head) > 1 else None
    if m:
        candidates.append(next(g for g in m.groups() if g))
    for c in candidates:
        if "python" in Path(c).name:
            return c
    sibling = Path(exe).resolve().parent / "python"
    return str(sibling) if sibling.is_file() else None


def _mutmut_major_from_metadata(exe: str) -> int | None:
    interpreter = _launcher_interpreter(exe)
    if not interpreter:
        return None
    try:
        proc = subprocess.run(
            [interpreter, "-c",
             "from importlib.metadata import version; print(version('mutmut'))"],
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=15, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return None
    m = re.match(r"\s*(\d+)\.", proc.stdout or "")
    return int(m.group(1)) if m else None


def _mutmut_major_from_cli() -> int | None:
    """Read the major version off ``mutmut --version`` run in an empty
    directory. Observed: 3.0-3.5 print ``mutmut, version 3.5.0``; 3.6 loads its
    configuration at import and aborts with "Could not figure out where the
    code to mutate is" before it parses arguments; 2.x has a ``version``
    command but no such option, and says so."""
    try:
        with tempfile.TemporaryDirectory(prefix="assess-mutmut-probe-") as tmp:
            proc = subprocess.run(
                ["mutmut", "--version"], cwd=tmp, capture_output=True,
                text=True, encoding="utf-8", errors="replace", timeout=30, check=False)
    except (subprocess.TimeoutExpired, OSError):
        return None
    out = f"{proc.stdout or ''}\n{proc.stderr or ''}"
    m = re.search(r"version\s+(\d+)\.", out)
    if m:
        return int(m.group(1))
    if "Could not figure out where the code to mutate" in out:
        return 3
    if "No such option" in out:
        return 2
    return None


def _mutmut_major(exe: str | None) -> int | None:
    """Major version of the ``mutmut`` on PATH, or None when it cannot be told.

    The package metadata of the interpreter the launcher runs under is the
    direct answer; a launcher that names no interpreter (a Windows ``.exe``, a
    custom wrapper) falls back to what ``mutmut --version`` reveals. Getting
    this wrong matters: mutmut 3 sent down the in-place path writes a
    ``mutants/`` tree into the assessed repo."""
    if not exe:
        return None
    major = _mutmut_major_from_metadata(exe)
    return major if major is not None else _mutmut_major_from_cli()


def run_bounded_mutation(repo_root: Path,
                         hot_files: Sequence[str | Path] | None = None,
                         opt_in: bool = False,
                         budget_seconds: float = MUTATION_TIMEOUT) -> MutationRunResult:
    """Time-boxed, opt-in mutation pass over the hottest files. Never raises.

    Mutation testing mutates source and *runs* the suite, so it is never part of
    a default read-only assessment - ``opt_in`` must be explicitly true. When
    run, it is bounded by ``budget_seconds`` (``[mutation] budget_seconds``,
    default ``MUTATION_TIMEOUT``; ``budget.load_mutation_budget``) and
    ``MAX_FILES_TO_MUTATE``; a run that spends the budget names the stage.
    Degrades gracefully: no tool on PATH -> ``{mutation_run: False, available:
    False}``; a timeout or crash -> the same with a ``reason``. ``mutation_run``
    is True only when the parser recovered mutant records: a tool that runs but
    yields no parsed mutants returns ``mutation_run: False`` with a ``reason``.

    Returns ``{mutation_run, available, tool, scope, per_file, reason}`` (keys
    present as relevant); the mutmut 3 pass adds ``groups``, one record per
    package root it ran (``mutmut3._run_mutmut3``).
    """
    repo_root = Path(repo_root)
    if not opt_in:
        return {"mutation_run": False, "available": False,
                "reason": "opt-in required: mutation testing mutates and runs code"}

    detected = detect_mutation_config(repo_root)["tools"]
    spec = _select_mutation_tool(repo_root, detected)
    if spec is None:
        return {"mutation_run": False, "available": False,
                "reason": "no supported mutation tool on PATH for languages present"}

    scope = [str(f) for f in (hot_files or [])][:MAX_FILES_TO_MUTATE]
    if spec["tool"] == "mutmut" and (_mutmut_major(shutil.which("mutmut")) or 0) >= 3:
        return _run_mutmut3(repo_root, scope, budget_seconds)
    started = time.monotonic()
    try:
        proc = subprocess.run(
            spec["cmd"](repo_root, scope), cwd=str(repo_root),
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=budget_seconds, check=False,
        )
    except subprocess.TimeoutExpired:
        return {"mutation_run": False, "available": True, "tool": spec["tool"],
                "scope": scope, "per_file": [],
                "reason": budget_reason(budget_seconds, "mutation run")}
    except (OSError, FileNotFoundError) as e:  # pragma: no cover - defensive
        return {"mutation_run": False, "available": True, "tool": spec["tool"],
                "scope": scope, "per_file": [], "reason": str(e)}

    try:
        per_file = spec["parser"](proc.stdout)
    except Exception:  # pragma: no cover - parser must never crash the run
        per_file = []

    # mutmut's stdout only lists survivors (no totals), so density can't be
    # derived from it. A second `mutmut junitxml` call reports every mutant -
    # giving real killed/survived/total per file. The two-step run shares the
    # mutation budget; junitxml is best-effort and falls back to the
    # survivor-only stdout parse on any failure or empty result.
    if spec["tool"] == "mutmut":
        remaining = budget_seconds - (time.monotonic() - started)
        if remaining > 0:
            xml_per_file = _run_mutmut_junitxml(repo_root, remaining)
            if xml_per_file:
                per_file = xml_per_file

    # A returned subprocess is not a run: the tool can exit (cleanly or not)
    # without the parser recovering a single mutant - a stryker spec on a repo
    # whose runner is not wired, a JSON reporter writing to a file instead of
    # stdout. Claiming a run off an empty parse would lift the Layer 6 cap with
    # no evidence behind it, so only parsed mutant data counts.
    if not per_file:
        return {"mutation_run": False, "available": True, "tool": spec["tool"],
                "scope": scope, "per_file": [],
                "reason": _no_records_reason(spec["tool"], proc)}

    return {"mutation_run": True, "available": True, "tool": spec["tool"],
            "scope": scope, "per_file": per_file}


def _run_mutmut_junitxml(repo_root: Path, timeout: float) -> list[MutationFileResult]:
    """Run ``mutmut junitxml`` (after a completed ``mutmut run``) and parse it
    into per-file totals. mutmut writes the XML report to stdout, so we capture
    it to a temp file and hand that to ``_parse_mutmut_junitxml``. Best-effort:
    returns ``[]`` on any failure (older mutmut without the subcommand, timeout,
    crash, malformed output) so the caller falls back to the stdout parse."""
    try:
        proc = subprocess.run(
            ["mutmut", "junitxml"], cwd=str(repo_root),
            capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=max(1.0, timeout), check=False,
        )
    except (subprocess.TimeoutExpired, OSError):  # pragma: no cover - defensive
        return []
    if proc.returncode != 0 or not proc.stdout.strip():
        return []
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".xml", delete=False, encoding="utf-8") as fh:
            fh.write(proc.stdout)
            tmp_path = fh.name
        return _parse_mutmut_junitxml(Path(tmp_path))
    except OSError:  # pragma: no cover - defensive
        return []
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:  # pragma: no cover - defensive
                pass


# ── aggregation over per-file mutation results ────────────────────────────────

def compute_survivor_density(per_file: list[MutationFileResult]) -> SurvivorDensity:
    """Survivors normalised by total mutants. Returns ``{overall, total_survived,
    total_mutants, by_file}``. ``overall`` is None when no totals are known
    (e.g. mutmut, which only lists survivors)."""
    total_survived = 0
    total_mutants = 0
    have_totals = False
    by_file: dict[str, int] = {}
    for f in per_file or []:
        survived = f.get("survived") or 0
        by_file[f.get("file", "?")] = survived
        total_survived += survived
        total = f.get("total")
        if total is not None:
            total_mutants += total
            have_totals = True
    overall = (total_survived / total_mutants) if (have_totals and total_mutants) else None
    return {
        "overall": overall,
        "total_survived": total_survived,
        "total_mutants": total_mutants if have_totals else None,
        "by_file": by_file,
    }


def identify_survivor_clusters(per_file: list[MutationFileResult]) -> list[SurvivorCluster]:
    """Files whose survivor count clears ``CLUSTER_MIN_SURVIVORS`` - a cluster of
    survivors in one file points at a specific under-tested unit. Sorted by
    survivor count, descending."""
    clusters: list[SurvivorCluster] = [
        {"file": f.get("file", "?"), "survived": f.get("survived") or 0}
        for f in per_file or []
        if (f.get("survived") or 0) >= CLUSTER_MIN_SURVIVORS
    ]
    clusters.sort(key=lambda c: c["survived"], reverse=True)
    return clusters[:MAX_FINDINGS]


def compute_gap_signal(coverage: float | None,
                       mutation_score: float | None) -> str:
    """The decisive cross-signal: high line coverage paired with a low mutation
    score means the suite *runs* the code but doesn't *test* it. Returns
    ``"high coverage + low mutation score"`` | ``"no gap"`` | ``"not assessed"``."""
    if coverage is None or mutation_score is None:
        return "not assessed"
    if coverage >= HIGH_COVERAGE and mutation_score <= LOW_MUTATION_SCORE:
        return "high coverage + low mutation score"
    return "no gap"
