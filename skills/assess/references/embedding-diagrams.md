# Embedding the diagrams in a page

Every diagram `/assess` and `/fleet` draw is a standalone SVG. Opened on its own, each part's
details show as the browser's native `<title>` tooltip. A host page that shows the diagrams,
such as a team report or a fleet page, needs two things to keep those details: an embed that
lets the SVG receive events, and the tooltip helper.

## Use an inline or `<object>` embed, not `<img>`

A browser draws an `<img>` SVG as a static picture. It gets no pointer events, so neither the
native `<title>` tooltip nor any script can show a part's details. A touch screen has no hover
at all.

| Embed | Details on hover and tap | Note |
|---|---|---|
| Inline `<svg>` in the page | Yes, with the helper | Each diagram is scoped (`scripts/lib/svg_scope.py`): its styles and ids stay inside it, so several can sit on one page beside the host's own `rect` and `text`. |
| `<object type="image/svg+xml" data="...">` | Yes, with the helper | Served from the same origin as the page, or the helper cannot reach inside it. |
| `<img src="...">`, or a CSS background | No | A picture only. A Markdown image link renders this way. |

A page builder that inlines a diagram passes it through `inline_svg` in
`skills/assess/scripts/lib/svg_inline.py` (relative to the repository root): it sanitises the
markup, keeps or adds the scope, and returns None for a diagram that should stay an image. The
fleet page uses it (#1362).

Only generated HTML pages inline diagrams. `assess-report.md` keeps a relative image link per
SVG, because GitHub strips inline SVG and scripts from markdown. `/assess` itself writes no
HTML page today; the fleet page (`fleet-view.html`) is the toolkit's one built page, and a
future page builder takes the same two steps: `inline_svg` for each diagram, and the helper.

## The tooltip helper

`skills/assess/templates/diagram-tooltip.js` (relative to the repository root) is a single
script with no dependencies and no network requests. A page the toolkit builds ships it by
default: `helper_script()` in `skills/assess/scripts/lib/diagram_tooltip.py` returns it as one
inline `<script id="diagram-tooltip">` block, which the fleet page includes once (#1364), so no
host-side code is needed. A host page of your own can copy it next to the page and include it
once:

```html
<script src="diagram-tooltip.js"></script>
```

On load it attaches to the page and to every `<object>` holding an SVG. For a diagram added
later, call `DiagramTooltip.attach(element)`. To word the tooltip yourself, pass
`{format: function (part, title) { return "..."; }}`, where `title` is the part's `<title>`
text (the helper empties the `<title>` itself while its tooltip shows).

What it does:

- **Content.** The tooltip lists the part's `data-*` attributes, one `name: value` line each.
  It leaves out the model ids `data-row` and `data-condition`, which `data-practice` and
  `data-gate` name, and a code beside its readable twin (`data-category` beside
  `data-category-label`, `data-state` beside `data-state-label`, `data-tag` beside
  `data-tag-title`). A state code with no twin stays, such as `data-cell="not_measured"` or
  `data-status="orphan"`: with the `<title>` muted, it is the only record of that state. A part
  with no data attributes shows its `<title>` text instead. The helper never parses the
  `<title>` wording.
- **Pointer.** Mouse and pen show the tooltip on hover and hide it when the pointer leaves the
  part. A click on a part pins it: hover no longer moves or hides it. A click on another part
  moves the pin there; a click off any part, a scroll or Escape hides it. A second click on the
  pinned part unpins it, so it is a hover tooltip again and hides when the pointer leaves.
- **Touch.** The first tap shows it; a second tap, a tap elsewhere, a scroll or Escape hides it. Taps
  are read on `pointerup`, because iOS Safari fires no `click` from a plain SVG element.
- **Links.** No diagram draws a link today. On a part inside an `<a>`, a mouse click follows
  the link; on touch the first tap shows the tooltip and the second follows the link.
- **Theme.** It follows the viewer's light or dark scheme. A host overrides the colours with
  `--diagram-tooltip-bg`, `--diagram-tooltip-fg` and `--diagram-tooltip-border`.
- **Native tooltip.** While its tooltip shows, it empties the part's `<title>` so the browser's
  own tooltip does not show as well, and restores it on hide.

## What each diagram carries

Each part with a `<title>` carries the values its title shows as `data-*` attributes, written
as plain values: numbers without thousands separators or units. A value the run did not
measure is left out, never written as 0. Codes such as `data-category`, `data-state` and
`data-cell` name the state the title words.

| Diagram | Part | Data attributes |
|---|---|---|
| `complexity-heatmap.svg` | block | `data-path`, `data-loc`, `data-ccn`, `data-tokens`, `data-commits`; the root carries `data-churn-window` |
| `doc-graph.svg` | doc | `data-path`, `data-lines` or `data-centrality`, `data-in`, `data-out`, `data-status`, `data-stale-days`, `data-subject-churn` |
| `doc-graph.svg` | broken link | `data-path`, `data-status="broken"`, `data-sources`, `data-source-count` |
| `instruction-map.svg` | block | `data-path`, `data-kind`, `data-load`, `data-tokens`, `data-token-family`, `data-conditional-share`, `data-nested-conditions`, `data-nested-per-unit`, `data-directive-density`, `data-band`, `data-commits`, `data-disclosure-breaks`; each marker carries `data-marker` (`always` or `disclosure`) and `data-for` |
| `evidence-waffle.svg` | square | `data-practice`, `data-level`, `data-category`, `data-category-label`, `data-reason` |
| `package-map.svg` | bar, cell | `data-package`, `data-loc`; `data-from`, `data-to`, `data-imports`, `data-bypass` |
| `doc-drift.svg` | bar | `data-path`, `data-ratio`, `data-behind` |
| `review-strip.svg` | tick | `data-state`, `data-state-label`, `data-review-bot` |
| `tag-profile.svg` (both) | row | `data-tag`, `data-state`, `data-why` |
| `heatmap.svg` (fleet) | cell | `data-group`, `data-practice`, `data-level` or `data-floor`, `data-top`, `data-missing`, `data-unknown-repos`, `data-change` |
| `tag-heatmap.svg` | row | `data-row`, and `data-unit` under `--full` |
| `tag-heatmap.svg` | cell | `data-tag`, `data-tag-title`, `data-percent-met`, `data-met`, `data-measured`, `data-verified`, `data-not-measured`, `data-hazards`, `data-declined` |
| `one-change-away.svg` | bar | `data-condition`, `data-gate`, `data-practice`, `data-step` |
| `shared-tooling.svg` | link | `data-repo`, `data-item`, `data-refs` |
| `radar.svg` | point | `data-row`, `data-unit`, `data-practice`, `data-met`, `data-measured`, `data-repos` |
| `trend.svg` | point | `data-group`, `data-step`, `data-measured`, `data-repos`, `data-run` |
| `slope.svg` | line | `data-group`, `data-then`, `data-now`, `data-change`, `data-measured-then`, `data-repos-then`, `data-measured-now`, `data-repos-now` |
| any | truncated label | `data-label`, the full text |

The step ladder and the Step movement grid carry no per-part `<title>`, so there is nothing
more to show. `skills/assess/tests/test_diagram_data_attrs.py` checks that every titled part
carries its title's values.

Counts-only and hashed runs write the same names and hashes into the attributes as into the
titles, so an attribute never shows more than its title does.
