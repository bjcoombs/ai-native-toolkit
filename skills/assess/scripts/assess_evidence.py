"""Write the change-management evidence export for an absolute period (issue #1669).

Reads every change merged in ``--period`` (the census, ``lib/hosting/merged_census.py``), the
branch settings (``change_controls``) and the production deployment environments
(``deploy_controls``) through gh or glab, reconciles the period's default-branch commits with
the changes (``lib/hosting/commit_reconcile.py``, #1672), and writes ``changes.jsonl``,
``unlinked_commits.jsonl``, ``controls.json`` and ``manifest.json`` to ``--out``: the
population for the auditor to sample. The rows hold commit
SHAs and boolean flags, never a login or a name (``references/identities.md``). File shapes:
``lib/hosting/evidence_export.py``.

Every run reads the platform: this command exists to make those reads, so it has no
``--platform`` flag. ``--out`` inside the target is refused, as for ``assess_signals.py``.

Exit codes:
    0  the four files written, the census and the commit reconciliation complete
    1  the census or the reconciliation incomplete or unavailable: the manifest names the
       reason, and the file the gap affects is not written (no ``changes.jsonl`` for the
       census, no ``unlinked_commits.jsonl`` for either)
    2  usage error: a target that is not a directory, ``--out`` inside it, a malformed
       ``--period``, an unknown ``--profile`` or an unreadable ``--fleet-config``

Run:
    uv run assess_evidence.py <repo> --period YYYY-MM-DD..YYYY-MM-DD --out DIR
        [--profile NAME] [--fleet-config FILE]
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.fleet_config import FleetConfig, FleetConfigError, load_fleet_config
from lib.hosting.evidence_export import GenerationMethod, export_evidence
from lib.hosting.merged_census import parse_period
from lib.profiles import ProfileError, profile_path
from lib.run.signals import read_plugin_version, toolkit_commit
from lib.scoring.signal_grades import DEFAULT_LEVELS


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Write the change-management evidence export for an absolute period.")
    parser.add_argument("repo_root", help="Path to the repository (read only).")
    parser.add_argument("--period", required=True, metavar="YYYY-MM-DD..YYYY-MM-DD",
                        help="The absolute period, both days inclusive (UTC).")
    parser.add_argument("--out", required=True, metavar="DIR",
                        help="Output directory; must be outside the repository.")
    parser.add_argument("--profile", metavar="NAME",
                        help="The maturity-model profile the manifest names (default: the default model).")
    parser.add_argument("--fleet-config", metavar="FILE",
                        help="Fleet settings (TOML): the [identities] and [ai_usage] sections, "
                             "extended by the target's .assess/config.toml.")
    return parser.parse_args(argv)


def _inside(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def _model_version(path: Path) -> str | None:
    try:
        version = tomllib.loads(path.read_text(encoding="utf-8")).get("version")
    except (OSError, tomllib.TOMLDecodeError):
        return None
    return version if isinstance(version, str) else None


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    repo_root = Path(args.repo_root).resolve()
    out = Path(args.out).resolve()
    if not repo_root.is_dir():
        print(f"error: {args.repo_root} is not a directory", file=sys.stderr)
        return 2
    if _inside(out, repo_root):
        print(f"error: --out {args.out} is inside the target repository; "
              "the evidence export never writes into the target", file=sys.stderr)
        return 2
    try:
        period = parse_period(args.period)
    except ValueError as e:
        print(f"error: --period {args.period}: {e}", file=sys.stderr)
        return 2
    try:
        model = profile_path(args.profile) if args.profile else DEFAULT_LEVELS
    except ProfileError as e:
        print(f"error: --profile: {e}", file=sys.stderr)
        return 2
    fleet_config: FleetConfig | None = None
    if args.fleet_config is not None:
        try:
            fleet_config = load_fleet_config(Path(args.fleet_config))
        except FleetConfigError as e:
            print(f"error: --fleet-config {args.fleet_config}: {e}", file=sys.stderr)
            return 2
    generation: GenerationMethod = {
        "toolkit_version": read_plugin_version(), "toolkit_commit": toolkit_commit(),
        "model": args.profile or "default", "model_version": _model_version(model)}
    manifest = export_evidence(repo_root, period, out, generation=generation,
                               fleet_config=fleet_config)
    complete = manifest["completeness"]["population_complete"]
    if not complete:
        print(f"census incomplete ({manifest['completeness']['incomplete_reason']}): wrote "
              f"{out / 'manifest.json'} without changes.jsonl", file=sys.stderr)
    reconciled = manifest["reconciliation"]["reconciliation_complete"]
    if not reconciled:
        print(f"commit reconciliation incomplete ({manifest['reconciliation']['incomplete_reason']}): "
              f"wrote {out / 'manifest.json'} without unlinked_commits.jsonl", file=sys.stderr)
    return 0 if complete and reconciled else 1


if __name__ == "__main__":
    sys.exit(main())
