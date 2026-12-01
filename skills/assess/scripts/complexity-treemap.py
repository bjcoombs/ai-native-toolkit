# /// script
# requires-python = ">=3.12"
# dependencies = [
#     # Pinned to an EXACT version. lizard produces the per-function cyclomatic
#     # complexity that drives the treemap hue and the regression baseline; a
#     # floating version could shift complexity-stats.json between runs and move
#     # the regression gate with no change in the assessed tree (the same risk
#     # ci_workflow.py pins scc against). The captured version is stamped into
#     # complexity-stats.json (`lizard_version`) so a diff can detect a change.
#     "lizard==1.23.0",
#     "squarify",
#     "matplotlib",
#     "numpy",
# ]
# ///
"""
complexity-treemap.py - Codecov-style hotspot treemap for any folder.

Each rectangle is one file, grouped by folder. The combined view encodes
three signals on one canvas (Adam Tornhill "hotspot" pattern, CodeScene-
style saturation):

  - Size        -> estimated tokens (~chars/4; the keyhole size unit. LOC is
                   kept in the hover tooltip). LOC undercounts dense/wide files
                   and overcounts sparse code; tokens track context burden.
  - Hue         -> cyclomatic complexity (dark red = complex, pale = simple;
                   colour-blind-safe OrRd ramp, no red-green)
  - Saturation  -> recent git churn (vivid = active, grey = stable)

Vivid red = complex AND actively changing = highest migration risk.
Faded grey = code that hasn't moved lately, regardless of complexity.

Scoring tiers (size + complexity):
  1. lizard    -> real per-function cyclomatic complexity (Java, Python, JS,
                  TS, Go, C/C++, C#, Scala, Kotlin, Ruby, Swift, Rust, PHP).
  2. scc       -> keyword-heuristic complexity, covers 200+ languages.
                  Skipped for files lizard already scored. Optional.
     Dart files scc scored also get an approximate per-function breakdown
     from lib/complexity/dart_complexity.py (the `dart-scanner` backend), since lizard
     has no Dart reader.

Churn window auto-widens (12mo -> 24mo -> 5y -> all-time) until at least
10% of files have any activity. If the path isn't inside a git repo, the
saturation signal is dropped and files render fully vivid.

The hue and saturation gradients are independently capped at the 95th
percentile when the distribution has wild outliers (max > 5x p95);
otherwise the full max-of-data range is used so small/well-behaved data
sees the full gradient.

Output is a single self-contained SVG with hover tooltips on every block
(file path, estimated tokens, LOC, complexity, recent commit count). Pass
--labels to also annotate large blocks with text.

Build artifacts (main.dart.js, *.min.js, *.bundle.js, *.map, files under
node_modules/dist/build/.next/.nuxt/etc.) and generated code (*.pb.go,
*.connect.go, *_pb.ts, wire_gen.go, zz_generated_*.go, *.freezed.dart,
*.designer.cs, etc.), generated test reports (Playwright html-report/,
Lighthouse, ZAP, *.jsonl under a nested fixtures/) and SVG images, which scc
scores as XML (#1232), are filtered by default
so compiled bundles and protoc-emitted bindings don't dominate the "most
complex" lists with code nobody wrote by hand. If a single remaining file
still holds >30% of total LOC, a warning prints to stderr naming it dominant,
and a likely build artifact only on content evidence; if the 5 largest files are
all scc-scored data files with complexity 0, a hint names
.assess/config.toml as the place to exclude them. Pass --include-artifacts
to disable the filter entirely.

Usage:
    uv run skills/assess/scripts/complexity-treemap.py <path> [-o out.svg] [--labels] [--include-artifacts]
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import math
import shutil
import sys
import uuid
from collections.abc import Callable, Sequence
from datetime import datetime
from pathlib import Path

# Shared layout/SVG primitives and churn machinery live in lib/ so the code
# heatmap, the docs heatmap, and the Layer 0 staleness metric reuse one
# implementation. Only the colour mapping differs per heatmap and stays local.
sys.path.insert(0, str(Path(__file__).resolve().parent))
# Without uv the PEP 723 dependencies may be absent: print the
# install line and exit 1 before the first third-party import, not a traceback (#752).
from lib.tool_lookup import require_packages
require_packages((("lizard", "lizard==1.23.0"), ("squarify", "squarify"), ("matplotlib", "matplotlib"), ("numpy", "numpy")))
import lizard
import matplotlib.pyplot as plt
import numpy as np
from lib.assess_config import resolve_excludes
from lib.class_sizes import loc_by_class
from lib.plugin_version import read_version
from lib.complexity.dart_complexity import BACKEND_NAME as DART_BACKEND, dart_function_scores
from lib.complexity.generated_files import GENERATED_NAME_PATTERNS, artifact_evidence, generated_reason
from lib.history.git_churn import churn_is_degenerate, git_churn_scores, pick_churn_window, rename_paths
from lib.run.run_scope import Scope, resolve_scope
from lib.run_context_types import (
    Distribution, FnCcnBlock, GeneratedExclusion, KeyholeBudget,
    ScoredHotspotRow, SizeBlock, SubtreeTokens,
)
from lib.complexity import scc_scan
from lib.complexity.scc_coverage import (
    DATA_LANGUAGES, backend_by_language, complexity_unreliable, file_level_by_language,
)
from lib.complexity.stats_rows import code_band, file_ccn_rows, top_lists
from lib.complexity.treemap_render import (
    ColoredFile, Rect, Rgba, adaptive_cap, blend_to_grey, build_tree, churn_window_of, layout, plural, write_svg,
)


EXCLUDE_DIRS = {".git", "node_modules", "dist", "build", "target", "vendor",
                ".venv", "venv", "__pycache__", ".gradle", ".idea", ".mvn",
                "worktree", ".understand-anything", ".obsidian",
                ".taskmaster", ".claude",
                # /assess's own output, else a prior run-context.json (often
                # 2,000+ LOC) is scored on every re-run; and mutmut 3's local
                # mutants/ tree, copies of sources and tests counted twice.
                ".assess", "mutants",
                # modern web framework build outputs
                ".next", ".nuxt", ".output", ".svelte-kit", ".astro",
                "out", "coverage", "htmlcov",
                # iOS/Xcode
                "Pods", "DerivedData",
                # Flutter web build output (lives under web/ or public/)
                "flutter_assets",
                # Playwright HTML test reports: a few lines holding a base64
                # bundle, committed under web/public/tests/... they took the
                # largest treemap blocks on a real repo (issue #336)
                "html-report", "playwright-report"}

# Filenames that match these glob patterns are treated as build artifacts
# or generated code and excluded from scoring. Two motivations:
#   - Compiled bundles (main.dart.js etc.) eat 78% of LOC and skew
#     every percentile (see PR #12).
#   - Generated bindings (.pb.go, *_pb.ts etc.) dominate "most complex"
#     lists with machine-emitted switch statements and getters that
#     nobody wrote by hand (see meridian PR #2212 - 8/10 most-complex
#     files were protobuf bindings).
# Files that match no glob but declare themselves generated (a header marker)
# or carry payload-length lines are caught by content in `collect`, via
# lib.complexity.generated_files, and listed in the stats file's `excluded_generated`.
# Pass --include-artifacts to disable.
EXCLUDE_FILE_PATTERNS = [
    # --- build artifacts ---
    # Minified / bundled JS-CSS
    "*.min.js", "*.min.mjs", "*.min.css",
    "*.bundle.js", "*.bundle.mjs", "*.bundle.css",
    "*.chunk.js", "*.chunk.mjs",
    "*-bundle.js", "*-min.js",
    # Sourcemaps and build metadata
    "*.map", "*.tsbuildinfo",
    # Flutter web outputs. `--web-renderer canvaskit` always emits the
    # canvaskit/skwasm runtime bundles (framework code, churn=1, not source);
    # basename globs catch them wherever the build nests them
    # (e.g. canvaskit/chromium/canvaskit.js).
    "main.dart.js", "flutter_service_worker.js", "flutter.js",
    "canvaskit.js", "skwasm*.js",
    # PWA / service worker stubs
    "service-worker.js", "sw.js", "workbox-*.js",

    # --- generated code ---
    # Go protobuf / gRPC / grpc-gateway / Connect
    "*.pb.go", "*_grpc.pb.go", "*.pb.gw.go", "*.connect.go",
    # JS/TS protobuf / Connect (buf, ts-proto, protoc-gen-grpc-web)
    "*_pb.ts", "*_pb.d.ts", "*_pb.js",
    "*_connect.ts", "*_connect.d.ts", "*_connect.js",
    # Python protobuf
    "*_pb2.py", "*_pb2_grpc.py",
    # C++ protobuf
    "*.pb.cc", "*.pb.h",
    # Go generators (wire, controller-gen, mockgen, bindata)
    "*.gen.go", "*.generated.go",
    # Any-language generator naming, and Supabase/GraphQL codegen outputs
    # (`supabase gen types` writes database.types.ts).
    *GENERATED_NAME_PATTERNS,
    "wire_gen.go",
    "zz_generated_*.go",
    "bindata.go", "bindata_assetfs.go",
    # .NET designer / source generators
    "*.designer.cs", "*.g.cs", "*.g.i.cs",
    # Dart/Flutter codegen (freezed, json_serializable, riverpod, get_it)
    "*.freezed.dart", "*.g.dart", "*.gr.dart", "*.config.dart",

    # --- generated test-tool reports ---
    # Lighthouse and OWASP ZAP output committed beside the tests (issue #336).
    # `zap-report.*` is ZAP's default report name in every output format; the
    # underscore spelling is pinned to report formats so a hand-written
    # `zap_report.py` that runs the scan stays scored.
    "lighthouse-report.html", "lighthouse-results.json",
    "zap-report.*",
    "zap_report.html", "zap_report.json", "zap_report.xml", "zap_report.md",
    # --- images scc reads as text (#1232): a committed diagram is not source ---
    "*.svg",
]

# Path-aware defaults: (directory name, basename glob). A file matches when the
# glob fits its basename and the directory name is one of its parent
# directories below the repo root. A same-named directory at the top level
# does not count: a bare top-level `fixtures/` often holds hand-kept reference
# data, while a nested `fixtures/` (`test/fixtures/`, `mcp/test/fixtures/`)
# holds recorded tool output. Path-aware like `EXCLUDE_PATH_SEQUENCES` in
# lib/docs/doc_graph.py, but broader: any `fixtures` component below the top level
# matches, whatever its parent, since recorded JSONL sits under `mcp/test/`,
# `src/` or `e2e/` as often as under `tests/`.
EXCLUDE_NESTED_PATH_PATTERNS: tuple[tuple[str, str], ...] = (
    # Recorded JSONL fixtures (API captures, event logs), issue #336.
    ("fixtures", "*.jsonl"),
)


def _is_build_artifact(rel: Path) -> bool:
    """True if repo-relative ``rel`` matches an EXCLUDE_FILE_PATTERNS glob
    (basename match) or an EXCLUDE_NESTED_PATH_PATTERNS rule."""
    name = rel.name
    if any(fnmatch.fnmatch(name, pat) for pat in EXCLUDE_FILE_PATTERNS):
        return True
    nested_dirs = rel.parts[1:-1]
    return any(
        d in nested_dirs and fnmatch.fnmatch(name, pat)
        for d, pat in EXCLUDE_NESTED_PATH_PATTERNS
    )


def _is_user_excluded(rel: Path, extra_dirs: set[str],
                      extra_patterns: list[str]) -> bool:
    """True if `rel` matches a user-supplied exclude (CLI `--exclude` or
    `.assess/config.toml`).

    `extra_dirs` is matched exactly against any path component (mirrors how
    `EXCLUDE_DIRS` works). `extra_patterns` is matched as a basename glob
    (mirrors `EXCLUDE_FILE_PATTERNS`).
    """
    if extra_dirs and any(part in extra_dirs for part in rel.parts):
        return True
    if extra_patterns and any(
        fnmatch.fnmatch(rel.name, pat) for pat in extra_patterns
    ):
        return True
    return False


def lizard_scores(
    root: Path, include_artifacts: bool = False,
    extra_exclude_dirs: set[str] | None = None,
    extra_exclude_patterns: list[str] | None = None,
    fn_names: dict[Path, str] | None = None,
) -> dict[Path, tuple[int, float, list[float]]]:
    """Return ``{abs_path: (loc, ccn_sum, fn_ccns)}`` for scoreable files.

    ``fn_names``, when a dict, receives the name of each file's worst function
    (the first with the highest ccn) for every file with at least one function.

    Two distinct complexity signals come out of lizard, and conflating them is
    exactly the failure mode issue #58 reported:

    - ``ccn_sum`` - the **file-level aggregate** (sum of every function's
      cyclomatic complexity). This is the treemap's hue and the composite
      hotspot score's complexity axis. It is NOT comparable to a per-function
      linter threshold like ``cyclop: 15``; a file of twelve simple functions
      can sum past 100 without any single function violating anything.
    - ``fn_ccns`` - the **per-function** values. ``max(fn_ccns)`` is the worst
      single function and is what a per-function linter threshold actually
      gates. ``write_stats`` carries both so the report can say "ccn 136
      aggregate; worst function 13, under the 15 threshold" instead of
      mislabelling the aggregate as a per-function violation.
    """
    extra_dirs = extra_exclude_dirs or set()
    extra_pats = extra_exclude_patterns or []
    scores: dict[Path, tuple[int, float, list[float]]] = {}
    for f in lizard.analyze(paths=[str(root)], exclude_pattern=[]):
        path = Path(f.filename).resolve()
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if not include_artifacts and _is_build_artifact(rel):
            continue
        if _is_user_excluded(rel, extra_dirs, extra_pats):
            continue
        fn_ccns = [float(fn.cyclomatic_complexity) for fn in f.function_list]
        ccn_sum = sum(fn_ccns) or 1.0
        scores[path] = (f.nloc, float(ccn_sum), fn_ccns)
        if fn_names is not None and fn_ccns:
            fn_names[path] = f.function_list[fn_ccns.index(max(fn_ccns))].name
    return scores


def scc_scores(
    root: Path, include_artifacts: bool = False,
    extra_exclude_dirs: set[str] | None = None,
    extra_exclude_patterns: list[str] | None = None,
    languages: dict[Path, str] | None = None,
) -> dict[Path, tuple[int, float]]:
    """Return ``{abs_path: (loc, complexity)}`` for the files scc scores.

    ``languages``, when a dict, receives scc's per-language ``Name`` (``JSON``,
    ``YAML``, ``Python``) for every returned path.
    """
    if shutil.which("scc") is None:
        return {}
    extra_dirs = extra_exclude_dirs or set()
    extra_pats = extra_exclude_patterns or []
    # scc skips the excluded dirs at scan time (--exclude-dir). In a git repo it
    # reads past .gitignore and the tracked list filters instead (#1772).
    tracked = scc_scan.tracked_under(root)
    payload = scc_scan.walk(root, EXCLUDE_DIRS | extra_dirs, tracked is not None)
    if payload is None:
        return {}
    scores: dict[Path, tuple[int, float]] = {}
    for lang_block in payload:
        for f in lang_block.get("Files", []):
            path = Path(f["Location"]).resolve()
            try:
                rel = path.relative_to(root)
            except ValueError:
                continue
            if tracked is not None and path not in tracked:
                continue
            if not include_artifacts and _is_build_artifact(rel):
                continue
            # scc honoured extra_dirs at the --exclude-dir level, but
            # exclude_patterns are basename-only so we filter them here.
            if _is_user_excluded(rel, set(), extra_pats):
                continue
            scores[path] = (int(f["Code"]), float(f["Complexity"]))
            if languages is not None:
                languages[path] = str(lang_block.get("Name", ""))
    return scores


def _git_not_found_warning(root: Path) -> None:
    print(
        f"warning: no git history found for {root}\n"
        "         (path may not be a git repo, or the repo is "
        "empty / has a broken HEAD).\n"
        "         Rendering pure complexity (no saturation signal). "
        "If your code lives in a subdirectory\n"
        "         that IS a git repo (e.g. a -main subfolder), point "
        "the path at that.",
        file=sys.stderr,
    )


def _add_dart_scores(files: list[tuple[Path, int, float, str]],
                     fn_ccn_by_path: dict[Path, list[float]],
                     fn_names: dict[Path, str] | None,
                     fn_backends: dict[Path, str] | None) -> None:
    """Give scc-scored ``.dart`` files the approximate per-function breakdown.

    lizard has no Dart reader, so scc scores Dart at file level only; the
    ``dart-scanner`` backend (lib/complexity/dart_complexity.py) fills ``fn_ccn_by_path``,
    the worst function's name and the backend name for each such file.
    """
    for path, _loc, _metric, src in files:
        if src != "scc" or path.suffix != ".dart":
            continue
        fn_ccns, worst = dart_function_scores(path)
        if not fn_ccns:
            # No function found: the file stays scc-only, so a Dart file with
            # decision points and no breakdown keeps backend_by_language null.
            continue
        fn_ccn_by_path[path] = fn_ccns
        if fn_names is not None and worst is not None:
            fn_names[path] = worst
        if fn_backends is not None:
            fn_backends[path] = DART_BACKEND


def collect(root: Path, by: str = "complexity",
            include_artifacts: bool = False,
            extra_exclude_dirs: set[str] | None = None,
            extra_exclude_patterns: list[str] | None = None,
            scope: Scope | None = None,
            excluded_generated: list[GeneratedExclusion] | None = None,
            scc_languages: dict[Path, str] | None = None,
            fn_names: dict[Path, str] | None = None,
            fn_backends: dict[Path, str] | None = None,
            read: set[Path] | None = None,
            ) -> tuple[list[tuple[Path, int, float, str]], str,
                       dict[Path, int] | None, str | None,
                       dict[Path, list[float]]]:
    """Returns (files, effective_by, aux_data, aux_label, fn_ccn_by_path).

    - files: [(path, loc, metric, source)] - metric depends on mode
    - effective_by: may differ from `by` if we fell back (e.g. no git)
    - aux_data: secondary per-file signal (hotspot mode only); None otherwise
    - aux_label: human label for aux signal in tooltips
    - fn_ccn_by_path: per-function cyclomatic-complexity lists for the files a
      per-function backend scored: lizard, and the approximate Dart scanner for
      scc-scored ``.dart`` files (scc reports file-level complexity with no
      function breakdown, so its other paths are absent here). Threaded to `write_stats` so the report can
      separate per-function violations from file-level aggregates (issue #58).

    `scope` (a `Scope` of folders under `root`, #1110) restricts scoring to them for
    `/assess <path>` monorepo scoping. The scan still roots at `root` so the
    config/exclude resolution and churn windowing are unchanged; the scored file
    list, dominance check, and churn axis then see only the subtree - so a scoped
    treemap carries no complexity or churn signal from a sibling directory. Omit
    it (the default) for a whole-repo run.

    `excluded_generated`, when a list, receives one ``{"path", "reason"}`` entry
    (repo-relative path) per file the content checks in lib.complexity.generated_files
    dropped: a generator header in the first lines (``generated-header``) or a
    payload-length average line (``long-lines``). ``include_artifacts`` skips
    those checks as it skips the filename globs.

    `scc_languages`, when a dict, receives scc's language name per scc-scored
    path (see `scc_scores`); `write_stats` uses it to split code from data.

    `fn_names`, when a dict, receives the worst function's name per path a
    per-function backend scored (see `lizard_scores`); `write_stats` writes it
    as each row's `max_fn_name`.

    `fn_backends`, when a dict, receives the backend name of every path scored
    by a backend other than lizard (`write_stats` defaults the rest to lizard).

    `read`, when a set, receives every path a backend returned, those with no
    code line included (`_scc_unread` counts none of them as unread).
    """
    lz = lizard_scores(
        root, include_artifacts=include_artifacts,
        extra_exclude_dirs=extra_exclude_dirs,
        extra_exclude_patterns=extra_exclude_patterns,
        fn_names=fn_names,
    )
    sc = scc_scores(
        root, include_artifacts=include_artifacts,
        extra_exclude_dirs=extra_exclude_dirs,
        extra_exclude_patterns=extra_exclude_patterns,
        languages=scc_languages,
    )
    files: list[tuple[Path, int, float, str]] = []
    fn_ccn_by_path: dict[Path, list[float]] = {}
    for path, (loc, ccn, fn_ccns) in lz.items():
        files.append((path, loc, ccn, "lizard"))
        fn_ccn_by_path[path] = fn_ccns
    for path, (loc, cx) in sc.items():
        if path not in lz:
            files.append((path, loc, cx, "scc"))
    (set() if read is None else read).update(lz, sc)
    files = [f for f in files if f[1] > 0]
    if scope is not None:
        files = [f for f in files if scope.contains(f[0])]
        fn_ccn_by_path = {p: v for p, v in fn_ccn_by_path.items() if scope.contains(p)}
    if not include_artifacts:
        kept: list[tuple[Path, int, float, str]] = []
        for f in files:
            reason = generated_reason(f[0])
            if reason is None:
                kept.append(f)
                continue
            fn_ccn_by_path.pop(f[0], None)
            if excluded_generated is not None:
                try:
                    rel = f[0].relative_to(root).as_posix()
                except ValueError:
                    rel = f[0].as_posix()
                excluded_generated.append({"path": rel, "reason": reason})
        files = kept
        if excluded_generated is not None:
            excluded_generated.sort(key=lambda e: e["path"])

    # After the scope and generated-file filters, so it reads only kept files.
    _add_dart_scores(files, fn_ccn_by_path, fn_names, fn_backends)

    effective_by = by
    aux_data: dict[Path, int] | None = None
    aux_label: str | None = None

    if by == "churn":
        churn = git_churn_scores(root, scope=scope, renames=rename_paths(root))
        if not churn:
            _git_not_found_warning(root)
            effective_by = "complexity"
        else:
            files = [(p, loc, float(churn.get(p, 0)), src)
                     for p, loc, _m, src in files]
    elif by == "hotspot":
        aux_data, aux_label = pick_churn_window(root, [f[0] for f in files])
        if aux_data is None:
            _git_not_found_warning(root)
            effective_by = "complexity"

    return files, effective_by, aux_data, aux_label, fn_ccn_by_path


def _scc_unread(root: Path, read: set[Path],
                include_artifacts: bool, extra_dirs: set[str],
                extra_patterns: list[str], scope: Scope | None) -> scc_scan.SccUnread | None:
    """Tracked files scc could score that this run did not, warning when any (#1772)."""
    def skip(path: Path, rel: Path) -> bool:
        if _is_user_excluded(rel, set(), extra_patterns) or (scope is not None and not scope.contains(path)):
            return True
        return not include_artifacts and (_is_build_artifact(rel) or generated_reason(path) is not None)
    block = scc_scan.unread(root, read, EXCLUDE_DIRS | extra_dirs, skip)
    if block is not None and block["files"] != 0:
        print(f"warning: not read by scc: {scc_scan.describe(block)}", file=sys.stderr)
    return block


DOMINANCE_WARN_THRESHOLD = 0.30  # one file >30% of total LOC = suspicious


def _warn_if_dominated_by_one_file(
    files: list[tuple[Path, int, float, str]],
) -> None:
    """If a single file is >30% of total LOC, report it as dominant.

    It is called a likely build artifact only when ``artifact_evidence`` finds
    a content signal (sourcemap, bundler banner, generator header, long
    lines). Size alone is not evidence: a hand-written browser content script
    can hold a third of a small extension (#1491).
    """
    if len(files) < 2:
        return
    total_loc = sum(f[1] for f in files)
    if total_loc == 0:
        return
    # `max` returns the first maximal element, so two files of equal LOC made
    # the named suspect depend on scanner emission order. The threshold is 30%,
    # so a tie at the top is reachable - two generated files of the same size
    # can each hold a third of the LOC. Ties break on the path, ascending, the
    # same shape the top-10 lists use (issue #426).
    biggest = min(files, key=lambda f: (-f[1], f[0].as_posix()))
    share = biggest[1] / total_loc
    if share < DOMINANCE_WARN_THRESHOLD:
        return
    evidence = artifact_evidence(biggest[0])
    detail = (f"likely a build artifact ({evidence}).\n         If so, add it to "
              ".gitignore and re-run." if evidence else
              "dominant, with no content evidence of build output.\n"
              "         If it is source, report the concentration; if it is "
              "tracked reference data,\n         exclude it in .assess/config.toml.")
    print(f"warning: one file holds {share:.0%} of scoreable LOC "
          f"({biggest[1]:,} of {total_loc:,}).\n"
          f"         {biggest[0].name} is {detail}", file=sys.stderr)


SCC_ONLY_HINT_TOP_N = 5  # the largest blocks a reader sees first


def _largest_first(
    files: list[tuple[Path, int, float, str]],
    size_of: Callable[[tuple[Path, int, float, str]], float],
    n: int,
) -> list[tuple[Path, int, float, str]]:
    """The ``n`` largest files by ``size_of``, ties broken on the path.

    Both callers pick "the biggest few" off the same file list and differ only
    in what they do when a path carries no token estimate, so ``size_of`` is
    passed in rather than branched on here. Ties break on the path, ascending,
    under the plain byte ordering the top-10 lists use: without it the set
    followed scanner emission order, so a tied boundary could show a different
    few on two runs of the same commit - silencing the scc-only hint on one run
    and not the next, and changing the biggest-files summary an agent reads
    (issue #426). Every path shares the scan root, so ordering on the absolute
    posix path is the same order as on the repository-relative one.
    """
    return sorted(files, key=lambda f: (-size_of(f), f[0].as_posix()))[:n]


def _hint_if_largest_files_scc_only(
    files: list[tuple[Path, int, float, str]],
    tokens: dict[Path, int],
    languages: dict[Path, str],
    n: int = SCC_ONLY_HINT_TOP_N,
) -> None:
    """Hint at config excludes when the ``n`` largest files by estimated tokens
    are all scc-scored data files (``DATA_LANGUAGES``) with complexity 0.

    No single file need pass the dominance threshold for the treemap's biggest
    blocks to be data an agent never edits (issue #336). Scoped to data
    languages because scc also reports complexity 0 for Markdown, HTML and CSS:
    on a docs-first repository those blocks are the deliverable, and advising
    to exclude them would be wrong. Silent below ``n`` files and when any of
    the ``n`` is lizard-scored, carries complexity, or is not a data language.
    """
    if len(files) < n:
        return
    # Falls back to the file's loc when a path carries no token estimate.
    largest = _largest_first(files, lambda f: tokens.get(f[0], f[1]), n)
    if any(f[3] != "scc" or f[2] > 0
           or languages.get(f[0]) not in DATA_LANGUAGES for f in largest):
        return
    names = ", ".join(f[0].name for f in largest)
    print(
        f"hint: the {n} largest files by estimated tokens are all data files "
        f"(JSON / YAML / JSONL)\n"
        f"      scored by scc with complexity 0: {names}.\n"
        f"      If agents never edit them, add their directories or globs to "
        f".assess/config.toml\n"
        f"      (`exclude_dirs` / `exclude_patterns`) and re-run.",
        file=sys.stderr,
    )


# Survivor-density overlay thresholds. A file whose mutation survivor density
# (survivors / mutants, from the test_pressure block) clears these stops
# rendering as safe green: >30% gets a diagonal hatch, >50% a cross-hatch.
SURVIVOR_DIAG_THRESHOLD = 0.30
SURVIVOR_CROSS_THRESHOLD = 0.50


def _hatch_for_density(density: float | None) -> str:
    """Map a survivor density to a hatch level. "" when below threshold or
    unknown - so absent/empty data silently renders no overlay."""
    if density is None:
        return ""
    if density > SURVIVOR_CROSS_THRESHOLD:
        return "cross"
    if density > SURVIVOR_DIAG_THRESHOLD:
        return "diag"
    return ""


def _survivor_overrides(
    files: list[tuple[Path, int, float, str]],
    survivor_density: dict[Path, float] | None,
) -> dict[Path, dict[str, str]]:
    """Build the per-file Node overrides (``{path: {"hatch": ...}}``) for the
    survivor-density overlay. Keys in ``survivor_density`` are matched against
    each file's resolved path (``files[i][0]``). Returns an empty dict when no
    data is supplied or nothing clears the threshold - the caller treats that
    as "no overlay"."""
    if not survivor_density:
        return {}
    overrides: dict[Path, dict[str, str]] = {}
    for f in files:
        hatch = _hatch_for_density(survivor_density.get(f[0]))
        if hatch:
            overrides[f[0]] = {"hatch": hatch}
    return overrides


def _aux_cap(files: list[tuple[Path, int, float, str]],
             aux_data: dict[Path, int] | None) -> tuple[float, str]:
    """The saturation cap and its kind; (1.0, "") when there is no aux axis."""
    if aux_data is None:
        return 1.0, ""
    return adaptive_cap([float(aux_data.get(f[0], 0)) for f in files])


def _colour_files(files: list[tuple[Path, int, float, str]],
                  cmap: Callable[[float], Rgba], cap: float,
                  aux_data: dict[Path, int] | None, aux_cap: float) -> list[ColoredFile]:
    """Append each file's fill: hue from its metric, greyed by its aux value."""
    files_colored: list[ColoredFile] = []
    for f in files:
        # Floor the ramp at 0.12 so the calm (low-complexity) end is a visible
        # pale orange, not near-white that washes out against the white canvas.
        base = cmap(0.12 + 0.88 * min(f[2] / cap, 1.0))
        if aux_data is not None:
            aux_val = float(aux_data.get(f[0], 0))
            color = blend_to_grey(base, aux_val / aux_cap)
        else:
            color = base
        files_colored.append((f[0], f[1], f[2], f[3], color))
    return files_colored


def _print_axes(files: list[tuple[Path, int, float, str]], metric_label: str,
                cap: float, cap_kind: str, *, churn_degenerate: bool,
                aux_data: dict[Path, int] | None, aux_label: str | None,
                aux_cap: float, aux_cap_kind: str) -> None:
    """One console line per colour axis: the hue range and cap, then the
    saturation range and cap (or why the saturation axis is inactive)."""
    mx = float(max(f[2] for f in files)) if files else 0.0
    print(f"hue: {metric_label}; range 0-{mx:.0f}; "
          f"cap {cap:.0f} ({cap_kind})")
    if churn_degenerate:
        print("saturation: churn signal flat (degenerate history - every file "
              "~1 commit); axis inactive, rendering pure complexity.")
    elif aux_data is not None:
        aux_max = max((float(aux_data.get(f[0], 0)) for f in files),
                       default=0.0)
        print(f"saturation: {aux_label}; range 0-{aux_max:.0f}; "
              f"cap {aux_cap:.0f} ({aux_cap_kind})")


def _print_biggest(files: list[tuple[Path, int, float, str]], root: Path,
                   tokens: dict[Path, int], metric_label: str,
                   aux_data: dict[Path, int] | None, aux_label: str | None) -> None:
    """The five files with the most estimated tokens, which dominate the layout."""
    # Counts a path with no token estimate as 0, unlike the scc-only hint.
    biggest = _largest_first(files, lambda f: tokens.get(f[0], 0), 5)
    if not biggest:
        return
    print("biggest files (estimated tokens dominate layout):")
    for path, loc, metric, src in biggest:
        try:
            rel = path.relative_to(root)
        except ValueError:
            rel = path
        aux_str = ""
        if aux_data is not None:
            aux_str = f"  {aux_label} {aux_data.get(path, 0):>4d}"
        print(f"  {tokens.get(path, 0):>9,} est.tok  {loc:>7} loc  "
              f"{metric_label} {metric:>5.0f}{aux_str}  [{src:6}]  {rel.as_posix()}")


def render(files: list[tuple[Path, int, float, str]],
           root: Path, out_path: Path, title: str,
           show_labels: bool = False,
           by: str = "complexity",
           aux_data: dict[Path, int] | None = None,
           aux_label: str | None = None,
           survivor_density: dict[Path, float] | None = None,
           tokens_by_path: dict[Path, int] | None = None,
           churn_degenerate: bool = False) -> None:
    metric_label = "commits" if by == "churn" else "ccn"
    cap, cap_kind = adaptive_cap([f[2] for f in files])
    # OrRd (ColorBrewer): colour-blind-safe sequential ramp, pale = simple ->
    # dark red = complex. Avoids the red-green of RdYlGn (the most common CVD).
    cmap = plt.get_cmap("OrRd")

    # Degenerate churn = a flat saturation axis (every file ~1 commit), which
    # would render as uniform full-saturation and read as a live signal. Drop it:
    # the blocks render fully vivid (pure complexity), matching the no-git path,
    # and the one-line summary below states the axis is inactive rather than
    # legending a meaningless gradient.
    if churn_degenerate:
        aux_data = None

    aux_cap, aux_cap_kind = _aux_cap(files, aux_data)
    files_colored = _colour_files(files, cmap, cap, aux_data, aux_cap)

    # Block area is estimated tokens (the keyhole size unit), not LOC: size_by
    # overrides the layout area per file while each leaf keeps its real LOC for
    # the tooltip. Falls back to LOC area when no token map is supplied.
    tokens = (tokens_by_path if tokens_by_path is not None
              else est_tokens_by_path(files))
    overrides = _survivor_overrides(files, survivor_density)
    tree = build_tree(files_colored, root, aux_data, (aux_label or "") if aux_data else "",
                      node_overrides=overrides or None, size_by=tokens)
    W, H = 1600.0, 1000.0
    rects: list[Rect] = []
    layout(tree, 0, 0, W, H, rects)

    write_svg(rects, root, W, H, out_path, show_labels, metric_label, show_survivor_legend=bool(overrides),
              churn_window=churn_window_of(by, aux_label if aux_data else None))

    print(f"wrote {out_path}  ({len(files)} {plural(len(files), 'file')}, "
          f"{sum(1 for f in files if f[3] == 'lizard')} lizard, "
          f"{sum(1 for f in files if f[3] == 'scc')} scc)")
    _print_axes(files, metric_label, cap, cap_kind,
                churn_degenerate=churn_degenerate, aux_data=aux_data,
                aux_label=aux_label, aux_cap=aux_cap, aux_cap_kind=aux_cap_kind)
    _print_biggest(files, root, tokens, metric_label, aux_data, aux_label)


# Artifact schema version for complexity-stats.json - the run_id provenance
# schema (distinct from STATS_SCHEMA_VERSION below, which versions the stats
# *layout* for diff comparability). Mirrors lib/artifact_schema.py's
# ARTIFACT_SCHEMA_VERSION, which assess_core stamps on run-context.json; the
# treemap keeps its own copy of the constant.
# test_complexity_treemap asserts the two stay equal.
ARTIFACT_SCHEMA_VERSION = "1.46.0"


def _new_run_id() -> str:
    """A unique id for this stats emission: sortable wall-clock stamp + random
    suffix (``YYYYMMDDHHMMSS-<8 hex>``), so each complexity-stats.json is
    traceable to the run that wrote it."""
    return f"{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8]}"


def _read_plugin_version() -> str:
    """Read the plugin version from .claude-plugin/plugin.json.

    plugin.json lives three directories up from this script:
        scripts/complexity-treemap.py -> scripts/ -> skills/assess/ -> skills/ -> repo root
    Stamped into the stats sidecar so a later run can detect when its prior
    snapshot came from a differently-filtered plugin and suppress a misleading
    diff (filter-mismatched "graduated" ghosts). The standalone skill has no
    plugin.json and reads its build's version file instead (lib.plugin_version,
    #1166). Returns "unknown" if neither holds one.
    """
    return read_version(Path(__file__).resolve().parents[3] / ".claude-plugin" / "plugin.json")


# Version of the complexity-stats.json layout the diff compares. A cross-run
# diff is only trustworthy when both snapshots share this schema; a bump here
# is a structural change to the sidecar shape (a metric added/removed/redefined)
# that voids the diff against an older snapshot until the next clean run
# re-seeds the baseline (lib.complexity.diff_reliability._diff_is_reliable reads it).
STATS_SCHEMA_VERSION = 9  # 2: generated-file content excludes + excluded_generated
                          # 3: generated test-report excludes + loc/est_tokens max_code/max_data
                          # 4: fn_ccn.source list + backend_by_language, rows max_fn_name
                          # 5: dart-scanner fills max_fn_ccn for Dart rows, moving their score
                          # 6: files key, every scored file's {path, ccn} (#556)
                          # 7: complexity_unreliable, scc-only files with implausibly low ccn (#590)
                          # 8: loc_by_class, the size split by path class (#820)
                          # 9: code_band, fn_ccn.file_level_by_language, *.svg dropped (#1232-5)

# Per-function complexity backends, by name, with whether their counts are
# approximate. `fn_ccn.source` in the stats file lists the ones that scored a
# file in the run; a path's backend defaults to lizard (see `write_stats`).
FN_BACKENDS = {"lizard": False, DART_BACKEND: True}


def _lizard_version() -> str:
    """Capture the installed lizard version at runtime.

    lizard exposes no ``__version__`` attribute, so the version comes from the
    installed-package metadata. Stamped into complexity-stats.json so a later
    run can tell that the complexity backend moved (a lizard release can shift
    cyclomatic scores) and flag the diff against the prior snapshot as not
    comparable. Returns "unknown" if the metadata can't be read.
    """
    try:
        from importlib.metadata import version
        return version("lizard")
    except Exception:
        # Defensive: a metadata quirk must never fail the scan, only the stamp.
        return "unknown"


def _tool_versions(files: list[tuple[Path, int, float, str]]) -> dict[str, str]:
    """Map the complexity backends that scored this run to their versions.

    Always carries ``lizard``; adds ``scc`` only when at least one file was
    scored by scc (the sidecar's own ``scoring_coverage`` is the source of that
    truth), so the version set matches the tools that actually shaped the data.
    """
    versions: dict[str, str] = {"lizard": _lizard_version()}
    if any(f[3] == "scc" for f in files):
        scc_v = scc_scan.version()
        if scc_v is not None:
            versions["scc"] = scc_v
    return versions


# Weight of the per-function worst case in the hotspot composite. The effective
# complexity is a weighted geometric mean of the file aggregate and the file's
# worst single function, leaning toward the per-function offender (issue #115).
PER_FUNCTION_WEIGHT = 0.7

# Token estimation. /assess measures the keyhole in tokens, not lines: LOC
# undercounts dense/wide files (long identifiers, comments, data tables, prose)
# and overcounts sparse code. A treemap and a ranking need only *relative* size,
# so the standard ~4-chars-per-token heuristic is visually and ordinally
# equivalent to a real tokenizer while staying deterministic, dependency-free,
# and model-agnostic (a tokenizer is model-specific - OpenAI != Claude - and
# adds a reproducibility caveat). Always labelled "estimated tokens": an honest
# stable estimate, never an exact count.
CHARS_PER_TOKEN = 4

# A subtree (or single file) above this many estimated tokens no longer fits one
# context-window keyhole - the literal "does the relevant slice fit?" measure.
# An estimate, labelled as such; a documented default, not a model-exact limit.
CONTEXT_WINDOW_BUDGET_TOKENS = 200_000


def est_token_count(path: Path, loc: int) -> int:
    """Estimated token count for one file: ``ceil(len(text) / 4)``.

    Reads the file text and applies the ~4-chars-per-token heuristic. On an
    unreadable file (binary, vanished, decode error) it falls back to ``loc`` -
    a conservative floor that can't inflate a benign file's rank. Always >= 1 so
    a file never has zero area.
    """
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, ValueError):
        return max(1, loc)
    return max(1, math.ceil(len(text) / CHARS_PER_TOKEN))


def est_tokens_by_path(
    files: list[tuple[Path, int, float, str]],
) -> dict[Path, int]:
    """``{path: est_tokens}`` for the already-filtered scoreable files.

    Called after the artifact filter (``collect``), so a minified/generated
    bundle that never reaches the treemap never contributes to the token totals
    or the keyhole budget either.
    """
    return {f[0]: est_token_count(f[0], f[1]) for f in files}


def _keyhole_budget_rollup(
    tokens: dict[Path, int], root: Path,
    budget: int = CONTEXT_WINDOW_BUDGET_TOKENS,
) -> KeyholeBudget:
    """Roll per-file estimated tokens into the keyhole-budget finding.

    Reports the repo total and how many individual files / top-level subtrees
    exceed one context-window budget - the most on-thesis signal /assess emits:
    "does the relevant slice fit one keyhole?". The budget is an estimate
    (char-based tokens against a documented default), labelled as such.
    """
    total = sum(tokens.values())
    files_over = sum(1 for t in tokens.values() if t > budget)
    subtree_totals: dict[str, int] = {}
    for path, t in tokens.items():
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        # First path component: a top-level file maps to itself, anything under
        # a directory maps to that directory.
        top = rel.parts[0] if rel.parts else rel.name
        subtree_totals[top] = subtree_totals.get(top, 0) + t
    # Sort the (name, tokens) pairs before building the dicts, so the key reads
    # an int rather than a value of the mixed-type row.
    over_subtrees: list[SubtreeTokens] = [
        {"path": name, "est_tokens": tot}
        for name, tot in sorted(subtree_totals.items(), key=lambda kv: -kv[1])
        if tot > budget
    ]
    return {
        "total": total,
        "budget": budget,
        "budget_basis": "estimate (~4 chars/token, documented default)",
        "chars_per_token": CHARS_PER_TOKEN,
        "files_over_budget": files_over,
        "subtrees_over_budget": len(over_subtrees),
        "over_budget_subtrees": over_subtrees[:10],
    }


def _effective_ccn(ccn: float, max_fn_ccn: float | None) -> float:
    """Complexity used to rank hotspots, re-weighted toward the worst function.

    The treemap hue and the ``ccn`` field stay file-aggregate, but the hotspot
    composite ranks on this value instead. For class-per-file languages
    (Java/Kotlin/C#) a broad coordinator class spreads complexity across many
    small methods, so its aggregate over-ranks it above a genuinely complex
    single method living in a leaner file (issue #115: an aggregate-107 / worst-
    function-14 coordinator out-ranked a ccn-28 DAO method). Blending toward
    ``max_fn_ccn`` corrects that.

    For a lizard file ``max_fn_ccn <= ccn`` by construction (it is the largest
    term of the sum). A Dart file takes ``ccn`` from scc and ``max_fn_ccn`` from
    the Dart scanner, whose counting rules differ (scc skips ``case``, ``catch``
    and the per-function +1), so ``max_fn_ccn`` is clamped to ``ccn`` and the
    effective value never exceeds the aggregate. For single-function-dominant
    files (Python/Go, where ``max_fn_ccn`` is at or near the aggregate) the blend
    collapses back to the aggregate, so their ranking is unchanged. Files with no
    function breakdown (``max_fn_ccn is None``) keep the raw aggregate.
    """
    if max_fn_ccn:
        max_fn_ccn = min(max_fn_ccn, ccn)
    if not max_fn_ccn:  # None (no breakdown) or 0 -> no usable signal
        return ccn
    w = PER_FUNCTION_WEIGHT
    return float(max_fn_ccn ** w * ccn ** (1.0 - w))


def _pct(values: Sequence[float], q: float) -> float:
    return float(np.percentile(values, q)) if values else 0.0


def _distribution(values: Sequence[float]) -> Distribution:
    """``{p50, p95, max}`` of ``values``; every field 0.0 when empty."""
    return {
        "p50": _pct(values, 50),
        "p95": _pct(values, 95),
        "max": float(max(values)) if values else 0.0,
    }


def _side_max(values: Sequence[float], is_data: list[bool], data: bool) -> float:
    """Largest of ``values`` on the code (``data=False``) or data side."""
    side = [v for v, d in zip(values, is_data) if d is data]
    return float(max(side)) if side else 0.0


def _size_block(values: Sequence[int], is_data: list[bool]) -> SizeBlock:
    """The ``loc`` / ``est_tokens`` block: distribution, code/data maxima, total."""
    return {
        **_distribution(values),
        "max_code": _side_max(values, is_data, False),
        "max_data": _side_max(values, is_data, True),
        "total": sum(values),
    }


def _rel_path(p: Path, root: Path) -> str:
    # Forward slashes on every host, matching `excluded_generated` (built
    # in `collect`), so assess_core can compare the two path sets on Windows.
    try:
        return p.relative_to(root).as_posix()
    except ValueError:
        return p.as_posix()


def _max_fn(fn_ccn_by_path: dict[Path, list[float]], path: Path) -> float | None:
    vals = fn_ccn_by_path.get(path)
    return float(max(vals)) if vals else None


def _scoring_coverage(files: list[tuple[Path, int, float, str]]) -> dict[str, int]:
    return {
        "lizard": sum(1 for f in files if f[3] == "lizard"),
        "scc": sum(1 for f in files if f[3] == "scc"),
    }


def _enrich_row(path: Path, loc: int, ccn: float, src: str, *,
                aux_data: dict[Path, int] | None,
                tokens: dict[Path, int], root: Path,
                fn_ccn_by_path: dict[Path, list[float]],
                fn_names: dict[Path, str]) -> ScoredHotspotRow:
    """One hotspot row, carrying the private ``_score`` ranking key."""
    churn = float(aux_data.get(path, 0)) if aux_data else 0.0
    est_tokens = tokens.get(path, est_token_count(path, loc))
    max_fn_ccn = _max_fn(fn_ccn_by_path, path)
    return {
        "path": _rel_path(path, root),
        "loc": int(loc),
        # Estimated tokens (~chars/4), the size unit the treemap blocks and
        # the hotspot composite use. `loc` is kept alongside (tooltip +
        # back-compat). An estimate, not a model-exact count.
        "est_tokens": int(est_tokens),
        # File-level aggregate (sum of per-function ccn). See `max_fn_ccn`
        # for the per-function worst case the linter threshold gates.
        "ccn": float(ccn),
        "ccn_basis": "file-aggregate",
        "max_fn_ccn": max_fn_ccn,
        # Name of the function whose ccn is max_fn_ccn; null with it.
        "max_fn_name": (fn_names.get(path)
                        if max_fn_ccn is not None else None),
        # Named `commits` to match what every consumer reads (stats_diff,
        # assess_core, the hotspot template). None when churn is unavailable
        # (no git), so a missing value is distinct from a real 0.
        "commits": int(churn) if aux_data else None,
        "source": src,
        # Ranked on the per-function-weighted effective complexity, recent
        # churn, AND context-window size - each sqrt-damped so the worst
        # keyhole (high on multiple axes) leads and no single axis can top
        # the list alone (issue #115 for the ccn re-weight; PRD 2026-06 for
        # the token axis). The `ccn`/`loc` fields above stay raw for the hue
        # and the Layer 3 comparison.
        "_score": math.sqrt(_effective_ccn(ccn, max_fn_ccn))
        * math.sqrt(1.0 + churn)
        * math.sqrt(est_tokens),
    }


def _fn_ccn_block(files: list[tuple[Path, int, float, str]],
                  fn_ccn_by_path: dict[Path, list[float]],
                  fn_backend_by_path: dict[Path, str] | None,
                  langs: dict[Path, str]) -> FnCcnBlock:
    """The per-function ``fn_ccn`` block of the stats sidecar."""
    backend_of = {p: (fn_backend_by_path or {}).get(p, "lizard")
                  for p in fn_ccn_by_path}
    # Per-function population, per-function backends only. Other scc paths are
    # absent from fn_ccn_by_path, so they don't contribute - the block
    # self-labels its sources so a reader knows what it omits.
    fn_population: list[float] = []
    for vals in fn_ccn_by_path.values():
        fn_population.extend(vals)

    backends_used = sorted({backend_of[f[0]] for f in files
                            if f[0] in backend_of})
    by_language = backend_by_language(files, langs, backend_of)
    return {
        "basis": "per-function",
        "source": [{"name": n, "approximate": FN_BACKENDS.get(n, False)}
                   for n in backends_used],
        "backend_by_language": dict(sorted(by_language.items())),
        "file_level_by_language": file_level_by_language(files, langs, backend_of),
        "function_count": len(fn_population),
        **_distribution(fn_population),
    }


def _provenance(files: list[tuple[Path, int, float, str]]) -> dict[str, object]:
    """Run-provenance keys that open the stats sidecar."""
    tool_versions = _tool_versions(files)
    return {
        # Run provenance: the artifact schema and a unique id for this emission
        # (distinct from schema_version below, which versions the stats layout).
        "artifact_schema_version": ARTIFACT_SCHEMA_VERSION,
        "run_id": _new_run_id(),
        "plugin_version": _read_plugin_version(),
        # Layout version of this sidecar. A cross-run diff is only comparable
        # when both snapshots share it (lib.complexity.diff_reliability._diff_is_reliable).
        "schema_version": STATS_SCHEMA_VERSION,
        # The complexity backends and their captured versions. A backend version
        # change can shift scores, so a later run flags the diff as not
        # comparable and names the tool. lizard is always present; scc only when
        # it scored files.
        "lizard_version": tool_versions["lizard"],
        **({"scc_version": tool_versions["scc"]} if "scc" in tool_versions else {}),
    }


def write_stats(files: list[tuple[Path, int, float, str]],
                aux_data: dict[Path, int] | None,
                aux_label: str | None,
                root: Path, out_path: Path,
                fn_ccn_by_path: dict[Path, list[float]] | None = None,
                tokens_by_path: dict[Path, int] | None = None,
                churn_degenerate: bool = False,
                excluded_generated: list[GeneratedExclusion] | None = None,
                languages_by_path: dict[Path, str] | None = None,
                fn_name_by_path: dict[Path, str] | None = None,
                fn_backend_by_path: dict[Path, str] | None = None,
                scc_unread: scc_scan.SccUnread | None = None) -> None:
    """Write a JSON stats sidecar summarising the treemap data.

    Consumed by the /assess skill: percentiles drive Layer 3 (linter) scoring,
    top hotspot lists become the named files in the actions table.
    Composite hotspot score = sqrt(effective_ccn) * sqrt(1 + commits) *
    sqrt(est_tokens): a sub-linear geometric mean of complexity, recent churn,
    and context-window size. All three axes are sqrt-damped, so a file high on
    *multiple* axes - big AND complex AND churning - is the worst keyhole and
    leads; a frozen-but-complex file ranks below an equally-sized active one;
    a trivially-simple-but-churny file can't top on churn alone; and a
    big-but-simple-stable file (a long config or data table) can't top on size
    alone (low ccn * low churn * big size stays moderate). ``effective_ccn``
    re-weights the file aggregate toward the worst single function (see
    ``_effective_ccn``) so a broad coordinator class can't out-rank a genuinely
    complex single method (issue #115).

    ``tokens_by_path`` carries the per-file estimated token counts (computed
    once by ``main`` post-artifact-filter). When omitted it is derived here from
    the same files, so the sidecar is self-consistent whoever calls it.

    The ``ccn`` block and every row's ``ccn`` field are **file-level aggregates**
    (sum of per-function complexity). A per-function linter threshold (cyclop 15,
    gocognit, etc.) is NOT comparable to those - so each row also carries
    ``max_fn_ccn`` (the file's worst single function, or null for scc-scored
    files with no function breakdown), and the top-level ``fn_ccn`` block reports
    the per-function distribution. Layer 3 compares the linter threshold against
    ``fn_ccn`` / ``max_fn_ccn``, never the aggregate (issue #58).

    ``excluded_generated`` (the list ``collect`` filled) is written as the
    top-level ``excluded_generated`` key, always present and empty when nothing
    was dropped, so the exclusion stays visible downstream.

    ``languages_by_path`` (scc's language name per path, from ``collect``)
    splits the ``loc`` and ``est_tokens`` maxima into ``max_code`` and
    ``max_data``: a file whose language is in ``DATA_LANGUAGES`` is data,
    everything else code. A side with no files reports 0. ``loc_by_class``
    splits the line counts by path class (``lib.class_sizes``, #820).

    ``fn_name_by_path`` gives each row's ``max_fn_name`` (null wherever
    ``max_fn_ccn`` is null). ``fn_backend_by_path`` names the per-function
    backend of each path in ``fn_ccn_by_path`` (lizard when omitted);
    ``fn_ccn.source`` lists the backends that scored a file, as
    ``{name, approximate}`` objects from ``FN_BACKENDS``, and
    ``fn_ccn.backend_by_language`` maps each scc language to its backend, or to
    null when no backend scored a file of it; ``fn_ccn.file_level_by_language``
    counts the files with decision points scc alone scored, so partial coverage
    reads as the backend plus that count (#1235). A language gets a key when a
    backend scored one of its files or scc counted a decision point in one;
    data and markup (JSON, YAML, Markdown), where scc counts none, get no key,
    but CSS maps to null because scc counts decision points in it.

    ``files`` lists every scored file as ``{path, ccn}``, sorted by path and
    uncapped, for the doc-complexity join (issue #556).

    ``complexity_unreliable`` lists the scc-only files whose ccn is an order of
    magnitude below their language's median density (``lib.complexity.scc_coverage``,
    issue #590); the run reports them as a ``COMPLEXITY_UNRELIABLE`` anomaly.
    Their rows still rank on the scc figure, which the report labels approximate.

    ``scc_unread`` counts the tracked files scc could score that this run did not
    (``lib.complexity.scc_scan``, #1772); null when there is nothing to compare.

    ``top_hotspots``, ``top_complex`` and ``top_large`` each rank on their own
    key (composite score, aggregate ccn, loc) and break ties on the path
    (``lib.complexity.stats_rows``, #426). ``code_band`` is the union of the
    same lists over the files a per-function backend scored (#1234).
    """
    fn_ccn_by_path = fn_ccn_by_path or {}
    fn_names = fn_name_by_path or {}
    tokens = tokens_by_path if tokens_by_path is not None else est_tokens_by_path(files)
    locs = [f[1] for f in files]
    token_vals = [tokens.get(f[0], est_token_count(f[0], f[1])) for f in files]
    ccns = [f[2] for f in files]
    langs = languages_by_path or {}
    is_data = [langs.get(f[0]) in DATA_LANGUAGES for f in files]

    churns = ([float(aux_data.get(f[0], 0)) for f in files]
              if aux_data is not None else [])

    enriched = [
        _enrich_row(path, loc, ccn, src, aux_data=aux_data, tokens=tokens,
                    root=root, fn_ccn_by_path=fn_ccn_by_path,
                    fn_names=fn_names)
        for path, loc, ccn, src in files
    ]

    stats: dict[str, object] = {
        **_provenance(files),
        "files_scored": len(files),
        # Files dropped by content (generator header, payload-length lines):
        # [{path, reason}]. assess_core copies it into run-context.json.
        "excluded_generated": list(excluded_generated or []),
        "scoring_coverage": _scoring_coverage(files),
        "churn_window": aux_label,
        # Churn-measurement reliability (lib.history.git_churn.churn_is_degenerate). True
        # when the history is degenerate - every file ~1 commit - so the
        # saturation axis carries no signal and the hotspot composite's churn
        # term (sqrt(1 + commits)) is near-constant. A reader (and the report)
        # treats the `commits` column and saturation axis as inactive here.
        "churn_degenerate": bool(churn_degenerate),
        # The maxima split by scc language (DATA_LANGUAGES), so a large
        # JSON fixture cannot pass for the largest source file.
        "loc": _size_block(locs, is_data),
        # Lines per path class (lib.class_sizes): L4 level 2 reads the source p95 (#820).
        "loc_by_class": loc_by_class(((_rel_path(f[0], root), f[1]) for f in files), root),
        # Estimated tokens (~chars/4) - the keyhole size unit. Sized the treemap
        # blocks and feeds the hotspot composite. `budget` rolls the per-file
        # totals into the "does the relevant slice fit one keyhole?" finding.
        "est_tokens": {
            **_size_block(token_vals, is_data),
            "budget": _keyhole_budget_rollup(tokens, root),
        },
        # File-level aggregate complexity (sum per file). Drives the treemap hue
        # and the hotspot composite - NOT comparable to a per-function linter
        # threshold. Use `fn_ccn` for that comparison.
        "ccn": {"basis": "file-aggregate", **_distribution(ccns)},
        # Per-function complexity distribution (the unit a linter threshold like
        # cyclop:15 actually gates). Per-function backends only; scc files
        # contribute no function breakdown. `function_count` is 0 when only scc
        # scored the repo. `backend_by_language` null = no per-function data.
        "fn_ccn": _fn_ccn_block(files, fn_ccn_by_path, fn_backend_by_path,
                                langs),
        "churn": (_distribution(churns) if aux_data is not None else None),
        **top_lists(enriched),
        # The same lists over per-function-backend files alone (#1234).
        "code_band": code_band(enriched, {_rel_path(p, root) for p in fn_ccn_by_path}),
        # Every scored file as {path, ccn}, uncapped and sorted by path: the
        # doc-complexity join reads it so a complex file outside every top-10
        # list still reaches the join (issue #556).
        "files": file_ccn_rows(enriched),
        # scc-only files whose ccn is implausibly low for their size (#590).
        "complexity_unreliable": complexity_unreliable(files, langs, fn_ccn_by_path, root),
        # Tracked files of an scc language that were not scored (#1772).
        "scc_unread": scc_unread,
    }

    out_path.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(f"wrote {out_path}")


def load_survivor_density(run_context_path: Path,
                          root: Path) -> dict[Path, float]:
    """Build a ``{resolved_path: density}`` map from a run-context.json's
    ``test_pressure`` block, for the survivor-density overlay.

    Per-file density is ``survived / total`` taken from ``test_pressure.per_file``
    (the only source carrying per-file totals; ``survivor_density.by_file`` holds
    raw survivor *counts*). Entries without a total (e.g. mutmut, which lists
    only survivors) are skipped - we hatch on a real density or not at all.

    File paths reported by mutation tools are resolved against ``root`` so they
    match the treemap's resolved file paths. Degrades silently to ``{}`` on any
    error or when no ``test_pressure`` data is present - an absent or empty block
    means no overlay, no warning.
    """
    try:
        ctx = json.loads(run_context_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}
    if not isinstance(ctx, dict):
        return {}
    tp = ctx.get("test_pressure")
    if not isinstance(tp, dict):
        return {}
    per_file = tp.get("per_file") or []
    density: dict[Path, float] = {}
    for entry in per_file:
        if not isinstance(entry, dict):
            continue
        total = entry.get("total")
        survived = entry.get("survived")
        file_str = entry.get("file")
        if not file_str or not total:  # None or 0 total -> no derivable density
            continue
        try:
            resolved = (root / file_str).resolve()
            density[resolved] = (survived or 0) / total
        except (TypeError, ValueError, OSError):
            continue
    return density


def _build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        description=(
            "Render a Codecov-style hotspot treemap of any folder. "
            "Hue = cyclomatic complexity, saturation = recent git churn "
            "(auto-windowed: 12mo -> 24mo -> 5y -> all-time). "
            "Vivid red = complex AND active = highest risk."
        ))
    ap.add_argument("path", type=Path, help="Directory to analyse")
    ap.add_argument(
        "-o", "--out", type=Path,
        help=("Output SVG path. If omitted, writes "
              "./hotspot-<folder>.svg in the current working directory."),
    )
    ap.add_argument("--labels", action="store_true",
                    help=("Annotate large blocks with filename, estimated "
                          "tokens and metric"))
    ap.add_argument(
        "--stats", type=Path,
        help=("Write a JSON stats sidecar (file count, estimated-token / "
              "LOC / CCN percentiles, keyhole-budget rollup, top "
              "hotspot/complex/large files). Used by /assess to score "
              "Layer 3 and surface specific improvement actions."),
    )
    ap.add_argument(
        "--include-artifacts", action="store_true",
        help=("Score known build artifacts that are normally filtered "
              "(main.dart.js, *.min.js, *.bundle.js, *.map, etc.) and "
              "files excluded as generated by content (a generator "
              "header in the first 5 lines, or payload-length lines). "
              "Use this only when you specifically want to visualise "
              "the build output - typically you'd .gitignore these instead."),
    )
    ap.add_argument(
        "--test-pressure", type=Path, metavar="RUN_CONTEXT_JSON",
        help=("Path to a run-context.json. When its `test_pressure` block "
              "carries per-file mutation results, files with high survivor "
              "density are hatched (>30%% diagonal, >50%% cross-hatch) so "
              "covered-but-unpinned code stops rendering as safe green. "
              "Absent or empty test_pressure data -> no overlay (silent)."),
    )
    ap.add_argument(
        "--exclude", action="append", default=[], metavar="PATTERN",
        help=("Skip files / directories that match PATTERN. Repeatable. "
              "A plain string (`regulatory-raw`) is treated as a directory "
              "name; a glob (`*.csv`) is matched against the basename. "
              "Extends the built-in defaults rather than replacing them. "
              "For a durable per-repo exclude list, use "
              "`.assess/config.toml` (top-level `exclude_dirs` / "
              "`exclude_patterns`)."),
    )
    ap.add_argument(
        "--scope", type=Path, metavar="SUBDIR", action="append",
        help=("Restrict scoring to a subtree of the repo (for `/assess <path>` "
              "monorepo scoping). A path or glob under the analysed root, repeatable; the scan still "
              "roots at the repo (so excludes and churn windowing are unchanged) "
              "but only files under this subtree are scored, so the treemap "
              "carries no signal from a sibling directory. Omit for a whole-repo "
              "run."),
    )
    return ap


def _resolve_scope(root: Path, scope_args: list[Path] | None) -> tuple[Scope | None, str | None]:
    """The resolved ``--scope`` folders, or an error message when one does not exist,
    sits outside ``root`` or matches nothing. (None, None) for a whole-repo run."""
    try:
        return resolve_scope(root, scope_args or [])[0], None
    except ValueError as e:
        return None, f"error: {e}"


def _no_files_message(scope: Scope | None, excluded_generated: list[GeneratedExclusion]) -> str:
    """The dead-end error when nothing is left to score."""
    where = f" under {', '.join(str(r) for r in scope.roots)}" if scope is not None else ""
    # Content excludes can drop every file (an all-generated SDK subtree
    # under --scope); name them so the dead end explains itself.
    why = (
        f" ({len(excluded_generated)} excluded as generated - pass "
        f"--include-artifacts to score them)"
        if excluded_generated else ""
    )
    return f"error: no scoreable files found{where}{why}"


def _out_path_and_title(root: Path, scope: Scope | None,
                        out_arg: Path | None) -> tuple[Path, str]:
    """The SVG path (``-o`` or a name derived from the root and scope) and the
    treemap title."""
    scope_label = scope.label if scope is not None and scope.roots != (root,) else None
    default_name = f"hotspot-{root.name}-{scope.slug}.svg" if scope and scope_label else f"hotspot-{root.name}.svg"
    out = out_arg or Path(default_name)
    title = (
        f"Hotspot: {root.name}/{scope_label}" if scope_label
        else f"Hotspot: {root.name}"
    )
    return out, title


def main() -> int:
    ap = _build_parser()
    args = ap.parse_args()

    root = args.path.resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 1

    scope, scope_error = _resolve_scope(root, args.scope)
    if scope_error:
        print(scope_error, file=sys.stderr)
        return 1

    # Resolve user excludes from `.assess/config.toml` first, then layer the
    # CLI `--exclude` on top. Both extend the built-in defaults; the CLI is
    # not "ad-hoc only" - it just doesn't need to be remembered between runs
    # the way the config does. A CLI pattern containing a glob char goes to
    # exclude_patterns; everything else goes to exclude_dirs (so the same
    # `--exclude regulatory-raw` shape works as a dir match without needing
    # the user to pick the right list). `resolve_excludes` is the single shared
    # resolution path - the doc-graph SVG uses it too, so every artifact
    # computes over the identical set (issue #177); the orchestrator drives the
    # read-side scans via the same config - see `assess_core.build_run_context`.
    extra_dirs, extra_patterns = resolve_excludes(root, args.exclude)

    excluded_generated: list[GeneratedExclusion] = []
    scc_languages: dict[Path, str] = {}
    fn_names: dict[Path, str] = {}
    fn_backends: dict[Path, str] = {}
    read: set[Path] = set()
    files, effective_by, aux_data, aux_label, fn_ccn_by_path = collect(
        root, by="hotspot", include_artifacts=args.include_artifacts,
        extra_exclude_dirs=extra_dirs,
        extra_exclude_patterns=extra_patterns,
        scope=scope,
        excluded_generated=excluded_generated,
        scc_languages=scc_languages,
        fn_names=fn_names,
        fn_backends=fn_backends,
        read=read,
    )
    unread = _scc_unread(root, read, args.include_artifacts, extra_dirs, extra_patterns, scope)
    if not files:
        print(_no_files_message(scope, excluded_generated), file=sys.stderr)
        if args.stats and shutil.which("scc"):  # scc reads every language: a measured empty set (#959)
            write_stats([], aux_data, aux_label, root, args.stats,
                        excluded_generated=excluded_generated, scc_unread=unread)
        return 1

    _warn_if_dominated_by_one_file(files)
    # Is the churn axis trustworthy? A degenerate history (shallow clone, fresh
    # import, squashed/extracted tree) shows ~1 commit per file, so the
    # saturation axis is a flat non-signal. Detected via the single source of
    # truth in lib.history.git_churn and threaded to render (drop the axis) and
    # write_stats (record the flag). Computed only in hotspot mode (aux_data set).
    churn_degenerate = aux_data is not None and churn_is_degenerate(
        aux_data.values()
    )
    # Estimate tokens once, post-artifact-filter, and share the map between the
    # treemap (block area) and the stats sidecar (size unit + keyhole budget) so
    # both views agree and no file is read twice.
    tokens = est_tokens_by_path(files)
    if not args.include_artifacts:
        # The user asked to see artifacts; do not advise excluding them.
        _hint_if_largest_files_scc_only(files, tokens, scc_languages)
    survivor_density = (
        load_survivor_density(args.test_pressure, root)
        if args.test_pressure else {}
    )
    out, title = _out_path_and_title(root, scope, args.out)
    render(files, root, out, title,
           show_labels=args.labels, by=effective_by,
           aux_data=aux_data, aux_label=aux_label,
           survivor_density=survivor_density, tokens_by_path=tokens,
           churn_degenerate=churn_degenerate)
    if args.stats:
        write_stats(files, aux_data, aux_label, root, args.stats,
                    fn_ccn_by_path=fn_ccn_by_path, tokens_by_path=tokens,
                    churn_degenerate=churn_degenerate, excluded_generated=excluded_generated,
                    languages_by_path=scc_languages, fn_name_by_path=fn_names,
                    fn_backend_by_path=fn_backends, scc_unread=unread)
    return 0


if __name__ == "__main__":
    sys.exit(main())
