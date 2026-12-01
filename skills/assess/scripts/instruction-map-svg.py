# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "numpy",
#     "squarify",
# ]
# ///
"""
instruction-map-svg.py - the instruction-file map: the files agents load, drawn as a treemap.

Reads the ``instruction_map`` block of a ``run-context.json`` (written by ``assess_core.py``;
``lib/instructions/instruction_map.py``) and writes ``instruction-map.svg`` beside it. The
code heatmap scores Markdown as zero; this map draws instruction files as the code agents run:

  - **Size** = tokens (the block's ``token_family`` names the counter).
  - **Hue** = ``conditional_share`` in the OrRd bands of ``lib.instructions.instruction_map_view``
    (grey for a file with no instruction units).
  - **Saturation** = recent commits, blended toward grey as the code heatmap does
    (``treemap_render.blend_to_grey`` over an ``adaptive_cap``), floored at ``CHURN_FLOOR`` so a
    file with no commits in the window keeps its band hue.
  - **Markers** = a blue border on a file loaded every session, a dark corner on a file that
    breaks a skill disclosure rule.

Layout, colour blend and tree are the shared treemap grammar (``lib.complexity.treemap_render``:
``build_tree``, ``layout``); the drawing, legend and ``data-*`` attributes are
``instruction_map_view.render_svg``. A proxy: the title and legend say so, and no Step or grade
reads the map.

With no ``instruction_map`` block, an unavailable one or an empty file list, it prints one line
and writes nothing (exit 0). ``--calibrate`` also prints the five largest and five most
conditional files and any colour band holding over 80% of the files.

Usage:
    uv run skills/assess/scripts/instruction-map-svg.py <run-context.json> [-o out.svg] [--calibrate]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import cast

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Without uv the PEP 723 dependencies may be absent: print the install line and exit 1
# before the first third-party import, not a traceback (#752).
from lib.tool_lookup import require_packages
require_packages((("numpy", "numpy"), ("squarify", "squarify")))
from lib.complexity.treemap_render import (
    ColoredFile, Rect, adaptive_cap, blend_to_grey, build_tree, layout, rgba_to_hex,
)
from lib.instructions.instruction_map_view import (
    BAND_COLOURS, MAP_H, MAP_TOP, NULL_GREY, W, Placed, band_of, calibration_lines, render_svg,
)
from lib.run_context_types_instruction_map import InstructionMapBlock, InstructionMapFile

CHURN_FLOOR = 0.35  # the share of the band colour kept at zero commits
_ROOT = Path("repo")  # a virtual root: build_tree groups the repo-relative paths under it


def _rgb(hex_colour: str) -> tuple[float, float, float, float]:
    return (int(hex_colour[1:3], 16) / 255, int(hex_colour[3:5], 16) / 255,
            int(hex_colour[5:7], 16) / 255, 1.0)


def fills(files: Sequence[InstructionMapFile]) -> dict[str, str]:
    """Each file's fill: its band colour, blended toward grey by commits over the cap (no
    blend without git history); ``NULL_GREY`` for a file with no instruction units."""
    known = [f["commits"] for f in files if f["commits"] is not None]
    cap, _kind = adaptive_cap([float(c) for c in known])
    out: dict[str, str] = {}
    for f in files:
        band = band_of(f["ratios"]["conditional_share"])
        if band is None:
            out[f["path"]] = NULL_GREY
            continue
        base = _rgb(BAND_COLOURS[band])
        commits = f["commits"]
        # Floored, unlike the code heatmap: hue is this map's main reading, so a file with no
        # commits in the window keeps a readable band rather than turning plain grey.
        colour = (base if commits is None
                  else blend_to_grey(base, CHURN_FLOOR + (1 - CHURN_FLOOR) * commits / cap))
        out[f["path"]] = rgba_to_hex(colour)
    return out


def place(files: Sequence[InstructionMapFile]) -> list[Placed]:
    """The files laid out as a treemap grouped by folder, area by tokens (at least 1, so an
    empty file still gets a block)."""
    by_path = {f["path"]: f for f in files}
    fill = fills(files)
    rows: list[ColoredFile] = [
        (_ROOT / f["path"], max(f["tokens"], 1), 0.0, "map", _rgb(fill[f["path"]]))
        for f in files]
    tree = build_tree(rows, _ROOT)
    rects: list[Rect] = []
    layout(tree, 0.0, MAP_TOP, W, MAP_H, rects)
    return [Placed(x, y, w, h, by_path[node.rel_path], fill[node.rel_path])
            for x, y, w, h, node in rects if node.rel_path in by_path]


def _block(run_context: Path) -> InstructionMapBlock | None:
    data = json.loads(run_context.read_text(encoding="utf-8"))
    block = data.get("instruction_map") if isinstance(data, dict) else None
    if not isinstance(block, dict) or not block.get("available") or not block.get("files"):
        return None
    return cast(InstructionMapBlock, block)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0] if __doc__ else None)
    parser.add_argument("run_context", type=Path, help="the run's run-context.json")
    parser.add_argument("-o", "--output", type=Path, default=None,
                        help="the SVG to write (default: instruction-map.svg beside run-context.json)")
    parser.add_argument("--calibrate", action="store_true",
                        help="also print the largest and most conditional files and wide bands")
    args = parser.parse_args(argv)
    if not args.run_context.is_file():
        print(f"instruction-map: no run-context.json at {args.run_context}", file=sys.stderr)
        return 1
    block = _block(args.run_context)
    if block is None:
        print("instruction-map: the instruction_map block lists no files; map skipped")
        return 0
    out = args.output or args.run_context.parent / "instruction-map.svg"
    out.write_text(render_svg(place(block["files"]), block), encoding="utf-8")
    n = len(block["files"])
    print(f"wrote {out}  ({n} instruction {'file' if n == 1 else 'files'}, a proxy, not a grade)")
    if args.calibrate:
        print("\n".join(calibration_lines(block["files"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
