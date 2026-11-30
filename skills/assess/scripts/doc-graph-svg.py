# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "networkx",
#     "numpy",
#     "matplotlib",
# ]
# ///
"""
doc-graph-svg.py - the unified doc map: connectivity by structure, staleness by colour.

This single graph carries both Layer 0 doc signals, with one channel each so
neither is overloaded:

  - **Structure** (position + edges) = navigability. A radial layout rings docs
    by link-distance from the entry point: the navigable core is central, and
    docs no traversal can reach are banished to the rim. Orphans float free;
    islands sit as detached clusters. The topology *is* the reachability story,
    so colour is freed for the other signal.
  - **Colour** = staleness, in the exact grammar of the docs-staleness heatmap:
    hue = days since the doc changed (red = stale), blended toward grey by the
    churn of the code it describes. Vivid red = a frozen doc beside churning
    code = a lying map; pale/grey = stable or low-churn.
  - **Size** = file length (lines).
  - The entry point carries a blue ring so the navigation root is obvious even
    though colour now means staleness.

The written SVG is scoped (``lib.svg_scope``): a root class, every style selector
under it and every id prefixed, so it can be inlined beside other diagrams (#1358).
Each doc circle and broken-link ghost carries its tooltip values as data attributes
(``_NodePainter.data``; a ghost has ``data-path``, ``data-status="broken"``,
``data-sources`` and ``data-source-count``), so a host page can show them without
parsing the ``<title>`` (#1360).

Reuses ``lib.docs.doc_graph`` (structure), ``lib.docs.doc_graph_layout`` (radial shells,
node classes, ghost grouping) and ``lib.docs.doc_staleness`` (the staleness
metric) so the picture matches the Layer 0 score exactly, and folds the separate
docs-staleness treemap into this one artifact.

Usage:
    uv run skills/assess/scripts/doc-graph-svg.py <path> [-o out.svg]
        [--layout radial|web] [--size lines|centrality] [--colour staleness|status]
"""
from __future__ import annotations

import argparse
import html
import math
import sys
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
# Without uv the PEP 723 dependencies may be absent: print the
# install line and exit 1 before the first third-party import, not a traceback (#752).
from lib.tool_lookup import require_packages
require_packages((("networkx", "networkx"), ("numpy", "numpy"), ("matplotlib", "matplotlib")))
import matplotlib.pyplot as plt
import networkx as nx
import numpy as np
from lib.docs.doc_graph import DocGraphResult, build_doc_graph
from lib.docs.doc_graph_layout import classify_node, group_broken_links, radial_shells
from lib.assess_config import load_working_notes_config, resolve_excludes
from lib.docs.doc_staleness import analyze_doc_staleness
from lib.run_context_types import BrokenLink
from lib.complexity.treemap_render import adaptive_cap, blend_to_grey, plural, rgba_to_hex
from lib.svg_scope import SCOPES, scope_svg
from lib.fleet.fleet_svg import data_attrs

# Colour-blind-safe by default. The status palette uses the Okabe-Ito set
# (distinguishable under all common colour-vision deficiencies); the staleness
# fill uses the OrRd sequential ramp (CVD-safe, varies in luminance) rather than
# red-green. Markers also carry non-colour cues (rings, dashes) so the graph
# never relies on hue alone.
STALENESS_CMAP = "OrRd"      # pale = fresh/neutral -> dark red = stale lying-map
COLOR_ENTRY = "#0072B2"      # Okabe-Ito blue
COLOR_REACHABLE = "#009E73"  # Okabe-Ito bluish-green
COLOR_ISLAND = "#E69F00"     # Okabe-Ito orange
COLOR_ORPHAN = "#D55E00"     # Okabe-Ito vermillion
EDGE_COLOR = "#9aa0a6"
# Edge kinds. A link is a markdown link; a reference is a backticked doc path
# that names a file on disk. A reference is drawn dotted: dashes already mean the
# ghost tether (4,3) and the orphan and ghost rings (3,2), so a dot pattern is
# the one line style left that collides with neither. Round caps add half the
# stroke width to each end of a dash, so a near-zero dash paints a round dot and
# the 4-unit gap keeps a visible break after the caps take their 1.6 units.
_EDGE_STYLE: dict[str, dict[str, str | None]] = {
    "link": {"stroke": EDGE_COLOR, "stroke-dasharray": None,
             "stroke-width": "1.2", "opacity": "0.6"},
    "reference": {"stroke": EDGE_COLOR, "stroke-dasharray": "0.1,4",
                  "stroke-width": "1.6", "opacity": "0.8"},
}
ENTRY_RING = "#0072B2"       # blue ring marks the entry node when colour = staleness
ORPHAN_RING = "#1a1a1a"      # dark dashed ring marks orphans when colour = staleness
# A doc with no staleness measurement: white with grey hatching, outside the
# OrRd ramp and the churn-blend grey, so it never reads as a measured value.
UNMEASURED_FILL = "url(#unmeasured)"
_UNMEASURED_PATTERN = (
    '<pattern id="unmeasured" width="5" height="5" patternUnits="userSpaceOnUse" '
    'patternTransform="rotate(45)"><rect width="5" height="5" fill="#ffffff"/>'
    '<line x1="0" y1="0" x2="0" y2="5" stroke="#8c8c8c" stroke-width="1.6"/></pattern>'
)
GHOST_COLOR = "#CC79A7"      # Okabe-Ito reddish-purple: broken-link "ghost" nodes

W, H = 1600.0, 1000.0
MARGIN = 70.0
R_MIN, R_MAX = 4.0, 24.0


_STATUS_COLOR = {
    "entry": COLOR_ENTRY, "reachable": COLOR_REACHABLE,
    "island": COLOR_ISLAND, "orphan": COLOR_ORPHAN,
}


# Node rel-path -> (x, y) canvas position.
Positions = dict[str, tuple[float, float]]
# Per-doc staleness row keyed by its rel path. Read-only, and typed as a
# Mapping so ``.get(x, {})`` can fall back to an empty row.
StalenessByDoc = Mapping[str, Mapping[str, Any]]


def _fit_rect(pos: dict[str, Any], nodes: list[str],
              rect: tuple[float, float, float, float]) -> Positions:
    """Normalise spring-layout coords into a sub-rectangle (x, y, w, h)."""
    rx, ry, rw, rh = rect
    xs = np.array([pos[n][0] for n in nodes])
    ys = np.array([pos[n][1] for n in nodes])
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    sx = rw / (x1 - x0) if x1 > x0 else 0.0
    sy = rh / (y1 - y0) if y1 > y0 else 0.0
    # Centre when an axis is degenerate (single column/row).
    return {n: (rx + ((pos[n][0] - x0) * sx if sx else rw / 2),
                ry + ((pos[n][1] - y0) * sy if sy else rh / 2)) for n in nodes}


def _grid_positions(nodes: list[str], rect: tuple[float, float, float, float]) -> Positions:
    """Lay nodes out in a tidy grid inside (x, y, w, h)."""
    rx, ry, rw, rh = rect
    count = len(nodes)
    if count == 0:
        return {}
    cols = max(1, round(math.sqrt(count * rw / rh)))
    rows = math.ceil(count / cols)
    cw = rw / cols
    ch = rh / max(rows, 1)
    out: Positions = {}
    for i, node in enumerate(nodes):
        c, r = i % cols, i // cols
        out[node] = (rx + cw * (c + 0.5), ry + ch * (r + 0.5))
    return out


def _doc_lines(repo_root: Path, rel: str) -> int:
    try:
        return max(1, (repo_root / rel).read_text(encoding="utf-8", errors="ignore").count("\n") + 1)
    except OSError:
        return 1


def _radial_positions(graph: nx.DiGraph, entries: set[str], cx: float, cy: float,
                      fit: float) -> Positions:
    """Concentric rings by link-distance from the entry points.

    Centre = entry; ring k = docs k hops away (following links); everything
    unreachable is banished to the outer rings. The picture is the navigability
    claim made literal: the navigable core is central, the lost docs are at the
    rim. The plot is centred at (cx, cy) and scaled to radius `fit`.
    """
    # Shell assignment (the BFS/distance logic) lives in
    # lib.docs.doc_graph_layout.radial_shells, which is unit-tested; here we only turn the
    # shells into x/y coordinates.
    shells = radial_shells(graph, entries)
    if not shells:
        return {}

    raw = nx.shell_layout(graph, nlist=shells, rotate=0.3)
    max_r = max((math.hypot(x, y) for x, y in raw.values()), default=1.0) or 1.0
    return {n: (cx + x / max_r * fit, cy + y / max_r * fit) for n, (x, y) in raw.items()}


def _render_ghosts(broken_links: list[BrokenLink], pos: Positions, radius: Callable[[str], float],
                   show_labels: bool = False, site_roots: Iterable[str] = ()) -> str:
    """Draw one 'ghost' node per missing file — not per broken link. Several links
    to the same absent target (e.g. README.md and CONTRIBUTING.md both pointing at
    a missing CLAUDE.md) collapse to a single ghost they all tether to, so the map
    shows one missing file rather than a cloud of duplicates.

    Each ghost is a hollow dashed circle sitting just outside the centroid of the
    sources that reference it, joined to each by a dashed tether. The missing name
    lives in the hover tooltip; it is only drawn as a text label when
    ``show_labels`` is set, so ghosts read like every other node (clean by
    default, named on hover)."""
    if not broken_links:
        return ""
    out: list[str] = []
    for gi, group in enumerate(group_broken_links(broken_links, site_roots)):
        key = group["target"]
        sources = [s for s in group["sources"] if s in pos]
        if not sources:
            continue
        # Anchor the shared ghost at the centroid of its sources, pushed radially
        # outward so it clears the cluster; fan distinct ghosts apart.
        cx = sum(pos[s][0] for s in sources) / len(sources)
        cy = sum(pos[s][1] for s in sources) / len(sources)
        ang = 0.6 + gi * 0.9
        off = max(radius(s) for s in sources) + 40
        gx, gy = cx + off * math.cos(ang), cy + off * math.sin(ang)
        for s in sources:
            sx, sy = pos[s]
            out.append(
                f'<line x1="{sx:.1f}" y1="{sy:.1f}" x2="{gx:.1f}" y2="{gy:.1f}" '
                f'stroke="{GHOST_COLOR}" stroke-width="1.2" stroke-dasharray="4,3" opacity="0.85"/>'
            )
        n = len(sources)
        srcs = ", ".join(sources)
        tip = html.escape(
            f"BROKEN LINK ({n} source{'s' if n != 1 else ''})\n"
            f"{srcs} -> {key}\nmissing file: create it or fix the links",
            quote=False)
        data = data_attrs({"path": key, "status": "broken", "sources": srcs, "source-count": n})
        out.append(
            f'<circle cx="{gx:.1f}" cy="{gy:.1f}" r="7" fill="#ffffff" '
            f'stroke="{GHOST_COLOR}" stroke-width="1.6" stroke-dasharray="3,2"{data}>'
            f'<title>{tip}</title></circle>'
        )
        if show_labels:
            out.append(
                f'<text x="{gx:.1f}" y="{gy - 11:.1f}" font-size="10" fill="{GHOST_COLOR}" '
                f'text-anchor="middle">{html.escape(Path(key).name)}</text>'
            )
    return "\n".join(out)


def _normalize_edge_kind(kind: str) -> str:
    """An edge with no kind, or an unknown one, draws as a link."""
    return kind if kind in _EDGE_STYLE else "link"


def _edge_attrs(kind: str) -> str:
    """Presentation attributes for one edge kind; an unknown kind draws as a link."""
    kind = _normalize_edge_kind(kind)
    style = " ".join(f'{k}="{v}"' for k, v in _EDGE_STYLE[kind].items() if v is not None)
    cap = ' stroke-linecap="round"' if _EDGE_STYLE[kind]["stroke-dasharray"] else ""
    return f'{style}{cap}'


def _edge_legend(mid: float, y: float) -> list[str]:
    """One centred row with a sample line per edge kind, styled as the edges."""
    items = [("link", "link"), ("reference", "reference (backticked path)")]
    out: list[str] = []
    x = mid - 150
    for kind, label in items:
        out.append(f'<line data-legend-kind="{kind}" x1="{x:.0f}" y1="{y - 4:.0f}" '
                   f'x2="{x + 28:.0f}" y2="{y - 4:.0f}" {_edge_attrs(kind)}/>')
        out.append(f'<text x="{x + 34:.0f}" y="{y:.0f}" font-size="13">{label}</text>')
        x += 110
    return out


def _node_sizes(nodes: list[str], size_mode: str, repo_root: Path,
                pr: dict[str, float]) -> tuple[dict[str, float], str]:
    """Node size metric: file length (lines) or link-graph centrality."""
    if size_mode == "lines":
        return {x: _doc_lines(repo_root, x) for x in nodes}, "file length (lines)"
    return {x: pr.get(x, 0.0) for x in nodes}, "link-graph centrality"


def _staleness_channels(
    nodes: list[str], staleness: StalenessByDoc,
) -> tuple[dict[str, float], dict[str, float], dict[str, str]]:
    """Per-node days stale, subject churn, and the hatch fill for unmeasured docs.

    A node the staleness scan never measured (a `.claude/` doc a reference
    brought in, or every doc when the scan returned none) is hatched, not painted
    as if a 0d / zero-churn value were known (#1360)."""
    days = {x: float(staleness.get(x, {}).get("last_commit_days") or 0) for x in nodes}
    churn = {x: float(staleness.get(x, {}).get("code_churn_in_window") or 0) for x in nodes}
    unmeasured = {x: UNMEASURED_FILL for x in nodes if x not in staleness}
    return days, churn, unmeasured


class _NodePainter:
    """Per-node size, fill, stroke and tooltip for one render.

    The encoding choices (size metric, colour mode) are resolved once here and
    applied to each node. Fill colour: default "staleness" reuses the
    docs-staleness heatmap grammar (hue = days stale, blended toward grey by the
    churn of the code the doc describes) so the two doc views speak one colour
    language. "status" is the older navigability-by-colour mode, kept as an
    option."""

    def __init__(self, result: DocGraphResult, nodes: list[str], repo_root: Path, *,
                 size_mode: str, colour: str, staleness: StalenessByDoc | None) -> None:
        graph = result.graph
        assert graph is not None, "main() rejects a doc graph result with no graph"
        pr = result.pagerank or {x: 1.0 / max(len(nodes), 1) for x in nodes}
        self.in_deg: dict[str, int] = dict(graph.in_degree())
        self.out_deg: dict[str, int] = dict(graph.out_degree())
        self.entries = set(result.entry_points)
        self.unreachable = set(result.unreachable)
        self.orphans = set(result.orphans)
        self.size_mode = size_mode
        self.colour = colour
        self.sizes, self.size_label = _node_sizes(nodes, size_mode, repo_root, pr)
        self.size_max = max(self.sizes.values(), default=1.0) or 1.0
        self.cmap = plt.get_cmap(STALENESS_CMAP)
        self.days, self.churn, self.unmeasured = _staleness_channels(nodes, staleness or {})
        # Docs the staleness scan measured: the fill, tooltip and data attributes agree (#1360).
        self.stale_measured = {x for x in nodes if x not in self.unmeasured}
        measured = [x for x in nodes if x in self.stale_measured]
        self.day_cap, _ = adaptive_cap([self.days[x] for x in measured])
        self.churn_cap, _ = adaptive_cap([self.churn[x] for x in measured])

    def degree(self, node: str) -> int:
        return self.in_deg.get(node, 0) + self.out_deg.get(node, 0)

    def status(self, node: str) -> str:
        return classify_node(node, self.entries, self.unreachable, self.orphans)

    def fill(self, node: str) -> str:
        if self.colour == "status":
            return _STATUS_COLOR[self.status(node)]
        base = self.cmap(min(self.days[node] / self.day_cap, 1.0) if self.day_cap else 0.0)
        sat = (self.churn[node] / self.churn_cap) if self.churn_cap else 0.0
        return self.unmeasured.get(node) or rgba_to_hex(blend_to_grey(base, sat))

    def radius(self, node: str) -> float:
        return R_MIN + (R_MAX - R_MIN) * math.sqrt(self.sizes.get(node, 0.0) / self.size_max)

    def size_text(self, node: str) -> str:
        lines = round(self.sizes.get(node, 0))
        return (f"{lines} {plural(lines, 'line')}" if self.size_mode == "lines"
                else f"centrality {self.sizes.get(node, 0):.3f}")

    def stroke(self, status: str) -> tuple[str, float, str]:
        """Stroke colour, width and dash attribute for a node of this status.

        Staleness mode frees colour for staleness, so the entry root and orphans
        are called out by stroke (a non-colour cue), not fill. A faint grey base
        stroke keeps pale (fresh) nodes visible on the white canvas."""
        if status == "entry":
            return ENTRY_RING, 3.5, ""
        if self.colour == "staleness" and status == "orphan":
            return ORPHAN_RING, 1.8, ' stroke-dasharray="3,2"'
        return "#b8b8b8", 1.0, ""

    def data(self, node: str, status: str) -> str:
        """The tooltip's values as data attributes (#1360): ``data-path``, ``data-lines`` or
        ``data-centrality``, ``data-in``, ``data-out``, ``data-status`` and, coloured by
        staleness with the doc in the staleness scan, ``data-stale-days`` and
        ``data-subject-churn``; a doc the scan did not measure has neither, never 0."""
        size = self.sizes.get(node, 0)
        measured = self.colour == "staleness" and node in self.stale_measured
        values: dict[str, str | int | None] = {
            "path": node,
            "lines": round(size) if self.size_mode == "lines" else None,
            "centrality": None if self.size_mode == "lines" else f"{size:.3f}",
            "in": self.in_deg.get(node, 0), "out": self.out_deg.get(node, 0), "status": status,
            "stale-days": f"{self.days[node]:.0f}" if measured else None,
            "subject-churn": f"{self.churn[node]:.0f}" if measured else None}
        return data_attrs(values)

    def tooltip(self, node: str, status: str) -> str:
        days_txt = "" if self.colour != "staleness" else (
            "staleness not measured" if node not in self.stale_measured
            else f"{self.days[node]:.0f}d stale, subject churn {self.churn[node]:.0f}")
        return html.escape(
            f"{node}\n{self.size_text(node)} · in {self.in_deg.get(node, 0)} · "
            f"out {self.out_deg.get(node, 0)} · {status}"
            + (f" · {days_txt}" if days_txt else ""),
            quote=False)


def _canvas(layout: str) -> tuple[float, float, float, float]:
    """Canvas width, height, header and footer for a layout.

    Square-ish for the radial layout (it's circular, so a wide canvas wastes the
    sides); wide for the web two-panel. Header = centred title; footer = centred
    legend (radial only)."""
    if layout == "radial":
        return 1180.0, 1230.0, 92.0, 104.0
    return 1600.0, 1000.0, 110.0, 0.0


def _web_positions(graph: nx.DiGraph, nodes: list[str], painter: _NodePainter, cw: float,
                   ch: float) -> tuple[Positions, list[str], float]:
    """Two-panel: linked web (force) + isolated-docs grid.

    Returns the positions, the isolated docs, and the web panel's right edge."""
    pos: Positions = {}
    linked = [x for x in nodes if painter.degree(x) > 0]
    isolated = [x for x in nodes if x not in set(linked)]
    web_right = (0.60 * cw) if isolated else (cw - MARGIN)
    web_rect = (MARGIN, 110, web_right - MARGIN, ch - 110 - MARGIN)
    if linked:
        sub = graph.subgraph(linked).to_undirected()
        raw = nx.spring_layout(sub, k=1.2, iterations=250, seed=np.random.RandomState(42))
        pos.update(_fit_rect(raw, linked, web_rect))
    if isolated:
        orphan_rect = (web_right + 40, 140, (cw - MARGIN) - (web_right + 40), ch - 140 - MARGIN)
        pos.update(_grid_positions(sorted(isolated), orphan_rect))
    return pos, isolated, web_right


def _svg_open(cw: float, ch: float) -> list[str]:
    """The SVG root, its accessible name, styles, background and arrow marker."""
    return [
        '<?xml version="1.0" encoding="UTF-8" standalone="no"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cw:.0f} {ch:.0f}" '
        f'width="{cw:.0f}" height="{ch:.0f}" preserveAspectRatio="xMidYMid meet" '
        'role="img">',
        # A11y: <title>/<desc> as the first children of the root <svg> give the
        # image an accessible name and description (SVG accessibility contract).
        '<title>Documentation Navigability Graph</title>',
        '<desc>Graph showing documentation structure, reachability from entry '
        'point, and staleness indicators</desc>',
        '<style>',
        # :not([fill]) keeps the default from overriding a text's own fill
        # attribute (a stylesheet rule beats an SVG presentation attribute).
        '  text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }',
        '  text:not([fill]) { fill: #1a1a1a; }',
        '  circle:hover { stroke: #000; stroke-width: 2; }',
        '</style>',
        f'<rect x="0" y="0" width="{cw:.0f}" height="{ch:.0f}" fill="#ffffff"/>',
        '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="6" markerHeight="6" orient="auto-start-reverse">'
        f'<path d="M0,0 L10,5 L0,10 z" fill="{EDGE_COLOR}"/></marker></defs>',
    ]


def _isolated_panel(count: int, web_right: float, cw: float, ch: float) -> list[str]:
    """A labelled bin for the isolated docs, separated from the web."""
    ox = web_right + 16
    return [
        f'<rect x="{ox:.0f}" y="104" width="{(cw - MARGIN) - ox:.0f}" '
        f'height="{ch - 104 - MARGIN + 16:.0f}" rx="10" fill="#fcf0f0" stroke="#f1c0c0"/>',
        f'<text x="{ox + 16:.0f}" y="130" font-size="15" font-weight="600" fill="#86181d">'
        f'{count} isolated {plural(count, "doc")} - no link in or out</text>',
    ]


def _edge_lines(graph: nx.DiGraph, pos: Positions, radius: Callable[[str], float]) -> list[str]:
    """Edges, drawn first so they sit under the nodes. Each arrow is pulled back
    to the target's rim."""
    out: list[str] = []
    for u, v, kind in graph.edges(data="kind", default="link"):
        if u not in pos or v not in pos:
            continue
        x1, y1 = pos[u]
        x2, y2 = pos[v]
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy) or 1.0
        rt = radius(v) + 3
        ex, ey = x2 - dx / dist * rt, y2 - dy / dist * rt
        out.append(
            f'<line data-edge-kind="{_normalize_edge_kind(kind)}" '
            f'x1="{x1:.1f}" y1="{y1:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
            f'{_edge_attrs(kind)} marker-end="url(#arrow)"/>'
        )
    return out


def _node_circles(nodes: list[str], pos: Positions, painter: _NodePainter,
                  show_labels: bool) -> list[str]:
    """One circle per doc, its path and stats in a hover tooltip, then the
    opt-in (--labels) filename labels drawn above all circles."""
    out: list[str] = []
    label_nodes: list[tuple[float, float, float, str]] = []
    for node in nodes:
        x, y = pos[node]
        r = painter.radius(node)
        status = painter.status(node)
        stroke, sw, dash = painter.stroke(status)
        out.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{painter.fill(node)}" '
            f'stroke="{stroke}" stroke-width="{sw}"{dash}{painter.data(node, status)}>'
            f'<title>{painter.tooltip(node, status)}</title></circle>'
        )
        if show_labels and (status == "entry" or painter.degree(node) > 0):
            label_nodes.append((x, y, r, Path(node).name))
    for x, y, r, name in label_nodes:
        out.append(
            f'<text x="{x:.1f}" y="{y - r - 3:.1f}" font-size="11" '
            f'text-anchor="middle">{html.escape(name)}</text>'
        )
    return out


def render(result: DocGraphResult, out_path: Path, repo_root: Path, *, layout: str = "radial",
           size_mode: str = "lines", colour: str = "staleness",
           staleness: StalenessByDoc | None = None, show_labels: bool = False) -> None:
    graph = result.graph
    assert graph is not None, "main() rejects a doc graph result with no graph"
    nodes = list(graph.nodes())
    n = len(nodes)
    painter = _NodePainter(result, nodes, repo_root, size_mode=size_mode,
                           colour=colour, staleness=staleness)

    cw, ch, header, footer = _canvas(layout)
    isolated: list[str] = []
    web_right = 0.0
    if layout == "radial":
        cx, cy = cw / 2, header + (ch - header - footer) / 2
        fit = min(cw, ch - header - footer) / 2 - R_MAX - 10
        pos = _radial_positions(graph, painter.entries, cx, cy, fit)
    else:
        pos, isolated, web_right = _web_positions(graph, nodes, painter, cw, ch)

    parts = _svg_open(cw, ch)
    if isolated:
        parts.extend(_isolated_panel(len(isolated), web_right, cw, ch))
    parts.extend(_edge_lines(graph, pos, painter.radius))
    parts.extend(_node_circles(nodes, pos, painter, show_labels))
    parts.append(_render_ghosts(result.broken_links, pos, painter.radius, show_labels,
                                graph.graph.get("site_roots", ())))
    parts.append(_title(result, n, cw))
    parts.append(_legend(painter.size_label, layout, colour, cw, ch, footer))
    parts.append('</svg>')
    out_path.write_text(scope_svg("\n".join(parts), SCOPES["doc-graph"]), encoding="utf-8")

    print(f"wrote {out_path}  ({_graph_counts(result, n)})")
    print(f"orphan-rate {result.orphan_rate:.0%}  reachable-from-entry "
          f"{result.reachability_pct:.0%}  entries={sorted(painter.entries)}")


def _graph_counts(result: DocGraphResult, n: int) -> str:
    """'3 docs, 1 edge, 1 island': the counts the title and stdout summary share."""
    assert result.graph is not None, "main() rejects a doc graph result with no graph"
    edges = result.graph.number_of_edges()
    islands = result.island_count
    return (f"{n} {plural(n, 'doc')}, {edges} {plural(edges, 'edge')}, "
            f"{islands} {plural(islands, 'island')}")


def _title(result: DocGraphResult, n: int, cw: float) -> str:
    """Two centred lines at the top: headline + one-line stats."""
    mid = cw / 2
    links = len(result.broken_links)
    roots = result.graph.graph.get("site_roots", ()) if result.graph is not None else ()
    ghosts = len(group_broken_links(result.broken_links, roots))
    if not links:
        broken_clause = ""
    elif ghosts < links:
        # Several links point at the same absent file; show the link total and
        # the smaller count of distinct missing files they collapse to.
        broken_clause = (f' · {links} broken {plural(links, "link")} to '
                         f'{ghosts} missing {plural(ghosts, "file")}')
    else:
        broken_clause = f' · {links} broken {plural(links, "link")}'
    return "\n".join([
        f'<text x="{mid:.0f}" y="40" font-size="24" font-weight="600" '
        f'text-anchor="middle">Doc map - {_graph_counts(result, n)}</text>',
        f'<text x="{mid:.0f}" y="66" font-size="14" fill="#555" text-anchor="middle">'
        f'{result.orphan_rate:.0%} orphaned · {result.reachability_pct:.0%} '
        f'reachable from the entry point'
        + broken_clause
        + '</text>',
    ])


def _legend(size_label: str, layout: str, colour: str, cw: float, ch: float,
            footer: float) -> str:
    """Centred key. For the radial layout it sits in the bottom footer band; for
    the web layout it falls back to a top-left strip."""
    mid = cw / 2
    y = (ch - footer / 2) if footer else 86
    out: list[str] = []
    if colour == "staleness":
        struct = ("rings = link-distance from entry · rim = unreachable"
                  if layout == "radial" else "loose dots = orphans")
        out.append(
            '<defs><linearGradient id="stalegrad" x1="0" y1="0" x2="1" y2="0">'
            '<stop offset="0" stop-color="#fff7ec"/><stop offset="0.5" stop-color="#fc8d59"/>'
            '<stop offset="1" stop-color="#7f0000"/></linearGradient>'
            + _UNMEASURED_PATTERN + '</defs>'
        )
        # Row 1, centred: gradient (flanked by plain words, no arrow glyph that
        # some SVG renderers tofu) + entry + orphan markers.
        gx = mid - 330
        out.append(f'<text x="{gx - 6:.0f}" y="{y - 16:.0f}" font-size="12" fill="#555" '
                   'text-anchor="end">stable</text>')
        out.append(f'<rect x="{gx:.0f}" y="{y - 27:.0f}" width="110" height="12" rx="3" fill="url(#stalegrad)"/>')
        out.append(f'<text x="{gx + 116:.0f}" y="{y - 16:.0f}" font-size="12" fill="#555">stale map</text>')
        ux = mid - 125
        out.append(f'<circle cx="{ux:.0f}" cy="{y - 20:.0f}" r="8" fill="{UNMEASURED_FILL}" '
                   'stroke="#b8b8b8" stroke-width="1"/>')
        out.append(f'<text x="{ux + 14:.0f}" y="{y - 16:.0f}" font-size="13">not measured</text>')
        ex = mid + 10
        out.append(f'<circle cx="{ex:.0f}" cy="{y - 20:.0f}" r="8" fill="#dddddd" stroke="{ENTRY_RING}" stroke-width="3"/>')
        out.append(f'<text x="{ex + 14:.0f}" y="{y - 16:.0f}" font-size="13">entry</text>')
        ox = mid + 105
        out.append(f'<circle cx="{ox:.0f}" cy="{y - 20:.0f}" r="8" fill="#dddddd" stroke="{ORPHAN_RING}" '
                   'stroke-width="2" stroke-dasharray="3,2"/>')
        out.append(f'<text x="{ox + 14:.0f}" y="{y - 16:.0f}" font-size="13">orphan</text>')
        gh = mid + 205
        out.append(f'<circle cx="{gh:.0f}" cy="{y - 20:.0f}" r="8" fill="#ffffff" stroke="{GHOST_COLOR}" '
                   'stroke-width="1.8" stroke-dasharray="3,2"/>')
        out.append(f'<text x="{gh + 14:.0f}" y="{y - 16:.0f}" font-size="13">ghost (broken link)</text>')
        out.extend(_edge_legend(mid, y + 3))
        out.append(f'<text x="{mid:.0f}" y="{y + 20:.0f}" font-size="12" fill="#555" '
                   f'text-anchor="middle">colour = staleness · size = {size_label} · {struct}</text>')
        return "\n".join(out)
    # Status mode: discrete swatches, centred.
    swatches = [(COLOR_ENTRY, "entry"), (COLOR_REACHABLE, "reachable"),
                (COLOR_ISLAND, "island"), (COLOR_ORPHAN, "orphan")]
    total = sum(34 + len(lbl) * 7.2 for _, lbl in swatches)
    x = mid - total / 2
    for color, label in swatches:
        out.append(f'<circle cx="{x + 6:.0f}" cy="{y - 4:.0f}" r="7" fill="{color}"/>')
        out.append(f'<text x="{x + 20:.0f}" y="{y:.0f}" font-size="13">{label}</text>')
        x += 34 + len(label) * 7.2
    out.extend(_edge_legend(mid, y + 24))
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Render the doc link-graph as a navigability node diagram.")
    ap.add_argument("path", type=Path, help="Directory to analyse")
    ap.add_argument("-o", "--out", type=Path,
                    help="Output SVG path (default ./doc-graph-<folder>.svg)")
    ap.add_argument("--layout", choices=["radial", "web"], default="radial",
                    help="radial: concentric rings by link-distance from entry "
                         "(rim = unreachable). web: force-directed cluster + "
                         "isolated-docs bin.")
    ap.add_argument("--size", choices=["lines", "centrality"], default="lines",
                    help="Node size metric (default file length in lines).")
    ap.add_argument("--colour", "--color", choices=["staleness", "status"],
                    default="staleness", dest="colour",
                    help="staleness: docs-staleness heatmap grammar (default). "
                         "status: navigability colours (entry/reachable/island/orphan).")
    ap.add_argument("--labels", action="store_true",
                    help="Add inline filename labels (default hover-only).")
    ap.add_argument(
        "--exclude", action="append", default=[], metavar="PATTERN",
        help=("Skip files / directories that match PATTERN. Repeatable. "
              "A plain string (`regulatory-raw`) is treated as a directory "
              "name; a glob (`*.csv`) is matched against the basename. "
              "Extends the built-in defaults. For a durable per-repo list use "
              "`.assess/config.toml` (`exclude_dirs` / `exclude_patterns`); "
              "those are always honoured so the SVG and the scorer compute over "
              "the identical doc set (issue #177)."),
    )
    args = ap.parse_args()

    root = args.path.resolve()
    if not root.is_dir():
        print(f"error: {root} is not a directory", file=sys.stderr)
        return 1

    # Honour the same excludes the scorer applies (`.assess/config.toml` plus
    # any `--exclude`) so the SVG and `lib.docs.doc_graph` compute over the identical
    # doc set rather than reporting different doc counts for one run (issue #177).
    extra_dirs, extra_patterns = resolve_excludes(root, args.exclude)
    working_notes = load_working_notes_config(root)

    result = build_doc_graph(
        root,
        extra_exclude_dirs=extra_dirs,
        extra_exclude_patterns=extra_patterns,
        working_notes_dirs=working_notes.dirs,
        working_notes_ignore=working_notes.ignore,
    )
    if not result.available:
        print(f"error: doc graph unavailable - {result.reason}", file=sys.stderr)
        return 1
    if result.doc_count == 0 or result.graph is None:
        print("error: no docs to graph", file=sys.stderr)
        return 1

    # Staleness data for colour (reuses the same metric as the heatmap).
    staleness_block = analyze_doc_staleness(
        root, doc_to_code_edges=result.doc_to_code_edges,
        extra_exclude_dirs=extra_dirs,
        extra_exclude_patterns=extra_patterns,
        working_notes_trees=[t["path"] for t in result.excluded_working_notes_trees])
    staleness = {d["path"]: d for d in staleness_block.get("docs", [])}

    out = args.out or Path(f"doc-graph-{root.name}.svg")
    render(result, out, root, layout=args.layout, size_mode=args.size,
           colour=args.colour, staleness=staleness,
           show_labels=args.labels)
    return 0


if __name__ == "__main__":
    sys.exit(main())
