# `lib/docs/doc_graph.py`

The full reference for `skills/assess/scripts/lib/docs/doc_graph.py`, whose module docstring holds the summary.

(co-change hotspot)
Doc link-graph for Layer 0 navigability. Parses `[[wikilinks]]` and
`[text](relative/path)` links, resolves them to real files, and builds a directed
graph. Derives PageRank centrality, orphan rate, connectivity, MOC validation, and
doc->code association edges. The doc->code edges are reused by `doc_staleness.py` and
`understanding_analysis.py`, making this module a shared dependency for the document
analysis layer. Folds in vault-native navigation edges from `vault_queries.py` (`.base`
hubs become entry nodes; `dataview` query blocks emit edges from their declaring note),
so a vault navigated by dynamic queries doesn't score as orphaned. `doc-graph-svg.py`
renders this exact graph, so the two artifacts always agree. Obsidian-vault detection
(`_vault_detected`) walks the repo subtree, pruning `EXCLUDE_DIRS`, to find a `.obsidian/`
directory anywhere under `repo_root`, not just at the root - a vault kept as a subdirectory
(`repo/notes/.obsidian/`) sits below the `git rev-parse --show-toplevel` scan target and was
previously reported as no vault, silently disabling downstream vault accommodations (#179).
Pruning `EXCLUDE_DIRS` keeps a vendored or build-artifact `.obsidian/` from tripping a false
positive. Every doc-to-doc edge carries a `kind`: `link` for markdown links, wikilinks and
vault query edges, `reference` for a backticked token outside a fence that resolves to an
existing doc (path tokens via `ownership_parser._extract_path_refs`; exact paths before
guesses: doc-relative, then a path via `ownership_parser._resolve_ref` or a bare basename
that names exactly one walked doc; a resolved path is keyed as POSIX on every platform, so
a Windows run resolves `docs/sub/README.md` instead of raising on `docs\sub\README.md`,
#1286). Fences are recognised behind blockquote and list-item
markers too. References settle in a first pass, before the link
pass: a `.claude/` doc a reference names joins the graph and is read in turn, so links
reach it from any doc; an uncited one stays excluded. The headline `orphan_rate` and
`reachability_pct` count both kinds; `link_only_orphan_rate` / `link_only_reachability_pct`
report links alone over the same node set, so a doc only a reference brought in counts as
an orphan there. A reference edge also clears the pair from `missing_xrefs` (#353).
`directory_breakdown` lists `{path, doc_count, unreachable_count, broken_link_count}`
per top-level directory (`path` is the first segment; root-level docs key as `.`), over
the same curated layer as the headline: raw-source and working-notes trees are left out.
A broken link counts toward the directory of the doc it is written in. Rows are ordered by
unreachable count, then broken links, then doc count, and capped at
`MAX_DIRECTORY_BREAKDOWN`; `directory_count` carries the uncapped total. Only an uncut
list (`len(directory_breakdown) == directory_count`) sums to `doc_count`,
`len(unreachable)` and `dangling_links`; a cut one sums to less (#365).
`link_parents` carries one `{path, link_parent, link_entry}` record per node,
sorted by path, over link edges alone - the same edge set as
`link_only_reachability_pct`, so a doc only a reference edge brought in has no
link path. An entry document carries a null `link_parent` and its own path as
`link_entry`; a doc the walk reached carries the doc that first reached it and
the entry that walk started from; a doc with no link path carries null for both,
which is why `link_entry` is on the record at all. `link_parent` is the next hop
toward an entry, not "who links to me": a doc linked only from an unreachable doc
has an in-edge but no link path, so it records null for both. Walking
`link_parent` up from a doc reconstructs the whole strip back to its entry. The
walk seeds from `entry_points` in their exported byte order, runs each seed to
exhaustion before the next, takes the frontier and each node's successors in
byte order, writes once and never re-expands a recorded doc - so a rebuild is
byte-identical and the earlier entry claims a doc a later one reaches in fewer
hops. There is no cap and no total: `len(link_parents) == doc_count` is the
bound, and capping would drop exactly the doc a doc-heavy run flags. That makes
it the one per-document list on the block, unlike `pagerank`, which is kept off
`as_dict()` to keep `run-context.json` lean: a record is three paths, about 140
bytes as written (137 per record over this repository's 113 docs), so a
5,000-doc vault adds roughly 700 KB. The trade was made because a path strip
needs the exact doc a run flags, and a rounded float can be dropped where a path
cannot. The cost lands on readers, not the file: the layer scorer and the report
writer read `.doc_graph` into model context, so both drop the key with
`del(.link_parents)`. A new LLM reader of the block does the same;
`tests/test_plugin_contract.py` fails a shipped single-line `jq` read of the whole
block that does not. One reader sits outside that guard: `skills/assess/SKILL.md`
tells the orchestrator to read `run-context.json` before writing the report,
which takes the whole file, `link_parents` included. Link syntax and the link pass
live in `doc_links.py`, with the `missing_xrefs` scan: a filename several docs share
(`SKILL.md`) names only the doc of that name in the naming doc's own directory (#1229).
A release-note fragment directory (`<issue>.<kind>.md` files beside a `README.md`) is a
working-notes tree of its unlinked fragments (#1227). The SVG's render-side helpers live in `doc_graph_layout.py`.
`link_parents` and `directory_breakdown` are built in `doc_graph_rows.py` (#840).

## reStructuredText and Sphinx (#840)

Discovery adds `.rst` files everywhere and `.txt` files under a Sphinx root that uses
`.txt` sources: a directory with `conf.py` beside `index.txt`, or beside `index.rst` when
`conf.py` names `.txt` in `source_suffix`. `requirements*.txt`, `constraints*.txt` and
any reST or `.txt` file under `_build/` are never docs. `doc_staleness` takes the same doc set, so doc
freshness measures these docs. `doc_rst.py` adds a `link` edge for each `:doc:` (relative
to the citing doc, or to the Sphinx root when it starts with `/`), each `:ref:` whose label
(`.. _label:`) some doc defines, each `.. include::` of a doc, and each `.. toctree::`
entry (`:glob:` patterns match the root's docnames as Sphinx matches them: `*` stays
within a directory, `**` crosses directories). An unresolved `:doc:`, include or
toctree entry is a broken link of kind `rst`; an unknown `:ref:` label is not, because it
may come from intersphinx or `autosectionlabel`. A Sphinx root's `index.rst` /
`index.txt` is an entry point (the toctree root), as is a root-level `README.rst`. Literal
blocks and code directives are blanked before parsing, so a sample `:doc:` is not an edge.
`unparsed_doc_formats` lists the format tokens of doc files present but not read for
links; with no parsed doc at all, `reason` names them instead of `no markdown docs found`,
so a zero reachability is not read as the whole story. No format is unparsed since #841,
so the list is empty; the field stays for the next format found.

## AsciiDoc and Antora (#841)

Discovery adds `.adoc` and `.asciidoc` files, and `doc_staleness` takes the same doc set,
so doc freshness measures them. A `README.adoc` ranks after `README.md` and `SKILL.md`
as a directory's base doc, and `CONTRIBUTING.adoc` is boilerplate, as its Markdown twin
is. `doc_adoc.py` adds a `link` edge for each `xref:` and `<<target.adoc#,...>>` that names
a `.adoc` page, each `include::` of a doc, and each `link:` to a doc. Outside an Antora
component a target is relative to the citing doc. Inside one (a directory holding
`antora.yml`) an `xref` is an Antora page ID, `[version@][component:][module:]path`,
relative to the module's `pages/` directory (or to the citing page's directory after
`./`), and an include may name a family (`partial$`, `example$`). A component the
repository does not declare belongs to another project and is skipped; so is a target
holding an attribute reference (`{snippets}`). An unresolved `xref` or `include` is a
broken link of kind `asciidoc`, except in a component whose `antora.yml` has a
`collector:` key (an Antora collector), because its build writes pages a checkout lacks. A `link:` is never broken: it
may point at the published site. The nav files an `antora.yml` lists, and any
`modules/<module>/nav.adoc` beside it, are entry points, as is a root `README.adoc`.
Listing, literal, passthrough and comment blocks and `//` lines are blanked before the
`xref` parse and before the missing-xref pass, so a doc name in a sample is not a missing
cross-reference; an `include::` is a preprocessor line, so only comments hide it. AsciiDoc
docs skip the Markdown link pass, because `[[id]]` is an anchor there, not a wikilink.
Only files under a component's `modules/<module>/` are read as Antora files; a
`README.adoc` beside `antora.yml` resolves its links as plain AsciiDoc.

Known limit: an AsciiDoc `include::` or `link:` of a code file adds no doc-to-code edge,
so it gives the doc no `explicit-links` ownership in doc freshness.

## Mintlify (#1744)

`doc_mintlify.py` reads a site's navigation file (`mint.json`, or a `docs.json` with
Mintlify's `$schema`, or `theme` with `navigation`) from any folder above a doc. The file
joins the graph as a hub node and entry point, counted in `doc_count` as a `.base` view
is, with a `link` edge to each listed page. A scoped run that leaves the file out adds no
node and takes the listed pages in scope as entry points. A listed page that does not exist is a broken
link of kind `mintlify`. In a doc under the site folder a `/route` link resolves against
that folder (exact file, `route.mdx`, `route.md`, `route/index.mdx`), and one that matches
nothing is broken. The full rules and what is not read are in the module docstring.

## Convention-loaded docs (#1745)

`doc_conventions.py` holds one list of paths a tool loads by convention, with no link to
them: `.agents/skills/*/SKILL.md` and `.github/skills/*/SKILL.md`, a
`pull_request_template.md` at the root, in `.github/` or in `docs/`, the
`PULL_REQUEST_TEMPLATE/*.md` folder in the same three places, `.github/ISSUE_TEMPLATE/*.md`
and `.github/copilot-instructions.md`. Each is an entry point, so it is never an orphan or
unreachable, the docs it links count as reachable, and the link-or-delete action never
names it. They join after the other entries, so they never displace the top-PageRank doc that
stands in when a repo has no root entry. A `*` matches one path segment; the match ignores
case. Other files under `.agents/` and `.github/` are ordinary docs.
