"""The instruction-file map's colour bands, block text, legend and SVG (#1897, part of #1850).

``instruction-map-svg.py`` lays the ``instruction_map`` block (``instruction_map.py``) out as a
treemap with the shared grammar of ``lib.complexity.treemap_render`` and hands the placed
blocks here. This module holds what the drawing means, so it is tested without the treemap's
numpy and squarify:

- **Size** is the file's ``tokens``; the legend names the block's ``token_family``.
- **Hue** is the file's ``conditional_share`` (the share of instruction units with ``if``,
  ``when`` or ``unless``) in one of ``len(BAND_EDGES) + 1`` bands of the ColorBrewer OrRd
  ramp (``BAND_COLOURS``; ``band_of``). A file with no units has a ``null`` share and is drawn
  ``NULL_GREY``, outside the ramp, never as band 0.
- **Saturation** is the file's ``commits`` in ``churn_window``: the renderer blends the band
  colour toward grey as the code heatmap does (``treemap_render.blend_to_grey``), with a floor
  so a file with no recent commits keeps its band hue.
- **Markers.** A file loaded every session (``load == "always"``) carries a blue inner border;
  a file with any ``disclosure_breaks`` carries a dark corner triangle. Each is a shape, so it
  reads without colour. A block ``RING_MIN`` px or under in either side has no room for the
  border, so the legend names such always-loaded files instead (``_unmarked``, #1907).
- **Mirrors.** A file whose ``mirrors`` lists a mirrored ``CLAUDE.md`` names it in the title
  and in ``data-mirrors``.

Every block ``<rect>`` carries its readings as ``data-*`` attributes (``block_values``) and in
its ``<title>`` (``block_title``): the token count and family, the three ratios and the nested
condition count, the commits, the load mode and the breaks. A value the run did not measure is
left out, never written as 0. The title, ``<desc>`` and legend call the map a proxy: the
ratios describe instruction shape, not quality, and no Step or grade reads them.

``calibration_lines`` prints the reading the calibration in the PR records: the five largest
and five most conditional files, and any band holding over ``WIDE_BAND_SHARE`` of the files
(a band that wide carries no signal, so its cut points move).

Themed for light and dark (``lib.fleet.fleet_svg``: a canvas rect and ``prefers-color-scheme``
classes for the text), scoped with ``lib.svg_scope`` (``SCOPES["instruction-map"]``). Stdlib
only. Tests: ``tests/test_instruction_map_svg.py``.
"""
from __future__ import annotations

import html
from collections.abc import Sequence
from typing import Final, NamedTuple

from lib.fleet.fleet_svg import data_attrs, document, esc, text, theme_style
from lib.run_context_types_instruction_map import InstructionMapBlock, InstructionMapFile
from lib.svg_scope import SCOPES

__all__ = [
    "BAND_COLOURS", "BAND_EDGES", "MAP_H", "MAP_TOP", "NULL_GREY", "PROXY_NOTE", "TITLE", "W",
    "RING_MIN", "WIDE_BAND_SHARE", "Placed", "band_label", "band_of", "block_title", "block_values",
    "calibration_lines", "render_svg",
]

# Cut points on conditional_share: band i holds shares below BAND_EDGES[i], the last band the
# rest. Calibrated on this repository, a fixture and three corpus repositories (#1897).
BAND_EDGES: Final = (0.05, 0.15, 0.25, 0.4)
# ColorBrewer OrRd, 5 classes (colour-blind safe), pale to dark.
BAND_COLOURS: Final = ("#fef0d9", "#fdcc8a", "#fc8d59", "#e34a33", "#b30000")
NULL_GREY: Final = "#8c8c8c"  # no instruction units: outside the ramp and the churn grey
ALWAYS_RING: Final = "#0072B2"  # Okabe-Ito blue
BREAK_MARK: Final = "#1a1a1a"
WIDE_BAND_SHARE: Final = 0.8
_CHAR_W: Final = 6.6  # a 12px legend character's width, to fit a line to the canvas
RING_MIN: Final = 4.0  # a block this size or under is named in the legend, not bordered

W: Final = 720.0
MAP_TOP: Final = 64.0
MAP_H: Final = 520.0
_LEGEND_H: Final = 176.0
_PAD: Final = 16.0

TITLE: Final = "Instruction-file map (a proxy, not a grade)"
PROXY_NOTE: Final = ("A proxy: the ratios read instruction shape, not quality. "
                     "No Step or grade reads this map.")
_DESC: Final = ("Treemap of the instruction files agents load: size is tokens, hue is the "
                "share of instruction units with a condition (grey: no units), paler toward "
                "grey is fewer recent commits, a blue border marks a file loaded every session "
                "and a dark corner a file that breaks a skill disclosure rule. " + PROXY_NOTE)


class Placed(NamedTuple):
    """One laid-out block: its box, the file it draws and its fill colour."""

    x: float
    y: float
    w: float
    h: float
    file: InstructionMapFile
    fill: str


def band_of(share: float | None) -> int | None:
    """The colour band of a ``conditional_share``; None for a file with no units."""
    if share is None:
        return None
    return next((i for i, edge in enumerate(BAND_EDGES) if share < edge), len(BAND_EDGES))


def band_label(band: int) -> str:
    """The band's share range as the legend prints it (``"5-15%"``)."""
    pct = [f"{edge * 100:.0f}" for edge in BAND_EDGES]
    if band == 0:
        return f"<{pct[0]}%"
    if band == len(BAND_EDGES):
        return f"{pct[-1]}%+"
    return f"{pct[band - 1]}-{pct[band]}%"


def _num(value: float | None) -> str | None:
    return None if value is None else f"{value:g}"


def block_values(f: InstructionMapFile) -> dict[str, str | int | None]:
    """The block's ``data-*`` values (key without the prefix); None is left out."""
    ratios = f["ratios"]
    band = band_of(ratios["conditional_share"])
    return {
        "path": f["path"], "kind": f["kind"], "load": f["load"],
        "tokens": f["tokens"], "token-family": f["token_family"],
        "conditional-share": _num(ratios["conditional_share"]),
        "nested-conditions": ratios["nested_conditions"],
        "nested-per-unit": _num(ratios["nested_per_unit"]),
        "directive-density": _num(ratios["directive_density"]),
        "band": "none" if band is None else band,
        "commits": f["commits"],
        "disclosure-breaks": ",".join(f["disclosure_breaks"]) or None,
        # .get: a run-context.json written before #1907 has no mirrors key and still renders.
        "mirrors": ",".join(f.get("mirrors", [])) or None,
    }


def _pct(value: float | None) -> str:
    return "no instruction units" if value is None else f"{value * 100:.0f}%"


def block_title(f: InstructionMapFile, churn_window: str | None) -> str:
    """The block's tooltip: path, then one reading per line."""
    r = f["ratios"]
    lines = [
        f["path"],
        f"{f['tokens']:,} tokens ({f['token_family']}) - {f['kind']}, "
        + ("loaded every session" if f["load"] == "always" else "loaded on demand"),
        f"conditional share {_pct(r['conditional_share'])}; nested conditions "
        f"{r['nested_conditions']} ({_num(r['nested_per_unit']) or 'n/a'} per unit); "
        f"directive density {_pct(r['directive_density']) if r['directive_density'] is not None else 'n/a'}",
    ]
    if f["commits"] is not None:
        lines.append(f"{f['commits']} commits ({churn_window or 'history'})")
    if f["disclosure_breaks"]:
        lines.append("breaks: " + ", ".join(f["disclosure_breaks"]))
    if f.get("mirrors"):  # absent in a run-context.json written before #1907
        lines.append("mirrored by " + ", ".join(f["mirrors"]) + " (listed once)")
    return "\n".join(lines)


def _ink(fill: str) -> str:
    """Dark or white label text, whichever reads on ``fill``."""
    r, g, b = (int(fill[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return "#1a1a1a" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 else "#ffffff"


def _ring_fits(p: Placed) -> bool:
    """Whether the block is wide and tall enough to draw the loaded-every-session border."""
    return p.w > RING_MIN and p.h > RING_MIN


def _unmarked(placed: Sequence[Placed]) -> str | None:
    """The legend line naming always-loaded files whose block is too small for the border."""
    paths = sorted(p.file["path"] for p in placed
                   if p.file["load"] == "always" and not _ring_fits(p))
    if not paths:
        return None
    lead = "Loaded every session, too small to show the border: "
    room = int((W - 2 * _PAD) / _CHAR_W)
    for shown in range(len(paths), 0, -1):
        rest = len(paths) - shown
        tail = f" and {rest} more" if rest else ""
        line = lead + ", ".join(paths[:shown]) + tail
        if len(line) <= room:
            return line
    keep = max(1, room - len(lead) - len(tail) - 1)  # one path that alone overflows: cut its start
    return lead + "…" + paths[0][-keep:] + tail


def _block(p: Placed, churn_window: str | None) -> list[str]:
    attrs = data_attrs(block_values(p.file))
    parts = [f'<rect class="blk" x="{p.x:.2f}" y="{p.y:.2f}" width="{p.w:.2f}" '
             f'height="{p.h:.2f}" fill="{p.fill}" stroke="#ffffff" stroke-width="0.6"{attrs}>'
             f"<title>{esc(block_title(p.file, churn_window))}</title></rect>"]
    if p.file["load"] == "always" and _ring_fits(p):
        parts.append(f'<rect x="{p.x + 1.5:.2f}" y="{p.y + 1.5:.2f}" width="{p.w - 3:.2f}" '
                     f'height="{p.h - 3:.2f}" fill="none" stroke="{ALWAYS_RING}" '
                     f'stroke-width="3" pointer-events="none" data-marker="always" '
                     f'data-for="{html.escape(p.file["path"])}"/>')
    if p.file["disclosure_breaks"]:
        s = max(4.0, min(14.0, p.w / 3, p.h / 3))
        x1 = p.x + p.w
        parts.append(f'<path d="M{x1 - s:.2f},{p.y:.2f} L{x1:.2f},{p.y:.2f} L{x1:.2f},{p.y + s:.2f} Z" '
                     f'fill="{BREAK_MARK}" stroke="#ffffff" stroke-width="0.6" '
                     f'pointer-events="none" data-marker="disclosure" '
                     f'data-for="{html.escape(p.file["path"])}"/>')
    if p.w >= 46 and p.h >= 22:
        name = p.file["path"].rsplit("/", 1)[-1]
        if name in ("SKILL.md", "README.md") and "/" in p.file["path"]:
            name = "/".join(p.file["path"].split("/")[-2:])
        size = 11.0 if p.h >= 40 and p.w >= 70 else 9.0
        limit = int((p.w - 8) / (size * 0.58))
        label = name if len(name) <= limit else name[:max(1, limit - 1)] + "…"
        parts.append(text(p.x + 5, p.y + 5 + size, label, size=size, fill=_ink(p.fill),
                          extra=' pointer-events="none"'))
    return parts


def _legend(block: InstructionMapBlock, top: float, unmarked: str | None = None) -> list[str]:
    parts = [f'<line x1="0" y1="{top:.1f}" x2="{W:.0f}" y2="{top:.1f}" class="s-rule"/>']
    y = top + 22
    parts.append(text(_PAD, y, "Hue: share of instruction units with a condition "
                      "(if, when, unless)", size=13, cls="fg", weight="bold"))
    y += 10
    x = _PAD
    swatches = [(BAND_COLOURS[i], band_label(i)) for i in range(len(BAND_COLOURS))]
    swatches.append((NULL_GREY, "no units"))
    for colour, label in swatches:
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="16" height="16" fill="{colour}" '
                     f'class="s-muted" stroke-width="0.6"/>')
        parts.append(text(x + 21, y + 12.5, label, size=12, cls="fg"))
        x += 21 + len(label) * 7.2 + 18
    y += 40
    window = block["churn_window"]
    churn = (f"Paler toward grey: fewer commits ({window})." if window
             else "No readable git history: colours are not greyed by churn.")
    parts.append(text(_PAD, y, f"Size: tokens ({block['token_family']}). {churn}", size=12,
                      cls="fg"))
    y += 14
    parts.append(f'<rect x="{_PAD:.1f}" y="{y:.1f}" width="16" height="16" fill="none" '
                 f'stroke="{ALWAYS_RING}" stroke-width="3"/>')
    parts.append(text(_PAD + 22, y + 12.5, "loaded every session", size=12, cls="fg"))
    mx = _PAD + 190
    parts.append(f'<rect x="{mx:.1f}" y="{y:.1f}" width="16" height="16" fill="{BAND_COLOURS[1]}" '
                 f'class="s-muted" stroke-width="0.6"/>')
    parts.append(f'<path d="M{mx + 4:.1f},{y:.1f} L{mx + 16:.1f},{y:.1f} L{mx + 16:.1f},'
                 f'{y + 12:.1f} Z" fill="{BREAK_MARK}" stroke="#ffffff" stroke-width="0.6"/>')
    parts.append(text(mx + 22, y + 12.5, "breaks a skill disclosure rule", size=12, cls="fg"))
    y += 34
    if unmarked:
        parts.append(text(_PAD, y, unmarked, size=12, cls="fg"))
    y += 20
    parts.append(text(_PAD, y, PROXY_NOTE, size=12, cls="muted"))
    return parts


def render_svg(placed: Sequence[Placed], block: InstructionMapBlock) -> str:
    """The whole map: heading, blocks with markers, then the legend."""
    files = block["files"]
    total = sum(f["tokens"] for f in files)
    head = [
        text(_PAD, 26, TITLE, size=17, cls="fg", weight="bold"),
        text(_PAD, 48, f"{len(files)} instruction {'file' if len(files) == 1 else 'files'}, {total:,} tokens "
             f"({block['token_family']})", size=12, cls="muted"),
    ]
    body = [*head]
    for p in placed:
        body.extend(_block(p, block["churn_window"]))
    body.extend(_legend(block, MAP_TOP + MAP_H + 8, _unmarked(placed)))
    style = theme_style().replace(
        "</style>", "rect.blk:hover{stroke:#000000;stroke-width:1.5}</style>")
    height = MAP_TOP + MAP_H + 8 + _LEGEND_H
    return document(W, height, TITLE, _DESC, body, scope=SCOPES["instruction-map"], style=style)


def calibration_lines(files: Sequence[InstructionMapFile]) -> list[str]:
    """Markdown lines: the five largest files, the five most conditional, and any band holding
    over ``WIDE_BAND_SHARE`` of the files."""
    lines = ["Five largest (tokens):"]
    for f in sorted(files, key=lambda f: (-f["tokens"], f["path"]))[:5]:
        lines.append(f"- `{f['path']}` {f['tokens']:,}")
    lines.append("Five most conditional (conditional share):")
    shared = [f for f in files if f["ratios"]["conditional_share"] is not None]
    for f in sorted(shared, key=lambda f: (-(f["ratios"]["conditional_share"] or 0.0),
                                           f["path"]))[:5]:
        lines.append(f"- `{f['path']}` {_pct(f['ratios']['conditional_share'])}")
    keys = [band_label(i) for i in range(len(BAND_COLOURS))] + ["no units"]
    counts = dict.fromkeys(keys, 0)
    for f in files:
        band = band_of(f["ratios"]["conditional_share"])
        counts[keys[-1] if band is None else keys[band]] += 1
    wide = [f"{key} ({n} of {len(files)})" for key, n in counts.items()
            if files and n / len(files) > WIDE_BAND_SHARE]
    lines.append("Bands over 80% of files: " + (", ".join(wide) if wide else "none"))
    lines.append("Band counts: " + ", ".join(f"{k} {n}" for k, n in counts.items()))
    return lines
