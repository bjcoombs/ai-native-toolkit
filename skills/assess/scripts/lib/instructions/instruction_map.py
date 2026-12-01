"""One record per instruction file, joining the readings the instruction-file map draws (#1896).

The map (#1850) treats agent instruction files as code: size in tokens, colour by
instruction complexity, intensity by recent change, and markers for the load mode and the
skill disclosure rules a file breaks. Each reading has its own module over its own file
list; this module joins them into the ``instruction_map`` run-context block, so the
readings are tested apart from any drawing. No model, no network and no new discovery. No
condition, Step, grade or ``levels_version`` reads the block: it is a proxy, not a grade.

**Files** (each once, sorted by path), from the existing discovery:

- ``instruction_discovery.collect_instruction_files``: root and nested ``CLAUDE.md`` /
  ``AGENTS.md`` / ``GEMINI.md`` and the other systems' root files (kind ``instruction``), and
  path-scoped rules, ``.claude/rules``, ``.github/instructions/*.instructions.md``,
  ``.cursor/rules/*.mdc`` and the other systems' rule folders (kind ``rule``);
- the files the root ``CLAUDE.md`` imports (``instruction_budget.claude_code_budget``), kind
  ``instruction``;
- ``instruction_placement.skill_and_agent_files`` (kind ``skill`` or ``agent``) and the
  resolved, tracked ``references/`` files each names (``skill_disclosure.find_references``,
  depth 1 and 2; kind ``reference``).

A file keeps the path discovery found it under (a symlinked skill keeps the link's path, as
in ``skill_disclosure``). A file found twice keeps the first kind in the order skill or agent, rule or instruction,
reference.

**Prose references only** (#1907). A skill reference is kept only in a prose format
(``PROSE_SUFFIXES``: Markdown and ``.mdc``), so a JSON schema or a YAML data file a skill names
under ``references/`` is left out. A discovered rules file (``.cursorrules``) and a file the
root ``CLAUDE.md`` imports (``@docs/conventions.txt``) stay whatever their name: they load. **Mirrors.** A ``CLAUDE.md`` that mirrors the ``AGENTS.md`` in its folder (the sibling or
``.claude/CLAUDE.md``: a symlink either way, or a copy with the same lines below the header,
``instruction_discovery.mirror_pair``) is listed once, under the ``AGENTS.md``, whose
``mirrors`` names it; the entry is ``always`` when either file is.

**Load** is ``always`` for the Claude Code launch set (``claude_code_budget``: the root
memory files, their imports and the root rules with no ``paths``), the Codex root chain
(``codex_budget``), and any discovered file whose own system loads it every session (its
``always_loaded`` flag: a Cursor rule with ``alwaysApply: true``,
``.github/copilot-instructions.md``, a root ``GEMINI.md``). Every other file, skills,
agents, references, path-scoped rules and nested files, is ``on_demand``.

**Readings per file.** ``tokens`` and ``token_family`` from ``token_counter.count_tokens``
(ctok when it imports, else the 4-characters estimate: a missing or failing ctok changes the
family, never the block; the /assess skill's core runs declare ctok, #1910). The block's
``token_family`` is the files' one family, or ``mixed`` when ctok counted some files and
failed on others, so the total is never labelled with one counter it does not wholly use.
``ratios`` and ``sections`` (``heading``, ``start_line``, ``ratios``) from
``instruction_complexity.file_complexity``, keeping ``MAP_RATIO_FIELDS``. ``commits`` from
``git_churn.pick_churn_window`` over the listed files, as the code heatmap's hotspot view
reads it; ``churn_window`` names the window chosen (``"last 12mo"`` ... ``"all-time"``), and
with no readable history both are null. ``disclosure_breaks`` from ``skill_disclosure.measure``
for a skill or agent file, the same rules ``scan_skill_disclosure`` reports; empty otherwise.

Block (``instruction_map`` in run-context.json; ``lib.run_context_types_instruction_map``)::

    {"available": True, "proxy": True, "token_family", "churn_window" (str | None),
     "files": [{"path", "kind", "load", "tokens", "token_family",
                "ratios": {conditional_share, nested_conditions, nested_per_unit, directive_density},
                "sections": [{"heading", "start_line", "ratios"}],
                "commits" (int | None), "disclosure_breaks": [rule, ...],
                "mirrors": [path, ...]}]}

``scope`` and ``excludes`` apply as in ``skill_disclosure``: discovery starts at the
repository root and a file is kept when ``Scope.contains`` holds for its discovered path
(which resolves a symlink, so a linked skill follows its target's folder) and it lies outside
the configured excludes. With no instruction file the block is ``available`` with an empty list, which the
map reads as nothing to draw; ``token_family`` then names the counter that would have run.
Tests: ``tests/test_instruction_map.py``.
"""
from __future__ import annotations

import posixpath
from pathlib import Path, PurePosixPath
from typing import Final

from lib.assess_config import is_user_excluded
from lib.history.git_churn import CHURN_WINDOWS, pick_churn_window, tracked_files
from lib.instructions.instruction_budget import claude_code_budget, codex_budget
from lib.instructions.instruction_complexity import ComplexityRatios, file_complexity
from lib.instructions.instruction_discovery import (
    budget_inputs, collect_instruction_files, mirror_pair,
)
from lib.instructions.instruction_placement import skill_and_agent_files
from lib.instructions.token_counter import count_tokens
from lib.docs.doc_graph import is_repo_file
from lib.run.run_scope import Scope
from lib.run_context_types_instruction_map import (
    InstructionMapBlock,
    InstructionMapFile,
    MapRatios,
)
from lib.skill_disclosure import find_references, measure

__all__ = ["KINDS", "MAP_RATIO_FIELDS", "MIXED_FAMILY", "PROSE_SUFFIXES", "scan_instruction_map"]

# The block's ``token_family`` when the files were counted by different counters (#1910).
MIXED_FAMILY = "mixed"

KINDS: Final = ("instruction", "rule", "skill", "agent", "reference")
MAP_RATIO_FIELDS: Final = ("conditional_share", "nested_conditions", "nested_per_unit",
                           "directive_density")
# The discovered kinds that are path-scoped rules; every other discovered file is a root or
# directory instruction file. The root Copilot file shares its kind with the scoped ones.
_RULE_KINDS: Final = frozenset({
    "claude_rule", "copilot_instructions", "cursor_rule", "windsurf_rule", "cline_rule",
    "amazon_q_rule", "kiro_steering", "continue_rule"})
_COPILOT_ROOT: Final = ".github/copilot-instructions.md"
# Prose formats a skill reference must have to count as an instruction file; a discovered
# rules file and an import Claude Code loads count whatever their name (#1907).
PROSE_SUFFIXES: Final = frozenset({".md", ".markdown", ".mdx", ".mdc"})


def _map_ratios(r: ComplexityRatios) -> MapRatios:
    return MapRatios(conditional_share=r["conditional_share"], nested_conditions=r["nested_conditions"],
                     nested_per_unit=r["nested_per_unit"], directive_density=r["directive_density"])


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _gather(repo: Path, excludes: tuple[set[str], list[str]]
            ) -> tuple[dict[str, str], set[str], dict[str, tuple[Path, str]]]:
    """Every instruction file by repo-relative path with its kind, the paths loaded always,
    and the skill and agent files (path and kind) whose disclosure breaks are read."""
    dirs, pats = excludes
    tracked = tracked_files(repo)
    candidates, _aider = collect_instruction_files(repo, tracked, set(dirs), list(pats))
    claude_roots, unscoped, agents_by_dir = budget_inputs(candidates)

    def is_tracked(p: Path) -> bool:
        return is_repo_file(p, repo, tracked)

    always = set(claude_code_budget(repo, claude_roots, unscoped, is_tracked)["files"])
    always |= set(codex_budget(repo, agents_by_dir)["files"])
    always |= {c.rel for c in candidates if c.always_loaded}

    kinds: dict[str, str] = {}
    skills: dict[str, tuple[Path, str]] = {}
    for path, kind in skill_and_agent_files(repo, None, excludes):
        rel = path.relative_to(repo).as_posix()  # as scan_skill_disclosure keys it: a symlink keeps its name
        kinds.setdefault(rel, kind)
        skills.setdefault(rel, (path, kind))
    for cand in candidates:
        scoped = cand.kind in _RULE_KINDS and cand.rel != _COPILOT_ROOT
        kinds.setdefault(cand.rel, "rule" if scoped else "instruction")
    for rel in sorted(always):
        kinds.setdefault(rel, "instruction")
    for rel, (path, _kind) in sorted(skills.items()):
        text = _read(path)
        if text is None:
            continue
        for ref in find_references(path, text):
            target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), ref["target"]))
            if ref["resolved"] and (repo / target).is_file() and is_tracked(repo / target):
                kinds.setdefault(target, "reference")
    kept = {rel: kind for rel, kind in kinds.items()
            if not is_user_excluded(Path(rel), dirs, pats)
            and (kind != "reference" or PurePosixPath(rel).suffix.lower() in PROSE_SUFFIXES)}
    return kept, always, skills


def _mirrors(repo: Path, texts: dict[str, str]) -> dict[str, str]:
    """Each ``CLAUDE.md`` that mirrors an ``AGENTS.md`` in its folder (the sibling or the
    folder's ``.claude/CLAUDE.md``), mapped to that ``AGENTS.md``: a symlink either way, or a
    copy that ``mirror_pair`` reads as the same lines below the header."""
    out: dict[str, str] = {}
    for agents in sorted(texts):
        if PurePosixPath(agents).name != "AGENTS.md":
            continue
        folder = posixpath.dirname(agents)
        for name in ("CLAUDE.md", ".claude/CLAUDE.md"):
            claude = posixpath.join(folder, name) if folder else name
            if claude not in texts or claude in out:
                continue
            same_file = (repo / claude).resolve() == (repo / agents).resolve()
            c_lines, a_lines, _notes = mirror_pair(texts[claude], texts[agents])
            if same_file or (c_lines == a_lines and c_lines):
                out[claude] = agents
    return out


def _churn(repo: Path, paths: list[Path]) -> tuple[dict[Path, int] | None, str | None]:
    if not paths:
        return None, None
    counts, label = pick_churn_window(repo, paths)
    if counts is None or label is None:
        return None, None
    window = next((name for name, _w in CHURN_WINDOWS if f"({name})" in label), label)
    return counts, window


def scan_instruction_map(
    repo_root: Path, scope: Scope | None = None, excludes: tuple[set[str], list[str]] | None = None,
) -> InstructionMapBlock:
    """Build the ``instruction_map`` block (see the module doc)."""
    repo = repo_root.resolve()
    kinds, always, skills = _gather(repo, excludes or (set(), []))
    texts: dict[str, str] = {}
    for rel in sorted(kinds):
        path = repo / rel
        if scope is not None and not scope.contains(path):
            continue
        text = _read(path)
        if text is not None:
            texts[rel] = text
    counts, window = _churn(repo, [(repo / rel).resolve() for rel in texts])

    mirrored = _mirrors(repo, texts)
    files: list[InstructionMapFile] = []
    for rel, text in texts.items():
        if rel in mirrored:
            continue
        copies = sorted(c for c, a in mirrored.items() if a == rel)
        loaded = rel in always or any(c in always for c in copies)
        reading = count_tokens(text)
        complexity = file_complexity(text)
        breaks: list[str] = []
        if rel in skills:
            path, kind = skills[rel]
            breaks = measure(path, rel, kind, text)["breaks"]
        files.append(InstructionMapFile(
            path=rel, kind=kinds[rel], load="always" if loaded else "on_demand",
            tokens=reading["tokens"], token_family=reading["family"],
            ratios=_map_ratios(complexity["ratios"]),
            sections=[{"heading": s["heading"], "start_line": s["start_line"],
                       "ratios": _map_ratios(s["ratios"])} for s in complexity["sections"]],
            commits=counts.get((repo / rel).resolve(), 0) if counts is not None else None,
            disclosure_breaks=breaks, mirrors=copies))
    families = {f["token_family"] for f in files}
    family = (families.pop() if len(families) == 1 else MIXED_FAMILY) if files else count_tokens("")["family"]
    return InstructionMapBlock(available=True, proxy=True, token_family=family,
                               churn_window=window, files=files)
