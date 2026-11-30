"""The inline CSS and JavaScript of ``fleet-view.html`` (#946), kept apart from the page builder.

``STYLE`` is the page's stylesheet: the #743 palette as CSS custom properties, redefined under
``prefers-color-scheme: dark``, a hatched fill for not-measured cells, and a layout that works
at phone width. ``SCRIPT`` renders the page from the embedded bundle (``fleet_page_data``).

The script computes no level, Step or achievement: it filters the bundle to the pinned unit and
words what it finds. Its parts:

- **Data interface.** ``staticSource(bundle)`` returns ``{load, subscribeTargets}``; a page
  that defines ``window.FleetViewSource`` before the script (the live artifact, #949,
  ``lib/fleet/fleet_page_live.py``) supplies its own, and may add ``setTarget(view, unit, step)``,
  ``canSetTarget()`` (a promise; the entry is drawn only when it resolves ``true``) and
  ``history(docId)`` (a promise of ``[{run, step}]``, the unit's published runs). Target entry is
  drawn only when ``setTarget`` is a function, ``canSetTarget`` says yes and the unit carries a
  ``target_id``, so a static page has none. A target the source reports with ``pending: true``
  (set on the page, not yet read by a run) is shown as set, with its progress to come; a
  ``target_note`` in the bundle says why a page offers no entry.
- **Sections.** ``SECTIONS`` lists the section renderers in page order: Fleet at a glance (the
  front screen, #1255, from the bundle's ``front``: Step counts, each with those whose next Step
  reads not measured (#1640), moves, one change away, gates
  ranked by the repositories each would move, team units by name, each a button that opens it in
  the ownership view), then Practice packs (a ``--pack`` run's per-pack counts, #1276), then
  Since last run, Where this unit stands, Capability by Step and practice (#1644, and #1815: the bundle's ``lead`` entries come
  first under "Decisions that lead" and are not repeated; each Step and
  team practice in model order, each with its ``decides`` line, then its evidence classes and
  what the bundle says of the unit, then its ``blind_to`` line; a line the model lacks is left
  out), Your target, Drill-down, Practice shape (#1368: one
  radar per unit in the shown unit's subtree, by label and never overlaid, each spoke a practice
  in ``radar.axes`` at met/measured, an unmeasured spoke a break in the outline with no point,
  then the same counts as a table; above 8 spokes each spoke is labelled by its number, the title
  in the spoke's ``<title>`` and the table's practice column under the same number), Fleet pictures (the #705 design order:
  each picture inlined from its sanitised, scoped ``svg`` when it has per-part details, an ``<img>`` otherwise, with a
  link that saves the full-size SVG, #1362; ``contain: paint`` on its box clips whatever an inlined SVG
  draws to its own figure). An inlined picture also has a "View full size" button (#1338):
  ``openViewer`` clones its SVG, ids removed so the page keeps one of each, at its drawn size into
  a modal dialog over the page, where the document-wide tooltip helper shows each part's details;
  Close, Escape or a click outside the dialog closes it and returns focus to the button, and Tab
  wraps through Close, the scrollable diagram box and any link in the diagram. A root with only a
  ``viewBox`` opens at the viewBox size. Tests: ``tests/test_fleet_page_viewer.py``.
- **Drill-down tiers** (#1625): unit breadcrumbs, then a unit's repository-by-condition grid,
  then a repository's detail with its truth tags (met and unmet counts, from the bundle), then a
  tag's conditions (from the bundle's ``tags[].conditions``) each with its state as the grid shows
  it (the practice's reading: held when it reads at or above the condition's level, not measured
  with its reason) and the next Step's needs, then one condition's hover lines (``cellTitle``), whose
  reading names the cell's next condition: "Next condition" when that is not the one selected.
  The next Step's needs read the same in the hover and the tag tier: both come from ``needs``.
  The tag counts are the level result's counted conditions and the states are the grid's
  readings, so a listed but uncounted condition can read held with 0 met; the page says so.
  ``state`` carries ``repo``, ``tag`` and ``cond`` (``{row, level}``); a click on a tier above
  clears the tiers below it.
- **Shard navigation** (#950): a page carrying ``shard`` (``fleet_page_live``) opens on its top-level
  unit, names itself as one page of a sharded fleet with a link to the index, starts the
  breadcrumb at the index, and in the system view says how many of the system's repositories each
  other shard holds, with a link to it. A link is written only for a ``https://claude.ai/`` URL.
- **Pinned unit.** A per-viewer ``localStorage`` key, read and written inside try/catch; the
  page opens on the ownership root without it.
- **Order.** Units and repositories are listed by label, never by rank.
- **Page text talks about the repositories, not the tool.** No toolkit issue number, bug,
  limitation or roadmap item reaches the page, comments in the script included. Each rendered
  section that shows a not-measured reading carries ``CONFIRM`` once (``measuredNote``), and a hover
  that reads one carries it on the line before the needs: what not measured means, that a full assessment run on the
  repository settles most readings, and that a reason naming the platform or its settings also
  needs access to the hosting settings. Tests: ``tests/test_fleet_page_text.py``.

``renderPage(bundle, state, targets, canSet, extra)`` returns the HTML of the whole app and
``cellTitle(bundle, repo, cell, level)`` a heatmap cell's hover text (``level`` the selected
condition's, in the drill-down only), both pure, so a Node test
(``tests/test_fleet_page.py``) runs them on the fixture without a browser.
"""
from __future__ import annotations

STYLE = """
:root{--bg:#ffffff;--fg:#1d2321;--muted:#5d6763;--rule:#d9dedb;--panel:#f6f7f6;--accent:#1f6f6b;
--l0:#ffffe5;--l1:#d9f0a3;--l2:#78c679;--l3:#238443;--lt:#1a1a1a;--ltd:#ffffff;--unk:#9aa39f}
@media (prefers-color-scheme: dark){:root{--bg:#1a201e;--fg:#e6ebe8;--muted:#9aa5a0;--rule:#2c3532;
--panel:#232a28;--accent:#5fb8b1;--unk:#5f6a66}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Helvetica,Arial,sans-serif}
main{max-width:960px;margin:0 auto;padding:16px}
h1{font-size:22px;margin:8px 0 4px}h2{font-size:18px;margin:28px 0 8px;border-bottom:1px solid var(--rule);padding-bottom:4px}
.muted{color:var(--muted)}.panel{background:var(--panel);border-radius:8px;padding:10px 12px;margin:8px 0}
ul{padding-left:20px;margin:6px 0}
button.link{background:none;border:0;padding:0;color:var(--accent);cursor:pointer;font:inherit;text-decoration:underline}
button.pin{margin-left:8px;font:inherit;font-size:13px}
nav.crumbs{margin:6px 0 10px;font-size:14px}nav.crumbs span.sep{color:var(--muted);margin:0 6px}
.grid{overflow-x:auto}table{border-collapse:collapse;font-size:13px}
th,td{border:1px solid var(--rule);padding:4px 6px;text-align:center}th.repo{text-align:left;font-weight:normal}
td.l0{background:var(--l0);color:var(--lt)}td.l1{background:var(--l1);color:var(--lt)}
td.l2{background:var(--l2);color:var(--lt)}td.l3{background:var(--l3);color:var(--ltd)}
td.unknown{background:repeating-linear-gradient(45deg,var(--bg) 0 4px,var(--unk) 4px 6px);color:var(--fg);font-style:italic}
.radars{display:flex;flex-wrap:wrap;gap:12px}.radars figure{margin:8px 0;flex:0 1 400px;max-width:100%}
svg.radar{width:100%;height:auto;display:block;font-size:10px;fill:var(--fg);overflow:visible}
svg.radar .ring{fill:none;stroke:var(--rule)}svg.radar .spoke{stroke:var(--rule)}svg.radar .gap{stroke-dasharray:3 3;fill:var(--muted)}
svg.radar .outline{fill:none;stroke:var(--accent);stroke-width:2}svg.radar .point{fill:var(--accent)}
table.radar-table caption{text-align:left;color:var(--muted);padding:4px 0}
.pictures figure{margin:12px 0}.pictures img,.pictures .diagram svg{max-width:100%;height:auto;display:block}
.pictures .actions{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px}.pictures a.full{color:var(--accent)}
.viewer{position:fixed;inset:0;z-index:1000;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center;padding:16px}
.viewer .box{background:var(--bg);color:var(--fg);border:1px solid var(--rule);border-radius:8px;display:flex;flex-direction:column;max-width:100%;max-height:100%;min-width:0}
.viewer .head{display:flex;align-items:center;gap:12px;justify-content:space-between;padding:8px 12px;border-bottom:1px solid var(--rule)}
.viewer .head button{font:inherit;font-size:14px}
.viewer .diagram{overflow:auto;padding:12px;min-height:0}.viewer .diagram:focus-visible{outline:2px solid var(--accent);outline-offset:-2px}
.viewer .diagram svg{max-width:none;height:auto;display:block}
.pictures .diagram{overflow:hidden;contain:paint}
@media (max-width:600px){main{padding:12px}h1{font-size:19px}}
"""

SCRIPT = r"""
(function () {
  "use strict";
  var PIN_KEY = "fleet-view:pinned";
  // How a not-measured reading is settled, in plain words: every section and hover showing one says it.
  var CONFIRM = "Not measured means this run could not read it, never that it is unmet. "
    + "A full assessment run on the repository settles most readings; one whose reason names the "
    + "platform or its settings (such as needs_platform) also needs that run to have access to the "
    + "repository's hosting settings.";
  function measuredNote(html) {
    // once per section, in its visible text: a condition's hover lines, listed in the drill-down,
    // may carry it already; a cell's title attribute does not count, since it shows only on hover
    var shown = html.replace(/<[^>]*>/g, " ");
    return /not measured/i.test(shown) && shown.indexOf(esc(CONFIRM)) < 0 ? html + "<p class=\"muted\">" + esc(CONFIRM) + "</p>" : html;
  }
  function esc(s) {
    return String(s === null || s === undefined ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function plural(n, one, many) { return n + " " + (n === 1 ? one : many); }
  function repos(n) { return plural(n, "repository", "repositories"); }
  function staticSource(bundle) {
    return {
      load: function () { return Promise.resolve(bundle); },
      subscribeTargets: function (cb) { cb(bundle.targets); return function () {}; }
    };
  }
  function units(bundle, view) {
    var v = bundle.views.filter(function (x) { return x.view === view; })[0];
    return v ? v.units : [];
  }
  function unitOf(bundle, view, key) { return units(bundle, view).filter(function (u) { return u.key === key; })[0]; }
  function outLink(url, text) {
    // A link to another artifact of a sharded fleet: the plan writes only claude.ai URLs.
    if (!url || url.indexOf("https://claude.ai/") !== 0) { return esc(text) + " <span class=\"muted\">(not published yet)</span>"; }
    return "<a href=\"" + esc(url) + "\" target=\"_blank\" rel=\"noopener\">" + esc(text) + "</a>";
  }
  function elsewhere(bundle, state) {
    var sh = bundle.shard, mine = sh && state.view === "system" ? sh.elsewhere[state.unit] : null;
    if (!mine || !mine.length) { return ""; }
    return "<p>This page shows only this shard's repositories of the system. In other shards: " + mine.map(function (e) {
      return outLink(e.url, e.unit) + " " + esc("(" + repos(e.repos) + ")");
    }).join(", ") + ".</p>";
  }
  function root(bundle, view) { return units(bundle, view).filter(function (u) { return !u.parent; })[0]; }
  function byKey(a, b) { return a.key < b.key ? -1 : a.key > b.key ? 1 : 0; }
  function children(bundle, view, key) {
    return units(bundle, view).filter(function (u) { return u.parent === key; }).sort(byKey);
  }
  function subtree(bundle, view, key) {
    var out = [key], i = 0;
    while (i < out.length) { children(bundle, view, out[i]).forEach(function (u) { out.push(u.key); }); i += 1; }
    return out;
  }
  function members(bundle, view, key, direct) {
    var keys = direct ? [key] : subtree(bundle, view, key);
    return bundle.repos.filter(function (r) { return keys.indexOf(r.units[view]) >= 0; }).sort(byKey);
  }
  function stepName(bundle, n) {
    var s = bundle.steps.filter(function (x) { return x.step === n; })[0];
    return s ? "Step " + n + " · " + s.name : "Step " + n;
  }
  function gateLine(g) {
    var parts = ["holds back " + repos(g.held)];
    if (g.not_measured) { parts.push(g.not_measured + " of them not measured"); }
    if (g.excluded) { parts.push(g.excluded + " set aside by the owner, so the Step stays unreached"); }
    return "<li><code>" + esc(g.gate) + "</code>: " + esc(parts.join(", ")) + "</li>";
  }
  function since(bundle, state) {
    var keys = subtree(bundle, state.view, state.unit);
    var repoKeys = members(bundle, state.view, state.unit).map(function (r) { return r.key; });
    // unit labels are unique only within a view: a unit's credit matches on its view too
    var mine = bundle.achievements.filter(function (a) {
      return a.view === "repo" ? repoKeys.indexOf(a.unit) >= 0 : a.view === state.view && keys.indexOf(a.unit) >= 0;
    });
    var out = "<h2>Since last run</h2>";
    if (bundle.note) { out += "<p class=\"muted\">" + esc(bundle.note) + "</p>"; }
    out += mine.length ? "<ul>" + mine.map(function (a) { return "<li>" + esc(a.text) + "</li>"; }).join("") + "</ul>"
      : "<p>Nothing new was credited to this unit since the last run.</p>";
    var rc = bundle.recount;
    if (rc) {
      var lines = rc.lines.filter(function (l) { return repoKeys.indexOf(l.repo) >= 0; });
      out += "<div class=\"panel\"><p>Rules changed: this run reads the maturity model under new rules. "
        + "These moves come from the rules, not from the repositories.</p>"
        + (lines.length ? "<ul>" + lines.map(function (l) {
          return "<li>" + esc(l.repo + ": " + l.cause + " on " + l.row) + "</li>";
        }).join("") + "</ul>" : "") + "</div>";
    }
    return out;
  }
  function historyLine(extra, docId) {
    var h = extra && extra.history && docId ? extra.history[docId] : null;
    if (!h || !h.length) { return ""; }
    return "<p class=\"muted\">Published runs: " + h.map(function (e) {
      return esc(e.run + ": " + (e.step === null || e.step === undefined ? "no measured Step" : "Step " + e.step));
    }).join(" · ") + "</p>";
  }
  function stands(bundle, state, extra) {
    var u = unitOf(bundle, state.view, state.unit);
    var out = "<h2>Where this unit stands</h2>";
    if (u.lowest_step === null || u.lowest_step === undefined) {
      out += "<p>No repository below this unit has a measured Step yet (" + esc(u.measured + " of " + repos(u.repos))
        + " measured).</p>";
    } else {
      out += "<p><strong>" + esc(stepName(bundle, u.lowest_step)) + "</strong>, the lowest Step over "
        + esc(u.measured + " of " + repos(u.repos)) + " measured.</p>";
      if (u.next) {
        out += "<p>" + esc(stepName(bundle, u.next.step)) + " unlocks when these gates hold:</p><ul>"
          + u.next.gates.filter(function (g) { return g.held > 0; }).map(gateLine).join("") + "</ul>";
      } else {
        out += "<p>Every measured repository is at the top Step.</p>";
      }
    }
    var titles = {};
    bundle.tags.forEach(function (t) { titles[t.tag] = t.title; });
    out += "<p class=\"muted\">Practices met by truth tag: " + u.tags.map(function (c) {
      return esc(titles[c.tag] || c.tag) + " " + (c.measured ? esc(c.met + " of " + c.measured) : "not measured");
    }).join(" · ") + "</p>";
    return out + historyLine(extra, u.doc_id);
  }
  function capLine(label, text) { return text ? "<li>" + label + ": " + esc(text) + "</li>" : ""; }
  function capEntry(head, entry, evidence) {
    var classes = entry.evidence && entry.evidence.length ? " (" + entry.evidence.join(", ") + ")" : "";
    return "<li><strong>" + esc(head) + "</strong><ul>" + capLine("Decides", entry.decides)
      + "<li>Evidence" + esc(classes) + ": " + esc(evidence) + "</li>" + capLine("Limits", entry.blind_to) + "</ul></li>";
  }
  function capability(bundle, state) {
    var u = unitOf(bundle, state.view, state.unit);
    var out = "<h2>Capability by Step and practice</h2><p class=\"muted\">Each Step and practice opens with the "
      + "decision it supports, then the evidence class and what this run read, then what that evidence cannot show.</p>";
    var low = u.lowest_step, nxt = u.next ? u.next.step : null;
    function stepEntry(s) {
      var line = low === null || low === undefined ? "no repository below this unit has a measured Step"
        : s.step <= low ? "held by every measured repository below this unit (" + u.measured + " of " + repos(u.repos) + ")"
        : s.step === nxt ? "the next Step for this unit" : "above the next Step for this unit";
      return capEntry(stepName(bundle, s.step), s, line + ".");
    }
    function rowEntry(r, i) {
      var p = (u.practice || []).filter(function (x) { return x.row === i; })[0];
      var line = r.hazard ? "a harm, not a practice: the drill-down shows which repositories are free of it"
        : share(p) === null ? "not measured below this unit"
        : p.met + " of " + p.measured + " measured repositories at the top level";
      return capEntry(r.title, r, line + ".");
    }
    function list(heading, entries) { return entries.length ? heading + "<ul>" + entries.join("") + "</ul>" : ""; }
    var lead = bundle.lead || [];
    function leads(key, value) { return lead.some(function (x) { return x[key] === value; }); }
    out += list("<h3>Decisions that lead</h3><p class=\"muted\">The maturity model names these decisions for its "
      + "reader. They read first, in its order, and are not repeated below.</p>", lead.map(function (x) {
      return x.step === undefined ? rowEntry(bundle.rows[x.row], x.row)
        : stepEntry(bundle.steps.filter(function (s) { return s.step === x.step; })[0]);
    }));
    out += list("<h3>Steps</h3>", bundle.steps.filter(function (s) { return !leads("step", s.step); }).map(stepEntry));
    return out + list("<h3>Practices</h3>", bundle.rows.map(function (r, i) {
      return leads("row", i) ? "" : rowEntry(r, i);
    }).filter(Boolean));
  }
  function target(bundle, state, targets, canSet) {
    var mine = (targets || []).filter(function (x) { return x.view === state.view && x.unit === state.unit; });
    var t = mine.filter(function (x) { return !x.pending; })[0];
    var p = mine.filter(function (x) { return x.pending; })[0];
    var u = unitOf(bundle, state.view, state.unit);
    var out = "<h2>Your target</h2>";
    if (p && (!t || t.step !== p.step)) {
      out += "<p>A target of " + esc(stepName(bundle, p.step)) + " was set on this page. Its progress shows after "
        + "the next run.</p>";
    }
    if (!t) {
      if (!p) { out += "<p>No Step target is set for this unit.</p>"; }
    } else if (t.distance === 0) {
      out += "<p>Target " + esc(stepName(bundle, t.step)) + " is reached.</p>";
    } else {
      out += "<p>Target " + esc(stepName(bundle, t.step)) + ". "
        + (t.distance === null ? "No repository below this unit is measured yet." : esc(plural(t.distance, "Step", "Steps") + " to go, "
          + repos(t.held) + " below it.")) + "</p>";
      if (t.missing.length) {
        out += "<p>Gates not yet held:</p><ul>" + t.missing.map(gateLine).join("") + "</ul>";
      }
    }
    if (bundle.target_note) { out += "<p class=\"muted\">" + esc(bundle.target_note) + "</p>"; }
    if (canSet && u.target_id) {
      out += "<p><label>Set a Step target <select id=\"target-step\">" + bundle.steps.map(function (s) {
        return s.step < 2 ? "" : "<option value=\"" + s.step + "\">" + esc(stepName(bundle, s.step)) + "</option>";
      }).join("") + "</select></label> <button data-act=\"set-target\">Set</button> "
        + "<button data-act=\"clear-target\">Clear</button></p>";
    }
    return out;
  }
  function needs(bundle, r, gate, text, end) {
    // the next Step's needs, one wording for the hover (plain text) and the tag tier (HTML)
    if (r.next) {
      return text(stepName(bundle, r.next.step) + " needs: ") + r.next.blockers.map(function (b) {
        return gate(b.gate) + text(b.state === "not_measured" ? " (not measured: " + (b.reason || "no_value") + ")"
          : b.excluded ? " (set aside by the owner)" : "");
      }).join(", ");
    }
    return text(r.step === null || r.step === undefined ? "No measured Step for this repository" : "At the top Step") + end;
  }
  function plain(s) { return s; }
  function cellTitle(bundle, repo, cell, level) {
    // ``level``: the condition selected in the drill-down; the reading names the cell's next one
    var row = bundle.rows[cell.row];
    var lines = [row.title];
    if (cell.status !== "level") {
      lines.push("State: not measured (" + (cell.reason || "no_value") + "), never read as level 0");
    } else {
      lines.push("State: level " + cell.level + " of " + row.top_level);
    }
    if (cell.signal) {
      var next = cell.next_level === null || cell.next_level === undefined ? null : cell.next_level;
      lines.push((level !== undefined && level !== next ? "Next condition: " : "Condition: ") + row.title + ", level "
        + (next === null ? "next" : next)
        + ", reads " + cell.signal + (cell.value !== null && cell.value !== undefined ? " (measured " + cell.value + ")" : ""));
    }
    if (cell.why) { lines.push("Why: " + cell.why); }
    var last = needs(bundle, repo, plain, plain, "");
    if (/not measured/i.test(lines.join("\n") + last)) { lines.push(CONFIRM); }  // the needs line stays last
    lines.push(last);
    return lines.join("\n");
  }
  function cellClass(bundle, cell) {
    if (cell.status !== "level") { return "unknown"; }
    var top = bundle.rows[cell.row].top_level || 1;
    return "l" + Math.min(3, Math.round(3 * cell.level / top));
  }
  function tagOf(bundle, key) { return bundle.tags.filter(function (t) { return t.tag === key; })[0]; }
  function cellOf(r, row) { return r.cells.filter(function (c) { return c.row === row; })[0]; }
  function condName(bundle, c) { return bundle.rows[c.row].title + ", level " + c.level; }
  function condState(bundle, cell, level) {
    // the state as the condition grid shows it: the practice's reading, never a level worked out here
    if (!cell) { return "not on this repository's grid"; }
    if (cell.status !== "level") { return "not measured (" + (cell.reason || "no_value") + ")"; }
    var reads = "the practice reads level " + cell.level + " of " + bundle.rows[cell.row].top_level;
    return (cell.level >= level ? "held, " : "not held yet, ") + reads;
  }
  function needsLine(bundle, r) {
    return needs(bundle, r, function (g) { return "<code>" + esc(g) + "</code>"; }, esc, ".");
  }
  function tagList(bundle, r) {
    if (!r.tags) { return "<p>Truth tags: not measured for this repository, never read as zero.</p>"; }
    return "<p>Truth tags, each a link to its conditions. The counts are the level result's counted conditions; "
      + "a condition the result lists but does not count is in neither.</p><ul>" + r.tags.map(function (c) {
      var t = tagOf(bundle, c.tag);
      return "<li><button class=\"link\" data-tag=\"" + esc(c.tag) + "\">" + esc(t ? t.title : c.tag) + "</button> "
        // measured 0 is not measured, never a share of 0, as the unit tier reads it
        + esc((c.measured ? c.met + " met, " + c.unmet + " unmet" : "not measured")
          + (c.not_measured ? ", " + plural(c.not_measured, "condition", "conditions") + " not measured" : "")) + "</li>";
    }).join("") + "</ul>";
  }
  function tagDetail(bundle, r, key) {
    var t = tagOf(bundle, key);
    if (!t || !r.tags) { return ""; }
    var out = "<div class=\"panel\"><p><strong>" + esc(t.title) + "</strong> on " + esc(r.key) + "</p>";
    out += t.conditions.length ? "<ul>" + t.conditions.map(function (c) {
      var cell = cellOf(r, c.row), name = esc(condName(bundle, c));  // no cell, no tier below: plain text
      return "<li>" + (cell ? "<button class=\"link\" data-row=\"" + c.row + "\" data-level=\"" + c.level + "\">"
        + name + "</button>" : name) + ": " + esc(condState(bundle, cell, c.level)) + "</li>";
    }).join("") + "</ul>" : "<p>No condition on the team grid carries this tag.</p>";
    out += "<p class=\"muted\">Each state is its practice's reading on the grid, so it can show a condition held "
      + "that the counted met and unmet above leave out.</p>";
    return out + "<p>" + needsLine(bundle, r) + "</p></div>";
  }
  function condDetail(bundle, r, cond) {
    var cell = cellOf(r, cond.row);
    if (!cell || !bundle.rows[cond.row]) { return ""; }
    return "<div class=\"panel\"><p><strong>" + esc(condName(bundle, cond)) + "</strong>: "
      + esc(condState(bundle, cell, cond.level)) + "</p><ul>" + cellTitle(bundle, r, cell, cond.level).split("\n").map(function (l) {
        return "<li>" + esc(l) + "</li>";
      }).join("") + "</ul></div>";
  }
  function repoDetail(bundle, r) {
    var out = "<div class=\"panel\"><p><strong>" + esc(r.key) + "</strong> · "
      + (r.step === null || r.step === undefined ? "no measured Step (" + esc(r.reason || r.status) + ")"
        : esc(stepName(bundle, r.step))) + (r.web_url ? " · <a href=\"" + esc(r.web_url) + "\">open the repository</a>" : "") + "</p>";
    if (r.next) {
      out += "<p>" + esc(stepName(bundle, r.next.step)) + " waits on:</p><ul>" + r.next.blockers.map(function (b) {
        var why = b.state === "not_measured" ? "not measured (" + (b.reason || "no_value") + ")"
          : b.excluded ? "set aside by the owner" : b.state;
        return "<li><code>" + esc(b.gate) + "</code>: " + esc(b.condition + ", " + why) + "</li>";
      }).join("") + "</ul>";
    }
    if (r.exclusions.length) {
      out += "<p>Set aside by the owner in <code>.assess/config.toml</code>, listed and never counted:</p><ul>"
        + r.exclusions.map(function (e) {
          return "<li>" + esc(e.condition + " (" + e.kind + ")" + (e.reason ? ": " + e.reason : "")) + "</li>";
        }).join("") + "</ul>";
    }
    return out + tagList(bundle, r) + "</div>";
  }
  function crumbTail(bundle, state) {
    // repository, then tag, then condition: each a link back up while a tier below it is open
    var sep = "<span class=\"sep\">›</span>", t = state.tag ? tagOf(bundle, state.tag) : null;
    if (!state.repo) { return ""; }
    var out = sep + (t ? "<button class=\"link\" data-repo=\"" + esc(state.repo) + "\">" + esc(state.repo) + "</button>"
      : esc(state.repo));
    if (!t) { return out; }
    out += sep + (state.cond ? "<button class=\"link\" data-tag=\"" + esc(t.tag) + "\">" + esc(t.title) + "</button>"
      : esc(t.title));
    return out + (state.cond && bundle.rows[state.cond.row] ? sep + esc(condName(bundle, state.cond)) : "");
  }
  function drill(bundle, state) {
    var trail = [], key = state.unit;
    while (key) { trail.unshift(key); var u = unitOf(bundle, state.view, key); key = u ? u.parent : null; }
    var first = bundle.shard ? outLink(bundle.shard.index_url, "Fleet index") + "<span class=\"sep\">›</span>" : "";
    var out = "<h2>Drill-down</h2><nav class=\"crumbs\">" + first + trail.map(function (k) {
      return "<button class=\"link\" data-unit=\"" + esc(k) + "\">" + esc(k) + "</button>";
    }).join("<span class=\"sep\">›</span>") + crumbTail(bundle, state) + "</nav>";
    out += elsewhere(bundle, state);
    var kids = children(bundle, state.view, state.unit);
    if (kids.length) {
      out += "<p>Units below:</p><ul>" + kids.map(function (u) {
        return "<li><button class=\"link\" data-unit=\"" + esc(u.key) + "\">" + esc(u.key) + "</button> "
          + "<span class=\"muted\">" + esc(u.kind + ", " + repos(u.repos)) + "</span></li>";
      }).join("") + "</ul>";
    }
    var mine = members(bundle, state.view, state.unit, true);
    if (mine.length) {
      out += "<div class=\"grid\"><table><thead><tr><th class=\"repo\">Repository</th>" + bundle.rows.map(function (r) {
        return "<th>" + esc(r.title) + "</th>";
      }).join("") + "</tr></thead><tbody>" + mine.map(function (r) {
        return "<tr><th class=\"repo\"><button class=\"link\" data-repo=\"" + esc(r.key) + "\">" + esc(r.key)
          + "</button></th>" + r.cells.map(function (c) {
            return "<td class=\"" + cellClass(bundle, c) + "\" title=\"" + esc(cellTitle(bundle, r, c)) + "\">"
              + (c.status === "level" ? esc(c.level + "/" + bundle.rows[c.row].top_level) : "not measured") + "</td>";
          }).join("") + "</tr>";
      }).join("") + "</tbody></table></div>";
    }
    var picked = bundle.repos.filter(function (r) { return r.key === state.repo; })[0];
    if (!picked) { return out; }
    out += repoDetail(bundle, picked);
    if (state.tag) { out += tagDetail(bundle, picked, state.tag); }
    return out + (state.tag && state.cond ? condDetail(bundle, picked, state.cond) : "");
  }
  function pt(cx, cy, r, i, n) {
    var a = -Math.PI / 2 + 2 * Math.PI * i / n;
    return [(cx + r * Math.cos(a)).toFixed(1), (cy + r * Math.sin(a)).toFixed(1)];
  }
  function share(p) { return p && p.measured ? p.met / p.measured : null; }
  // Above this many spokes a full title no longer fits beside its spoke (18 overlap in 12 adjacent
  // pairs), so each spoke is labelled by its number, its title in the spoke's <title> and the table.
  var RADAR_TITLED_SPOKES = 8;
  function indexed(n) { return n > RADAR_TITLED_SPOKES; }
  function wrap(text, width) {
    // Words packed into lines of at most `width` characters (a longer word keeps its own line).
    var lines = [], cur = "";
    String(text).split(" ").forEach(function (w) {
      if (cur && (cur + " " + w).length > width) { lines.push(cur); cur = w; } else { cur = cur ? cur + " " + w : w; }
    });
    return cur ? lines.concat([cur]) : lines;
  }
  function label(x, y, anchor, up, lines, gap) {
    // A spoke's label: one <tspan> per line, stacked away from the chart's centre.
    var first = up ? -(lines.length - 1) * 11 : 0;
    return "<text x=\"" + x + "\" y=\"" + y + "\" text-anchor=\"" + anchor + "\"" + (gap ? " class=\"gap\"" : "") + ">"
      + lines.map(function (l, i) {
        return "<tspan x=\"" + x + "\" dy=\"" + (i ? 11 : first) + "\">" + esc(l) + "</tspan>";
      }).join("") + "</text>";
  }
  function radarSvg(bundle, u) {
    // One unit's own chart, never overlaid with another's: a spoke per practice in bundle.radar.axes,
    // its point at met/measured; a spoke with nothing measured has no point and breaks the outline.
    // 100 units beside the outer ring hold a label wrapped at 16 characters, about 6 units each at 10px.
    var axes = bundle.radar.axes, n = axes.length, c = 200, R = 80, by = {};
    (u.practice || []).forEach(function (p) { by[p.row] = p; });
    var out = "<svg class=\"radar\" viewBox=\"0 0 400 300\" role=\"img\" aria-label=\""
      + esc(u.key + ": practices met of measured") + "\" data-unit=\"" + esc(u.key) + "\">";
    [25, 50, 75, 100].forEach(function (q) {
      out += "<circle class=\"ring\" cx=\"" + c + "\" cy=\"150\" r=\"" + (R * q / 100) + "\"><title>" + q + "%</title></circle>";
    });
    var pts = axes.map(function (row, i) {
      var p = by[row], end = pt(c, 150, R, i, n), lab = pt(c, 150, R + 12, i, n), f = share(p);
      var anchor = Math.abs(Number(lab[0]) - c) < 1 ? "middle" : Number(lab[0]) > c ? "start" : "end";
      var title = bundle.rows[row].title, num = indexed(n);
      var lines = num ? [String(i + 1)] : wrap(title, 16).concat(f === null ? ["(not measured)"] : []);
      out += "<line class=\"spoke" + (f === null ? " gap" : "") + "\" x1=\"" + c + "\" y1=\"150\" x2=\"" + end[0]
        + "\" y2=\"" + end[1] + "\">" + (num ? "<title>" + esc((i + 1) + ". " + title + (f === null ? " (not measured)" : ""))
          + "</title>" : "") + "</line>" + label(lab[0], Number(lab[1]) + 3, anchor, Number(lab[1]) < 150, lines, f === null);
      return f === null ? null : {xy: pt(c, 150, R * f, i, n), p: p, row: row};
    });
    var runs = [], cur = [], start = pts.indexOf(null);
    if (start < 0) {
      out += "<polygon class=\"outline\" points=\"" + pts.map(function (q) { return q.xy.join(","); }).join(" ") + "\"></polygon>";
    } else {
      for (var k = 1; k <= n; k += 1) {
        var q = pts[(start + k) % n];
        if (q) { cur.push(q); } else { runs.push(cur); cur = []; }
      }
      runs.forEach(function (r) {
        if (r.length > 1) {
          out += "<polyline class=\"outline\" points=\"" + r.map(function (q) { return q.xy.join(","); }).join(" ") + "\"></polyline>";
        }
      });
    }
    pts.forEach(function (q) {
      if (!q) { return; }
      out += "<circle class=\"point\" cx=\"" + q.xy[0] + "\" cy=\"" + q.xy[1] + "\" r=\"3.5\"><title>"
        + esc(u.key + ", " + bundle.rows[q.row].title + ": " + q.p.met + "/" + q.p.measured
          + " measured repositories at the top level") + "</title></circle>";
    });
    return out + "</svg>";
  }
  function shape(bundle, state) {
    if (!bundle.radar) { return ""; }
    var mine = subtree(bundle, state.view, state.unit).map(function (k) { return unitOf(bundle, state.view, k); }).sort(byKey);
    var axes = bundle.radar.axes;
    var out = "<h2>Practice shape</h2><p class=\"muted\">One chart for each unit, by name. A spoke is a practice "
      + "measured in at least " + esc(bundle.radar.min_share) + "% of the fleet's repositories; its point is the unit's "
      + "repositories at the top level out of those measured, with rings at 25, 50, 75 and 100%. A practice with "
      + "nothing measured in the unit breaks the outline and has no point, never 0."
      + (indexed(axes.length) ? " Each spoke is labelled by its number in the table below; hovering it names the practice." : "")
      + "</p>";
    if (!axes.length) {
      return out + "<p>No practice is measured in enough of the fleet's repositories to draw.</p>";
    }
    out += "<div class=\"radars\">" + mine.map(function (u) {
      return "<figure><figcaption><strong>" + esc(u.key) + "</strong> <span class=\"muted\">" + esc(u.kind) + "</span>"
        + "</figcaption>" + radarSvg(bundle, u) + "</figure>";
    }).join("") + "</div>";
    return out + "<div class=\"grid\"><table class=\"radar-table\"><caption>The same counts as a table: met/measured"
      + "</caption><thead><tr><th class=\"repo\">Practice</th>" + mine.map(function (u) {
        return "<th>" + esc(u.key) + "</th>";
      }).join("") + "</tr></thead><tbody>" + axes.map(function (row, i) {
        return "<tr><th class=\"repo\">" + esc((indexed(axes.length) ? (i + 1) + ". " : "") + bundle.rows[row].title) + "</th>" + mine.map(function (u) {
          var p = (u.practice || []).filter(function (x) { return x.row === row; })[0];
          return share(p) === null ? "<td class=\"unknown\">not measured</td>" : "<td>" + esc(p.met + "/" + p.measured) + "</td>";
        }).join("") + "</tr>";
      }).join("") + "</tbody></table></div>";
  }
  function pictures(bundle) {
    if (!bundle.pictures.length) { return ""; }
    return "<h2>Fleet pictures</h2><div class=\"pictures\">" + bundle.pictures.map(function (p, i) {
      // an <img> in the viewer would lose the hover details, so only an inlined picture offers it
      var view = p.svg ? "<button type=\"button\" class=\"link\" data-act=\"view\" data-pic=\"" + i
        + "\" aria-haspopup=\"dialog\">View full size</button>" : "";
      return "<figure><figcaption><strong>" + esc(p.title) + "</strong>: " + esc(p.question) + "</figcaption>"
        + (p.svg ? "<div class=\"diagram\">" + p.svg + "</div>" : "<img alt=\"" + esc(p.title) + "\" src=\"" + p.src + "\">")
        + "<div class=\"actions\">" + view + "<a class=\"full\" href=\"" + p.src + "\" download=\"" + esc(p.file)
        + "\">Save full size</a></div></figure>";
    }).join("") + "</div>";
  }
  function openViewer(app, button) {
    // The inlined diagram, cloned at its drawn size into a dialog over the page. The tooltip
    // helper listens on the document, so the clone's parts show their details on hover and tap.
    var doc = window.document, fig = button.closest("figure"), svg = fig && fig.querySelector(".diagram svg");
    if (!svg) { return; }
    if (window.DiagramTooltip) { window.DiagramTooltip.hide(); } // never clone a pinned part's muted title
    var copy = svg.cloneNode(true);
    // the clone's url(#...) references reach the original's definitions, so the page keeps one of each id
    Array.prototype.forEach.call(copy.querySelectorAll("[id]"), function (el) { el.removeAttribute("id"); });
    var vb = (copy.getAttribute("viewBox") || "").trim().split(/[\s,]+/);
    if (!copy.getAttribute("width") && vb.length === 4) {
      // a root with only a viewBox would shrink to fit: draw it at the viewBox size instead
      copy.setAttribute("width", vb[2]);
      copy.setAttribute("height", vb[3]);
    }
    var shade = doc.createElement("div"), box = doc.createElement("div"), head = doc.createElement("div");
    var name = doc.createElement("strong"), close = doc.createElement("button"), body = doc.createElement("div");
    shade.className = "viewer";
    box.className = "box";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-modal", "true");
    box.setAttribute("aria-label", fig.querySelector("figcaption strong").textContent + ", full size");
    head.className = "head";
    name.textContent = fig.querySelector("figcaption strong").textContent;
    close.type = "button";
    close.textContent = "Close";
    body.className = "diagram";
    body.tabIndex = 0; // arrow keys scroll a diagram larger than the screen
    body.appendChild(copy);
    head.appendChild(name);
    head.appendChild(close);
    box.appendChild(head);
    box.appendChild(body);
    shade.appendChild(box);
    var overflow = doc.body.style.overflow, pic = button.dataset.pic;
    function shut() {
      if (window.DiagramTooltip) { window.DiagramTooltip.hide(); }
      doc.removeEventListener("keydown", key, true);
      shade.remove();
      doc.body.style.overflow = overflow;
      var back = app.querySelector("button[data-act=\"view\"][data-pic=\"" + pic + "\"]");
      if (back) { back.focus(); }
    }
    function key(ev) {
      if (ev.key === "Escape") { ev.preventDefault(); shut(); }
      else if (ev.key === "Tab") {
        // keep focus inside the dialog: Close, the diagram box and any link in the diagram, wrapping
        var stops = Array.prototype.slice.call(box.querySelectorAll("button, [tabindex], a[href]"));
        var at = stops.indexOf(doc.activeElement), first = stops[0], last = stops[stops.length - 1];
        if (at < 0 || (ev.shiftKey && at === 0) || (!ev.shiftKey && at === stops.length - 1)) {
          ev.preventDefault();
          (ev.shiftKey ? last : first).focus();
        }
      }
    }
    close.addEventListener("click", shut);
    shade.addEventListener("click", function (ev) { if (ev.target === shade) { shut(); } });
    doc.addEventListener("keydown", key, true);
    doc.body.style.overflow = "hidden";
    doc.body.appendChild(shade);
    close.focus();
  }
  function movedLine(m) {
    if (!m) { return "This run is the baseline: no earlier run was compared, so no Step moves are counted yet."; }
    if (!m.comparable) { return "Not compared with the earlier run: " + m.reasons.join("; ") + "."; }
    var line = repos(m.up) + " moved up a Step and " + repos(m.down) + " moved down; " + m.same
      + " stayed at the same Step.";
    if (m.rule_only) { line += " " + plural(m.rule_only, "move", "moves") + " came from rule changes alone."; }
    if (m.not_comparable) { line += " " + repos(m.not_comparable) + " not comparable: an older scan."; }
    return line;
  }
  function glance(bundle) {
    var f = bundle.front;
    if (!f) { return ""; }
    var out = "<h2>Fleet at a glance</h2>";
    if (f.skipped) {
      out += "<p>Not drawn: skipped: " + esc(f.skipped) + "</p>";
    } else {
      out += "<ul>" + f.steps.map(function (s) {
        var unread = s.next_not_measured ? " (" + s.next_not_measured + " with Step " + (s.step + 1) + " not measured)" : "";
        return "<li>" + esc(stepName(bundle, s.step)) + ": " + esc(repos(s.count) + unread) + "</li>";
      }).join("") + "</ul>";
      if (f.not_measured) { out += "<p class=\"muted\">" + esc(repos(f.not_measured)) + " with no measured Step.</p>"; }
    }
    if (!f.skipped) {
      out += "<p><strong>Since the last run.</strong> " + esc(movedLine(f.moved)) + "</p>";
      out += "<p><strong>One change away.</strong> " + esc(repos(f.one_change) + (f.one_change === 1 ? " is" : " are"))
        + " one change from the next Step.</p>";
      out += f.gates.length ? "<p>The gates that would move the most repositories, most first:</p><ol>"
        + f.gates.map(function (g) {
          return "<li><code>" + esc(g.gate) + "</code>: " + esc(g.task + ". Moves " + repos(g.repos) + " to the next Step.")
            + "</li>";
        }).join("") + "</ol>" : "<p>No single gate takes a repository to its next Step in this run.</p>";
    }
    if (f.teams.length) {
      out += "<p>Team pages, by name:</p><ul class=\"teams\">" + f.teams.map(function (t) {
        return "<li><button class=\"link\" data-view=\"ownership\" data-unit=\"" + esc(t.label) + "\">"
          + esc(t.label) + "</button></li>";
      }).join("") + "</ul>";
    }
    return out;
  }
  function packs(bundle) {
    if (!bundle.packs || !bundle.packs.length) { return ""; }
    return "<h2>Practice packs</h2><p class=\"muted\">Each pack applied to every repository. A repository where a "
      + "pack check could not be read is left out of the measured count, never counted as not met.</p>" + bundle.packs.map(function (p) {
        var head = "<h3>Pack " + esc(p.name) + " (version " + esc(p.version) + ")</h3>";
        if (!p.practices.length) { return head + "<p>This pack adds checks only, no practice to score.</p>"; }
        return head + "<ul>" + p.practices.map(function (q) {
          var title = (q.polarity === "hazard" ? "Hazard: " : "") + (q.level === 1 ? q.title : q.title + ", level " + q.level);
          return "<li>" + esc(title) + ": " + esc(q.met + " of " + q.measured + " measured "
            + (q.measured === 1 ? "repository" : "repositories") + (q.polarity === "hazard" ? " free of it" : " meet it")) + (q.not_measured
            ? " <span class=\"muted\">(" + esc(repos(q.not_measured)) + " not measured)</span>" : "") + "</li>";
        }).join("") + "</ul>";
      }).join("");
  }
  var SECTIONS = [
    function (b) { return glance(b); },
    function (b) { return packs(b); },
    function (b, s) { return since(b, s); },
    function (b, s, t, c, x) { return stands(b, s, x); },
    function (b, s) { return capability(b, s); },
    function (b, s, t, c) { return target(b, s, t, c); },
    function (b, s) { return drill(b, s); },
    function (b, s) { return shape(b, s); },
    function (b) { return pictures(b); }
  ];
  function renderPage(bundle, state, targets, canSet, extra) {
    var u = unitOf(bundle, state.view, state.unit);
    var head = "<h1>Fleet view</h1><p class=\"muted\">Run of " + esc(bundle.scan_date) + ". Every number here comes "
      + "from the run's own files; nothing is worked out in the page.</p><p>Showing <strong>" + esc(u.key)
      + "</strong> (" + esc(u.kind) + ") <button class=\"pin\" data-act=\"pin\">Open on this unit next time</button></p>"
      + (bundle.shard ? "<p class=\"muted\">One page of a sharded fleet: " + esc(bundle.shard.label) + ". "
        + outLink(bundle.shard.index_url, "Fleet index") + " lists every page.</p>" : "");
    return head + SECTIONS.map(function (f) { return measuredNote(f(bundle, state, targets, canSet, extra)); }).join("");
  }
  function readPin(bundle) {
    try {
      var raw = window.localStorage.getItem(PIN_KEY);
      if (raw) {
        var parts = raw.split("\n");
        if (unitOf(bundle, parts[0], parts[1])) { return {view: parts[0], unit: parts[1], repo: null}; }
      }
    } catch (e) { /* storage blocked: open on the root */ }
    return null;
  }
  function writePin(state) {
    try { window.localStorage.setItem(PIN_KEY, state.view + "\n" + state.unit); } catch (e) { /* not kept */ }
  }
  function start(app, source) {
    source.load().then(function (bundle) {
      var top = bundle.shard && bundle.shard.unit ? unitOf(bundle, "ownership", bundle.shard.unit) : null;
      var r = top || root(bundle, "ownership") || bundle.views[0].units[0];
      var state = readPin(bundle) || {view: "ownership", unit: r.key, repo: null};
      var targets = bundle.targets;
      var canSet = false, extra = {history: {}};
      function draw() {
        app.innerHTML = renderPage(bundle, state, targets, canSet, extra);
        var u = unitOf(bundle, state.view, state.unit);
        if (source.history && u && u.doc_id && !(u.doc_id in extra.history)) {
          extra.history[u.doc_id] = null;
          source.history(u.doc_id).then(function (h) { extra.history[u.doc_id] = h; draw(); });
        }
      }
      source.subscribeTargets(function (t) { targets = t; draw(); });
      if (typeof source.setTarget === "function") {
        Promise.resolve(source.canSetTarget ? source.canSetTarget() : true).then(function (ok) {
          canSet = ok === true; draw();
        });
      }
      app.addEventListener("click", function (ev) {
        var el = ev.target.closest("button");
        if (!el) { return; }
        if (el.dataset.unit) { state = {view: el.dataset.view || state.view, unit: el.dataset.unit, repo: null}; }
        else if (el.dataset.repo) { state = {view: state.view, unit: state.unit, repo: el.dataset.repo}; }
        else if (el.dataset.tag) { state = {view: state.view, unit: state.unit, repo: state.repo, tag: el.dataset.tag}; }
        else if (el.dataset.row) {
          state = {view: state.view, unit: state.unit, repo: state.repo, tag: state.tag,
            cond: {row: Number(el.dataset.row), level: Number(el.dataset.level)}};
        }
        else if (el.dataset.act === "view") { openViewer(app, el); return; }
        else if (el.dataset.act === "pin") { writePin(state); return; }
        else if (el.dataset.act === "set-target" && canSet) {
          source.setTarget(state.view, state.unit, Number(app.querySelector("#target-step").value)); return;
        } else if (el.dataset.act === "clear-target" && canSet) { source.setTarget(state.view, state.unit, null); return; }
        draw();
      });
      draw();
    });
  }
  var api = {staticSource: staticSource, renderPage: renderPage, cellTitle: cellTitle, SECTIONS: SECTIONS,
    openViewer: openViewer};
  if (typeof window !== "undefined" && window.document) {
    var bundle = JSON.parse(window.document.getElementById("fleet-bundle").textContent);
    start(window.document.getElementById("app"), window.FleetViewSource || staticSource(bundle));
  }
  globalThis.FleetView = api;
})();
"""
