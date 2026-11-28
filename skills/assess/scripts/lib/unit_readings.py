"""Per-unit readings of the scope-sensitive scans, each condition tagged by origin (#863, #800 step 2).

A monorepo unit (``lib.unit_discovery``, #862) inherits most of what the default maturity
model reads from the repository: root CI, review, agent settings and the root instruction
file are one reading for every unit. Only some scans see a different repository from each
unit. The ``units`` block lists the units; this module reads those scans once per unit and
leaves every other block to the single repository-wide run.

**The split.** A collector's ``unit_scope`` in its manifest fragment
(``checks/core/<key>.toml``) classifies it; a collector without one is repo-wide:

- ``scoped``: the scan's result depends on the scope, so it runs again for each unit with
  the unit's folder as ``scope``, and its blocks are the unit's own reading (origin
  ``unit``). The scoped collectors are the suppressions (``promissory``,
  ``promissory_markers``), the doc graph and staleness (``doc_graph``, ``doc_staleness``),
  skill disclosure and skill script tests (``skill_disclosure``, ``skill_script_tests``, #1045:
  a ``skill`` unit's own only),
  the import structure (``structure_scan``, and ``keyhole_blocks`` for ``structure``) and
  size and complexity (``run_header`` for ``stats_summary``).
- ``override``: the repository-wide reading is inherited unless the unit holds its own
  evidence, which then replaces it (maintainer decision 2 on #800). ``coverage_gate`` runs
  again with the unit as scope and counts as the unit's own when one of its gates sits in
  a file under the unit; otherwise the unit inherits the parent build's gate. A failed
  per-unit coverage scan is the unit's own unknown (its ``available: false`` block, origin
  ``unit``), never the parent build's gate, so a unit is not scored on the repository's gate.
  ``layer_grades`` reads ``instruction_file_present`` true, origin ``unit``, when a nested
  instruction file (``nested_instructions.files``) sits under the unit, at any depth; a
  file inside a unit is unit-local (#800 comment, refinement 2). Otherwise the root's
  reading is inherited, except a repository-wide reading that rests on other units'
  evidence alone, which is not a parent's to inherit (#864): a coverage gate whose every
  gate sits under member units leaves the unit its own scoped reading (no gate of its
  own), and a ``nested_only`` repository whose nested files govern no folder holding the
  unit (a path-scoped rule only when a glob can reach the unit) reads ``instruction_file_present`` false, origin ``unit``. ``OVERRIDES`` holds the
  evidence rule of each; a test pins it to the manifest.
- Repo-wide (no ``unit_scope``): run once; every unit inherits the block. This includes
  ``ci_checks``: unit-local CI detection is not built yet, so a unit's CI conditions read
  ``inherited`` and never a false unit-local value.

**Unit kinds** (#1045). A scoped collector may name ``unit_kinds`` in its fragment: only units
of those kinds (``units`` entry ``kind``) read its blocks as their own, and every other unit
inherits them (origin ``inherited``). ``skill_disclosure`` names ``skill``: a skill folder's
size, description and references are that skill's, while a ``package``, ``agents`` or
``commands`` unit holding skills inherits the repository-wide reading. A collector without the
key is every kind's (``unit_kinds``).

**The unit pass** (``unit_table``). For each model block (``level_tally.DEFAULT_BLOCKS``)
whose collector is scoped or override, its producer is the core scan that publishes it as a
plain block, or else the block's headless variant (``headless_layers`` and ``headless_static``, as
``signals.HEADLESS_SCANS`` joins them: the core
builds ``structure`` and ``stats_summary`` inside spread entries; their variants read
``structure_scan`` and the scope directly). The producer's dependencies run again only when
they read ``scope``, directly or through another dependency; every other read
(``excludes``, ``working_notes``, ``repo_root``) is the repository-wide value, passed in
once (``UNIT_EXTERNAL_READS``, the registry entry's last reads, after ``OWN_READS``). A producer that does not read the scope is a misclassified
collector and raises ``ValueError``. The root unit (``.``) runs no pass: it reads the
repository-wide blocks (``REPO_BLOCKS``), the same scans over the same tree, as its own,
override blocks included (the root instruction file and the root gates are the root's own),
except evidence that sits in member units: a ``layer_grades`` reading that rests on nested
files alone (``nested_only``), or a ``coverage_gate`` whose every gate is under a member.
Those are their units', so the root reads its own without them (#864, ``_root_without``;
a root skill's ``skill_disclosure`` keeps only the files under no member unit, #1045):
``instruction_file_present`` true only for a nested file under no member, and a
coverage reading with no gate. Where member
units sit below a root unit, the root's scoped readings therefore cover the members' files
too (a known limit: no scan can leave out the folders of other units yet). Each unit's pass goes through ``scan_registry.run_scans``,
so a failing scan degrades to its unavailable marker for that unit alone.
The units' passes are independent, so they run through ``scan_pool.fan_out`` (#1382): under
``--jobs`` above 1 at most that many units at a time in worker processes (``lib/run/unit_pass.py``;
the scans are mostly pure Python, and threads made the pass slower), each pass serial inside,
and the readings assembled in unit order, the same block as ``--jobs`` 1, which runs them one by
one in this process.

**The block** (``unit_readings``, after ``headline``; the headless runner reports it under ``--units``, #866): ``unit_count`` and
``unit_count_reason`` copied from ``units`` (a null count stays null, #1030), ``unit_blocks``
(the model blocks a unit can read as its own), and per unit its ``path``, ``blocks`` (each
own reading, projected to the model's signal paths plus the ``available`` and ``reason``
along them and the ``EMPTY_DENOMINATORS`` and ``UNCHECKED_SETS`` counts (#1695), so ``lib.scoring.levels.resolve_signal`` and the
tally's reason codes read it as they read the full block), its ``kind`` from the
``units`` entry (``package``, ``skill``, ``agents``, ``commands``, #1098) and ``conditions``: every model
condition id with its ``origin``, ``unit`` when a criterion reads a block in the unit's
``blocks``, else ``inherited``. A unit with an override block lacking its own evidence has
no entry for it. A degraded or absent ``units`` block yields ``available: false``.
``lib.unit_levels`` (#864) overlays each unit's ``blocks`` on the run context and runs the
tally for the unit's Step; the roll-up across units is #865.

Counts-only output drops the unit paths, or hashes them under ``--hash-paths`` (class
``hashed_path``, #866; ``checks/core/unit_readings.toml``), and keeps the
numbers, the origin tokens and the condition ids. Tests: ``tests/test_unit_readings.py``.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from functools import partial
from pathlib import Path, PurePosixPath
from typing import Any, Literal, Protocol, TypedDict

import lib.manifest.check_manifest as cm
from lib.testing.coverage_gate import GO_RUST_UNMEASURED, go_rust_manifests
from lib.scoring.level_tally import DEFAULT_BLOCKS, default_model
from lib.scoring.levels import MaturityModel, condition_id
from lib.run_context_types import JsonDict
from lib.run.run_scope import Scope
from lib.run.scan_pool import fan_out
from lib.scoring.signal_grades import EMPTY_DENOMINATORS, UNCHECKED_SETS
from lib.unit_components import KINDS, Kind



class ScanSpec(Protocol):
    """The ``scan_registry.ScanSpec`` fields the unit pass reads (structural: this module
    never imports the registry, which reaches the platform clients through its scans)."""

    @property
    def key(self) -> str: ...
    @property
    def reads(self) -> tuple[str, ...]: ...
    @property
    def private(self) -> bool: ...
    @property
    def spread(self) -> tuple[str, ...]: ...

Origin = Literal["unit", "inherited"]
SECTION = "unit_readings"
# The repository-wide unit blocks, which the root unit (``.``) reads as its own instead of
# running the same scans again on the same tree (pinned to ``unit_blocks`` by a test).
REPO_BLOCKS = ("coverage_gate", "doc_staleness", "layer_grades", "promissory_markers",
               "skill_disclosure", "skill_personal_data", "skill_script_tests", "stats_summary", "structure")
# The registry entry's own reads, before UNIT_EXTERNAL_READS.
OWN_READS = ("units", "nested_instructions", *REPO_BLOCKS)
# The repository-wide values the unit pass reads (pinned to ``unit_table`` by a test).
UNIT_EXTERNAL_READS = ("excludes", "repo_root", "working_notes")


class UnitCondition(TypedDict):
    """One model condition of a unit, with where its reading comes from."""

    id: str
    origin: Origin


class UnitReading(TypedDict):
    """One unit: its kind, its own block readings and the origin of each condition."""

    path: str
    kind: Kind  # the units entry's kind (#1098): package, skill, agents or commands
    blocks: dict[str, JsonDict]
    conditions: list[UnitCondition]


class UnitReadingsBlock(TypedDict):
    """The run context's ``unit_readings`` block (#863)."""

    available: bool
    unit_count: int | None
    unit_count_reason: str | None
    unit_blocks: list[str]
    units: list[UnitReading]


def _under(path: object, unit: str) -> bool:
    """True when the repo-relative ``path`` sits in the ``unit`` folder (``.`` holds every path)."""
    if not isinstance(path, str) or not path:
        return False
    if unit in ("", "."):
        return True
    return PurePosixPath(path).is_relative_to(PurePosixPath(unit))


def _coverage_own(unit: str, scoped: Any, ctx: Mapping[str, Any]) -> JsonDict | None:
    """The unit's scoped coverage gate when one of its gates sits under the unit. A failed
    scoped run is the unit's own unknown, never the parent build's gate."""
    if isinstance(scoped, Mapping) and scoped.get("available") is False:
        return dict(scoped)
    if not isinstance(scoped, Mapping):
        return None
    gates = scoped.get("gates")
    if isinstance(gates, list) and any(isinstance(g, Mapping) and _under(g.get("file"), unit)
                                       for g in gates):
        return dict(scoped)
    # #864: a repository-wide gate that rests on member units' gates alone is theirs, not a
    # parent build's, so there is nothing to inherit: the unit's own reading is its scoped one.
    repo = ctx.get("coverage_gate")
    if (isinstance(repo, Mapping) and repo.get("available") is not False
            and isinstance(repo.get("gates"), list) and repo["gates"]
            and not _root_owns("coverage_gate", repo, ctx.get("members") or ())):
        return dict(scoped)
    return None


_WILDCARDS = frozenset("*?[{")


def _glob_prefix(pattern: str) -> str:
    """A repo-relative glob's literal prefix: the segments before the first wildcard (the
    whole path when it has none)."""
    literal: list[str] = []
    for part in pattern.strip("/").split("/"):
        if set(part) & _WILDCARDS:
            break
        literal.append(part)
    return "/".join(literal)


def _readings(pattern: str, folder: str) -> tuple[str, ...]:
    """A rule's glob as repo-relative and, for a rule in a nested folder, relative to that
    folder: either reading counts, as ``instruction_discovery._pattern_live`` reads it."""
    return (pattern,) if folder in ("", ".") else (pattern, f"{folder}/{pattern}")


def _glob_reaches(pattern: str, unit: str, folder: str = ".") -> bool:
    """Whether a glob can match a file under ``unit``: the literal folder prefix of either
    reading holds the unit or sits inside it."""
    return any(not (prefix := _glob_prefix(g)) or _under(unit, prefix) or _under(prefix, unit)
               for g in _readings(pattern, folder))


def _root_file(entry: Any, members: Sequence[str]) -> bool:
    """Whether a nested instruction file is the root unit's: it sits under no member and,
    when path-scoped, one of its globs reaches outside every member on both readings
    (``_readings``)."""
    if not isinstance(entry, Mapping) or not isinstance(entry.get("path"), str):
        return False
    if any(_under(entry["path"], m) for m in members):
        return False
    scope = entry.get("scope")
    globs = scope.get("globs") if isinstance(scope, Mapping) else None
    folder = scope.get("directory") if isinstance(scope, Mapping) else None
    folder = folder if isinstance(folder, str) else "."
    patterns = [g for g in globs if isinstance(g, str)] if isinstance(globs, list) else []
    # every reading of one glob must reach outside the members: a reading that may govern
    # only a member is that member's, so the root is never credited with it
    return not patterns or any(all(not (prefix := _glob_prefix(r)) or not any(
        _under(prefix, m) for m in members) for r in _readings(g, folder)) for g in patterns)


def _covers(entry: Any, unit: str) -> bool:
    """Whether a nested instruction file governs a folder that holds the ``unit``; a
    path-scoped rule (``scope.globs``) only when one of its globs can reach the unit."""
    scope = entry.get("scope") if isinstance(entry, Mapping) else None
    folder = scope.get("directory") if isinstance(scope, Mapping) else None
    if not isinstance(folder, str) or not _under(unit, folder or "."):
        return False
    globs = scope.get("globs") if isinstance(scope, Mapping) else None
    if isinstance(globs, list) and any(isinstance(g, str) for g in globs):
        return any(isinstance(g, str) and _glob_reaches(g, unit, folder) for g in globs)
    return True


def _instructions_own(unit: str, _scoped: Any, ctx: Mapping[str, Any]) -> JsonDict | None:
    """``instruction_file_present`` true when a nested instruction file sits under the unit;
    false when the repository's only files are nested ones (``nested_only``) and none governs
    a folder holding the unit (#864: a sibling unit's file is not inherited)."""
    nested = ctx.get("nested_instructions")
    files = nested.get("files") if isinstance(nested, Mapping) else None
    if isinstance(files, list) and any(isinstance(f, Mapping) and _under(f.get("path"), unit)
                                       for f in files):
        return {"available": True, "instruction_file_present": True}
    repo = ctx.get("layer_grades")
    if (isinstance(repo, Mapping) and repo.get("instruction_presence") == "nested_only"
            and isinstance(files, list) and not any(_covers(f, unit) for f in files)):
        return {"available": True, "instruction_file_present": False}
    return None


# Override block -> its own-evidence rule: (unit path, the unit-scoped result or None,
# the repository-wide values) -> the unit's own block, or None to inherit.
OVERRIDES: dict[str, Callable[[str, Any, Mapping[str, Any]], JsonDict | None]] = {
    "coverage_gate": _coverage_own,
    "layer_grades": _instructions_own,
}
# Override blocks read from the repository-wide values alone (no scoped re-run).
EVIDENCE_ONLY = frozenset({"layer_grades"})


def unit_scopes(manifest: cm.CheckManifest) -> dict[str, str]:
    """Published block -> its collector's ``unit_scope``, for the classified collectors."""
    return {block: c["unit_scope"] for c in cm.collectors(manifest) if "unit_scope" in c
            for block in c["publishes"]}


def unit_kinds(manifest: cm.CheckManifest) -> dict[str, frozenset[str]]:
    """Published block -> the unit kinds that read it as their own (``unit_kinds``, #1045), for
    the collectors that name them; a block not listed is every kind's."""
    return {block: frozenset(c["unit_kinds"]) for c in cm.collectors(manifest) if "unit_kinds" in c
            for block in c["publishes"]}


def unit_blocks(manifest: cm.CheckManifest, blocks: Sequence[str] = DEFAULT_BLOCKS) -> list[str]:
    """The model blocks a unit can read as its own: those of a scoped or override collector."""
    scopes = unit_scopes(manifest)
    return [b for b in blocks if b in scopes]


def _producer(block: str, core: Mapping[str, ScanSpec], headless: Mapping[str, ScanSpec]) -> ScanSpec:
    spec = core.get(block)
    if spec is not None and not spec.spread and not spec.private:
        return spec
    if block in headless:
        return headless[block]
    raise ValueError(f"unit block {block!r} has no plain core scan and no headless variant")


def unit_table(manifest: cm.CheckManifest, core: Sequence[ScanSpec], headless: Sequence[ScanSpec],
               blocks: Sequence[str] = DEFAULT_BLOCKS) -> tuple[tuple[ScanSpec, ...], tuple[str, ...]]:
    """The specs one unit's pass runs, in run order, and the repository-wide names they read.

    Raises ``ValueError`` when a scoped or override producer does not read the scope.
    """
    by_key = {s.key: s for s in core}
    variants = {s.key: s for s in headless}
    taint: dict[str, bool] = {}

    def tainted(spec: ScanSpec) -> bool:
        if spec.key not in taint:
            taint[spec.key] = any(r == "scope" or (r in by_key and tainted(by_key[r]))
                                  for r in spec.reads)
        return taint[spec.key]

    picked: dict[str, ScanSpec] = {}
    external: set[str] = set()

    def visit(spec: ScanSpec) -> None:
        if spec.key in picked:
            return
        for name in spec.reads:
            if name == "scope":
                continue
            dep = by_key.get(name)
            if dep is not None and tainted(dep):
                visit(dep)
            else:
                external.add(name)
        picked[spec.key] = spec

    for block in unit_blocks(manifest, blocks):
        if block in EVIDENCE_ONLY:
            continue
        spec = _producer(block, by_key, variants)
        if not tainted(spec):
            raise ValueError(f"unit block {block!r}: its producer {spec.key!r} does not read the scope")
        visit(spec)
    # Core specs in table order, then the headless variants (each reads only core specs).
    order = {s.key: i for i, s in enumerate(core)}

    def place(spec: ScanSpec) -> tuple[int, int]:
        return (0, order[spec.key]) if by_key.get(spec.key) is spec else (1, 0)

    return tuple(sorted(picked.values(), key=place)), tuple(sorted(external))


# The core unit pass, bound by ``scan_registry`` (``bind``): this module never imports the
# registry, which reaches the platform clients through its scans. Built on first use.
UnitTable = tuple[tuple[ScanSpec, ...], tuple[str, ...]]
_BOUND: dict[str, Any] = {}


# One unit's pass run in a worker process: (repository-wide values, the unit's scope) -> its
# context and the private values its scans left (``lib.run.unit_pass.run_unit_pass``).
UnitPassFn = Callable[[Mapping[str, Any], "Scope | None"], tuple[dict[str, Any], dict[str, Any]]]


def bind(table: Callable[[], UnitTable], run: Callable[..., None],
         unit_pass: UnitPassFn | None = None) -> None:
    """Set the unit pass ``read_units`` runs by default: a loader of ``unit_table``'s result,
    the registry's ``run_scans`` and, when given, ``unit_pass``, the picklable function that runs
    one unit's pass over that table (``lib.run.unit_pass.run_unit_pass``, #1382), used in its place."""
    _BOUND.clear()
    _BOUND["loader"], _BOUND["run"] = table, run
    if unit_pass is not None:
        _BOUND["pass"] = unit_pass


def bound_table() -> UnitTable:
    """The bound unit table, built once."""
    if "loader" not in _BOUND:
        raise ValueError("the unit pass is not bound: import lib.run.scan_registry first")
    if "table" not in _BOUND:
        _BOUND["table"] = _BOUND["loader"]()
    table: UnitTable = _BOUND["table"]
    return table


def _paths(model: MaturityModel) -> dict[str, list[str]]:
    """Block -> the dotted paths under it the model reads, with each statistic's set count."""
    out: dict[str, list[str]] = {}
    for row in model["rows"]:
        for level in row["levels"]:
            for c in level["criteria"]:
                for signal in (c["signal"], c.get("eq_signal")):
                    if not signal:
                        continue
                    for path in (signal, *(EMPTY_DENOMINATORS[signal][:1]
                                           if signal in EMPTY_DENOMINATORS else ()),
                                 *([UNCHECKED_SETS[signal]] if signal in UNCHECKED_SETS else [])):
                        block, _, rest = path.partition(".")
                        if rest and rest not in out.setdefault(block, []):
                            out[block].append(rest)
    return out


def project(block: Any, paths: Sequence[str]) -> JsonDict:
    """``block`` cut to ``paths``, keeping each ``available`` and ``reason`` met on the way."""
    if not isinstance(block, Mapping):
        return {"available": False, "reason": "unavailable: no block"}
    out: JsonDict = {}
    for path in paths:
        src: Any = block
        dst = out
        parts = path.split(".")
        for i, part in enumerate(parts):
            if not isinstance(src, Mapping):
                break
            for key in ("available", "reason"):
                if key in src:
                    dst.setdefault(key, src[key])
            if part not in src:
                break
            if i == len(parts) - 1 or not isinstance(src[part], Mapping):
                dst[part] = src[part]
                break
            src = src[part]
            dst = dst.setdefault(part, {})
    if not out:
        for key in ("available", "reason"):
            if key in block:
                out[key] = block[key]
    return out


def _conditions(model: MaturityModel, own: Mapping[str, Any]) -> list[UnitCondition]:
    result: list[UnitCondition] = []
    for row in model["rows"]:
        for level in row["levels"]:
            reads = {c["signal"].split(".")[0] for c in level["criteria"]}
            reads |= {c["eq_signal"].split(".")[0] for c in level["criteria"] if "eq_signal" in c}
            result.append({"id": condition_id(row["id"], level["level"]),
                           "origin": "unit" if reads & own.keys() else "inherited"})
    return result


def _root_owns(block: str, result: Any, members: Sequence[str]) -> bool:
    """Whether the root unit owns a repository-wide override reading, given the member units.

    ``layer_grades`` resting on nested files alone (``nested_only``, #821) is not the root's:
    those files are their units'. ``coverage_gate`` is the root's only when one of its gates
    sits under no member unit.
    """
    if not isinstance(result, Mapping) or result.get("available") is False:
        return True
    if block == "layer_grades":
        return result.get("instruction_presence") == "root"
    if block == "skill_disclosure":  # a root skill's own files, not its member skills' (#1045)
        files = result.get("files")
        return not isinstance(files, list) or not any(
            isinstance(f, Mapping) and any(_under(f.get("path"), m) for m in members) for f in files)
    if block == "coverage_gate":
        gates = result.get("gates")
        return isinstance(gates, list) and any(
            isinstance(g, Mapping) and isinstance(g.get("file"), str)
            and not any(_under(g["file"], m) for m in members) for g in gates)
    return True


def _root_without(block: str, result: Any, members: Sequence[str], nested: Any,
                  values: Mapping[str, Any] | None = None) -> JsonDict | None:
    """The root unit's own reading of an override block it does not own (``_root_owns``
    false), or None to inherit the repository-wide one (#864).

    The members' evidence is theirs, so it is left out, as for a member unit
    (``_coverage_own``, ``_instructions_own``): a ``nested_only`` repository reads
    ``instruction_file_present`` true only when a nested file sits under no member (and,
    path-scoped, a glob reaches outside every member), and a
    coverage reading whose every gate is under members is a no-gate reading: false, or
    null with ``go_rust_gate_form_not_read`` when the repository-wide value was not
    measured or the walk (``values``' ``repo_root`` and ``excludes``) holds a ``go.mod`` or
    ``Cargo.toml``, whose gate form the scan does not read (an unknown never reads unmet).
    """
    if not isinstance(result, Mapping):
        return None
    if block == "skill_disclosure" and isinstance(result.get("files"), list):
        kept = [f for f in result["files"] if isinstance(f, Mapping)
                and not any(_under(f.get("path"), m) for m in members)]
        return {**result, "files": kept, "files_considered": len(kept),
                "files_breaking": sum(bool(f.get("breaks")) for f in kept)}
    if block == "layer_grades" and result.get("instruction_presence") == "nested_only":
        files = nested.get("files") if isinstance(nested, Mapping) else None
        if not isinstance(files, list):
            return None
        own = any(_root_file(f, members) for f in files)
        return {"available": True, "instruction_file_present": own}
    if block == "coverage_gate" and isinstance(result.get("gates"), list) and result["gates"]:
        root = (values or {}).get("repo_root")
        unread = bool(result.get("unmeasured_reason")) or (
            root is not None and bool(go_rust_manifests(root, (values or {}).get("excludes"))))
        meets = None if unread else False
        return {**result, "configured": False, "gates": [], "max_threshold_percent": None,
                "threshold_meets_minimum": meets, "enforced_meets_minimum": meets,
                "unmeasured_reason": GO_RUST_UNMEASURED if unread else None,
                "enforced_basis": "no_gate"}
    return None


def _kind(unit: Mapping[str, Any]) -> Kind:
    """The ``units`` entry's kind, ``package`` when it names none this module knows."""
    kind = unit.get("kind")
    return kind if kind in KINDS else "package"


def _kind_blocks(blocks: Sequence[str], kinds: Mapping[str, frozenset[str]], kind: str) -> list[str]:
    """The blocks a unit of ``kind`` reads as its own; another kind's it inherits (#1045)."""
    return [b for b in blocks if b not in kinds or kind in kinds[b]]


def split_reads(values: Sequence[Any]) -> tuple[dict[str, Any], tuple[Any, ...]]:
    """The registry entry's reads after ``units`` and ``nested_instructions``, split into the
    ``REPO_BLOCKS`` mapping and the ``UNIT_EXTERNAL_READS`` values."""
    return dict(zip(REPO_BLOCKS, values)), tuple(values[len(REPO_BLOCKS):])


def _scope(repo_root: Path, unit: str) -> Scope | None:
    return None if unit in ("", ".") else Scope.of(repo_root, Path(unit))


def _passes(named: Sequence[tuple[Any, str]], values: Mapping[str, Any], specs: Sequence[ScanSpec],
            run: Callable[..., None] | None,
            repo_blocks: Mapping[str, Any] | None) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """Each named unit's pass, in unit order: its context and the private values its scans left.

    The root unit with ``repo_blocks`` runs none. The units' passes are independent, so they fan
    out (``scan_pool.fan_out``, #1382): the bound pass in worker processes (``lib/run/unit_pass.py``),
    an injected ``run`` on threads; at width 1 both run here, one unit after another. When the
    process pool fails (a worker dies, or a value will not pickle) the passes run again here, so
    the per-unit readings are the serial loop's; a pass that raises raises again in its rerun.
    """
    root = Path(values["repo_root"])
    rels = [rel for _, rel in named if not (rel in ("", ".") and repo_blocks is not None)]
    if not specs:
        found: Iterator[tuple[dict[str, Any], dict[str, Any]]] = iter([({}, {})] * len(rels))
    elif run is None:
        one_pass = partial(_BOUND["pass"], dict(values))
        scopes = [_scope(root, r) for r in rels]
        try:
            done = list(fan_out(one_pass, scopes, processes=True))
        except Exception:  # noqa: BLE001 - a pool failure (a dead worker, a value that will not
            # pickle) reruns the passes here; an error of a pass itself is raised again by its rerun
            done = [one_pass(scope) for scope in scopes]
        found = iter(done)
    else:
        def one(rel: str) -> tuple[dict[str, Any], dict[str, Any]]:
            inputs: dict[str, Any] = {**values, "scope": _scope(root, rel)}
            ctx: dict[str, Any] = {}
            run(ctx, inputs, None, specs)
            return ctx, {s.key: inputs[s.key] for s in specs if s.key in inputs}
        found = fan_out(one, rels)
    for _, rel in named:
        yield (dict(repo_blocks or {}), {}) if rel in ("", ".") and repo_blocks is not None else next(found)


def read_units(units: Any, nested_instructions: Any, *external: Any,
               table: UnitTable | None = None,
               run: Callable[..., None] | None = None,
               manifest: cm.CheckManifest | None = None,
               model: MaturityModel | None = None,
               repo_blocks: Mapping[str, Any] | None = None) -> UnitReadingsBlock:
    """The ``unit_readings`` block over the ``units`` block (see the module docstring).

    ``external`` are the values of ``UNIT_EXTERNAL_READS``, in order; ``repo_blocks`` the
    repository-wide ``REPO_BLOCKS``, which the root unit reads without a second pass.
    """
    specs, names = table if table is not None else bound_table()
    if run is None and not (table is None and "pass" in _BOUND):
        run = _BOUND["run"]  # an injected table runs through the registry's run_scans here
    manifest = manifest if manifest is not None else cm.core_manifest()
    model = model if model is not None else default_model()
    own_blocks = unit_blocks(manifest, tuple(sorted(_paths(model))))
    scopes = unit_scopes(manifest)
    kinds = unit_kinds(manifest)
    values = dict(zip(UNIT_EXTERNAL_READS, external))
    if set(names) - values.keys():
        raise ValueError(f"the unit pass reads {sorted(set(names) - values.keys())}, "
                         f"which the registry entry does not pass")
    if not isinstance(units, Mapping) or units.get("available") is False:
        return {"available": False, "unit_count": None, "unit_count_reason": "units_unavailable",
                "unit_blocks": own_blocks, "units": []}
    paths = _paths(model)
    readings: list[UnitReading] = []
    listed = [u for u in units.get("units") or [] if isinstance(u, Mapping)]
    members = [str(u.get("path")) for u in listed if u.get("path") not in (None, "", ".")]
    repo = {**(repo_blocks or {}), **values, "nested_instructions": nested_instructions,
            "members": members}
    named = [(unit, rel) for unit in units.get("units") or []
             if (rel := str(unit.get("path", "")) if isinstance(unit, Mapping) else "")]
    for (unit, rel), (ctx, private) in zip(named, _passes(named, values, specs, run, repo_blocks)):
        inputs = {**values, **private}
        root = rel in ("", ".") and repo_blocks is not None
        own: dict[str, JsonDict] = {}
        kind = _kind(unit)
        for block in _kind_blocks(own_blocks, kinds, kind):
            result = ctx.get(block, inputs.get(block))
            if root:
                # The repository-wide reading is the root's own, root instruction file and
                # gates included; a member unit's nested file or gate is that unit's, not
                # the root's, so without its own evidence the root reads none (#864).
                if result is None:
                    continue
                if not _root_owns(block, result, members):
                    result = _root_without(block, result, members, nested_instructions, values)
                    if result is None:
                        continue
            elif scopes[block] == "override":
                result = OVERRIDES[block](rel, result, repo)
                if result is None:
                    continue
            own[block] = project(result, paths.get(block, []))
        readings.append({"path": rel, "kind": kind,
                         "blocks": own, "conditions": _conditions(model, own)})
    return {"available": True, "unit_count": units.get("unit_count"),
            "unit_count_reason": units.get("unit_count_reason"),
            "unit_blocks": own_blocks, "units": readings}
