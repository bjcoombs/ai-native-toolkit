"""Score and render each lens over one full run's context (``lib/lenses.py``, #1698).

Reads ``<assess_dir>/run-context.json`` (``.assess/``, or ``.assess/<slug>/`` under ``--scope``),
the union scan a full ``assess_core.py`` run wrote, and for each ``--lens NAME`` scores it with
no further scan: the ``level`` block under the lens's model and packs
(``profiles.run_level``), ``since_last_run`` against the lens's own baseline, the unit roll-up
under its model, and the ``headline`` block with the lens's headline kind and disclosures
(``exec_summary.run_headline``). Each lens writes under ``<assess_dir>/lenses/<name>/``:

- ``run-context.json``: the run's context with those blocks in place and the ``lens`` stamp;
- ``deterministic-report.md``: ``assess_report.render_report`` over the lens's sections;
- ``badge.json``, ``prior-level.json`` (the lens's own baseline, which the stamp never
  enters) and the diagrams;
- ``lens.json``: the stamp, the model version scored and the files in the lens's directory
  (a diagram an earlier run drew stays listed until it is removed).

The run's own ``.assess/`` outputs stay as they were. Every lens is loaded and checked before
any write, and a run whose context a scan plan narrowed (``--profile`` without
``--all-scans``) is refused, so a lens never reads a block that was not scanned. ``--pack FILE``
gives the files of the packs a lens names, which must be the run's own packs, unedited.

Run:
    uv run assess_lens.py <repo_root> --lens handover [--lens NAME ...] [--pack FILE ...] [--scope SUBDIR]

Exit 0 on success, 2 on a refusal (named on stderr) before any write, 1 when the run context
is missing or unreadable.
"""
# /// script
# requires-python = ">=3.11"
# ///
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from assess_report import render_report
from lib.assess_diagrams_review import build_all, write_all
from lib.exec_summary import run_headline
from lib.fleet.runner import repository_name
from lib.lenses import Lens, LensError, lens_choice, lens_dir, lens_path, lens_stamp, load_lens
from lib.packs import PackError, load_packs, pack_identity
from lib.prior_level import load_prior_level, write_prior_level
from lib.profiles import ModelChoice, model_rows, run_level
from lib.report.badge import write_headline_badge
from lib.run import core_scans
from lib.run.run_scope import assess_dir_for, resolve_scope
from lib.run.run_setup import superseded_run
from lib.run_context_types_lens import LensManifest
from lib.scoring.headline import as_headline
from lib.since_last_run import baseline_record, pruning_record

REPORT_FILE = "deterministic-report.md"
STAMP_FILE = "lens.json"


def score_lens(ctx: dict[str, Any], lens: Lens, choice: ModelChoice, out: Path, repo_root: Path) -> dict[str, Any]:
    """The run context as ``lens`` reads it: the model-bound blocks rescored under ``choice``
    against the lens's own directory ``out``, then the ``lens`` stamp. Reads ``out`` only. The
    ``packs`` block holds only the lens's own packs, in its order, so its baseline names no pack
    the lens did not score."""
    level = run_level(ctx, choice)
    run_packs = {p.get("name"): p for p in ctx.get("packs") or [] if isinstance(p, dict)}
    packs = [run_packs[n] for n in lens.packs if n in run_packs]
    superseded = superseded_run(out, str(ctx.get("run_date", "")), ctx.get("measured_commit") or {})
    since = core_scans.since_last_run(level, out, repo_root, superseded, ctx.get("instruction_placement"),
                                      ctx.get("derived_findings"), packs)
    rollup = core_scans.unit_rollup(ctx.get("unit_levels"), ctx.get("units"), choice)
    headline = run_headline(level, since, choice, rollup, ctx.get("measured_commit"), out,
                            ctx.get("owner_exclusions"), lens.headline_kind, lens.disclosures)
    own = {"packs": packs} if "packs" in ctx else {}  # a run without --pack keeps its context as it was
    return {**ctx, **own, "level": level, "since_last_run": since, "unit_rollup": rollup, "headline": headline,
            "prior_level": load_prior_level(out), "lens": lens_stamp(lens)}


def write_lens(ctx: dict[str, Any], lens: Lens, choice: ModelChoice, out: Path, repo_name: str) -> None:
    """Write the outputs of ``lens`` (``ctx`` from ``score_lens``) under ``out``."""
    out.mkdir(parents=True, exist_ok=True)
    headline = as_headline(ctx["headline"])
    write_headline_badge(out, headline, run_id=ctx.get("run_id"), scope=ctx.get("scope"))
    write_all(out, build_all(ctx, model_rows(choice)))
    write_prior_level(out, ctx["level"], baseline_record(ctx), pruning_record(ctx), ctx.get("packs"))
    # LF on every platform, so the report is the same bytes everywhere (#754)
    (out / "run-context.json").write_text(json.dumps(ctx, indent=2), encoding="utf-8", newline="\n")
    (out / REPORT_FILE).write_text(render_report(ctx, repo_name, out, lens.sections), encoding="utf-8", newline="\n")
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file() and p.name != STAMP_FILE)
    manifest: LensManifest = {**lens_stamp(lens), "levels_version": str(ctx["level"].get("levels_version", "")),
                              "files": [*files, STAMP_FILE]}
    (out / STAMP_FILE).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")


def _refusal(ctx: dict[str, Any]) -> str | None:
    """Why ``ctx`` cannot carry a lens, or None: a lens reads a full run, never a narrowed one."""
    if "scan_plan" in ctx:
        return ("the run context comes from a narrowed run (a --profile or --levels scan plan); a lens reads "
                "a full run: rerun assess_core.py without --profile, or with --all-scans")
    if not isinstance(ctx.get("level"), dict):
        return "the run context has no level block; rerun assess_core.py"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score and render each lens over a full run's context.")
    parser.add_argument("repo_root", help="The repository the run assessed.")
    parser.add_argument("--lens", action="append", required=True, metavar="NAME",
                        help="A shipped lens (skills/assess/lenses/<name>.toml); repeat for several.")
    parser.add_argument("--pack", action="append", default=[], metavar="FILE",
                        help="The file of each practice pack the lenses name, as the run was given it.")
    parser.add_argument("--scope", type=Path, action="append", metavar="SUBDIR",
                        help="The --scope the run used, so the lens reads .assess/<slug>/.")
    args = parser.parse_args(argv)
    repo_root = Path(args.repo_root).resolve()
    try:
        assess_dir = assess_dir_for(repo_root, resolve_scope(repo_root, args.scope)[2])
        packs = load_packs(args.pack)
        lenses = [load_lens(lens_path(name)) for name in args.lens]
    except (LensError, PackError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        ctx: dict[str, Any] = json.loads((assess_dir / "run-context.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: could not read run-context.json: {e}; run assess_core.py first", file=sys.stderr)
        return 1
    refusal = _refusal(ctx)
    run_packs = {p.get("name"): p for p in ctx.get("packs") or [] if isinstance(p, dict)}
    if refusal is None and any(run_packs.get(p["name"]) != pack_identity(p) for p in packs):
        refusal = ("each --pack must be one of the same --pack files the run used, unedited, in any order; "
                   "the run context's packs block names them")
    by_name = {p["name"]: p for p in packs}
    chosen: list[tuple[Lens, ModelChoice]] = []
    try:
        chosen = [(lens, lens_choice(lens, [by_name[n] for n in lens.packs if n in by_name])) for lens in lenses]
    except LensError as e:
        refusal = refusal or str(e)
    if refusal is not None:
        print(f"error: {refusal}", file=sys.stderr)
        return 2
    repo_name = repository_name(repo_root)
    for lens, choice in chosen:
        out = lens_dir(assess_dir, lens.name)
        write_lens(score_lens(ctx, lens, choice, out, repo_root), lens, choice, out, repo_name)
        print(str(out / REPORT_FILE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
