"""Link syntax and link resolution for the doc graph.

The link half of ``lib.docs.doc_graph``: parse both link forms an LLM wiki uses --
``[[wikilinks]]`` (Obsidian / Karpathy-pattern) and ``[text](relative/path)``
(CommonMark) -- strip the code spans and fenced blocks that only *show* link
syntax, resolve each target to a real file, and harvest the results into graph
edges, broken links ("ghosts"), doc->code links, wikilink ambiguity, and the
per-doc machine-link fingerprint the raw-source detector reads.

``lib.docs.doc_graph`` owns discovery, the reference-edge pass, and the signals; it
calls :func:`harvest_links` and :func:`missing_xrefs` once per build and reuses
:func:`strip_fenced_lines` and :data:`INLINE_CODE_RE` for its backticked-reference scan.
Inward-only and leaf-level: stdlib only, no runtime ``lib`` import, so the doc
and code extension sets are passed in rather than imported from
``lib.docs.doc_graph``. The row shapes come from ``lib.run_context_types`` under
``TYPE_CHECKING`` only.

The link half of `doc_graph.py`, split out to stop that file's growth. Parses
`[[wikilinks]]` and `[text](relative/path)` links, strips the code spans and fenced
blocks (backtick or tilde, behind blockquote and list-item markers) that only show link
syntax, and resolves each target: a wikilink by note name across the vault (a name shared
by two notes prefers the source's directory and counts as ambiguous), a CommonMark link
relative to the doc or from the repo root, unless the caller's `routes` claims it (a
Mintlify site route, `doc_mintlify.py`). `harvest_links` adds the `link` edges to the
graph and returns a `LinkHarvest` of broken links ("ghosts"; a link to an existing
directory is not one), doc->code links, the ambiguous-wikilink count, and the per-doc
count of URI-scheme links (`mailto:`, `tel:`, `http:`) that `raw_source.py` reads as the
machine-extraction fingerprint. An unresolved `[[key]]` on a line that names a `.toml` file
is a TOML array-of-tables header in prose (`the [[units]] of .assess/config.toml`), not a
broken wikilink (#1228). `missing_xrefs` finds docs that name another doc's filename
without linking it; a filename several docs share (`SKILL.md`) counts only when one of
them sits in the naming doc's own directory (#1229). Stdlib only and imports no `lib` module, so
`doc_graph.py` passes its doc and code extension sets in. `doc_graph.py` also reuses
`strip_fenced_lines` and `INLINE_CODE_RE` for its reference-edge scan.
Co-changes with `doc_graph.py` (its only caller) and its tests `tests/test_doc_links.py`
and `tests/test_doc_graph_false_positives.py` (the TOML-header and shared-filename rules);
`skills/assess/tests/test_doc_graph.py` covers the same rules end to end.
"""
from __future__ import annotations

import re
from collections.abc import Callable, Set as AbstractSet
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # annotation only; the caller owns the networkx import
    import networkx as nx

    from lib.run_context_types import BrokenLink, DocToCodeEdge, MissingXref

# by-relpath, by-basename and by-stem indexes from ``_build_name_index``.
NameIndex = tuple[dict[str, Path], dict[str, list[Path]], dict[str, list[Path]]]
# ``(source, target) -> (claimed, file)``: a claimed target with no file is broken
# (``lib.docs.doc_mintlify``'s site routes).
Routes = Callable[[Path, str], tuple[bool, Path | None]]


# Link parsers. Wikilinks: [[target]], [[target|alias]], [[target#anchor]].
_WIKILINK_RE = re.compile(r"\[\[([^\[\]]+?)\]\]")
# Markdown inline links: [text](target). Excludes images handled below.
_MDLINK_RE = re.compile(r"(?<!\!)\[(?:[^\]]*)\]\(([^)]+)\)")
# Schemes / forms that are not intra-repo file links.  Any token matching
# the RFC 3986 URI-scheme pattern (`[a-z][a-z0-9+.-]*:`) is non-navigational:
# `http://`, `https://`, `ftp://` (the scheme-plus-`://` form), but also bare
# schemes such as `tel:`, `mailto:`, `sms:`, `callto:`, `javascript:`, etc.
# Using the generic scheme pattern rather than an allowlist keeps the regex
# stable as new schemes appear and avoids the specific-scheme gap that caused
# `sms:` and `skype:` to be misclassified as broken file references (issue #227).
_EXTERNAL_RE = re.compile(r"^[a-z][a-z0-9+.-]*:", re.IGNORECASE)
# Inline-code spans: backtick-delimited segments on a single logical line. A
# link target inside `[[foo]]` or `[text](./foo.md)` is documentation syntax
# (an Obsidian skill teaching wikilinks, a FORMAT-spec showing a sample), not
# a real navigation edge - the writer formatted it as code on purpose. Caps
# match-length to avoid spanning paragraphs when stray backticks appear.
INLINE_CODE_RE = re.compile(r"`[^`\n]{1,200}`")
# A TOML array-of-tables header in prose (`the [[units]] of .assess/config.toml`)
# shares the wikilink syntax (#1228). A bare or dotted TOML key ...
_TOML_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*$")
# ... on a line that names a `.toml` file.
_TOML_FILE_RE = re.compile(r"[\w-]\.toml\b", re.IGNORECASE)


def is_toml_table_header(target: str, line: str) -> bool:
    """True when an unresolved ``[[target]]`` reads as a TOML table header: the
    target is a TOML key and its line names a ``.toml`` file. Called only for a
    target that resolves to no doc, so a real ``[[note]]`` on such a line still
    links."""
    return bool(_TOML_KEY_RE.match(target)) and bool(_TOML_FILE_RE.search(line))


def _strip_anchor_and_alias(target: str) -> str:
    """Drop a `|alias` (wikilink) and `#anchor` / `?query` from a link target."""
    target = target.split("|", 1)[0]
    target = target.split("#", 1)[0]
    target = target.split("?", 1)[0]
    return target.strip()


def _build_name_index(
    docs: list[Path], repo_root: Path,
) -> NameIndex:
    """Indexes for resolving wikilinks: by relative-path, by basename, by stem.

    Name collisions (two `setup.md` files) are why `Path(link).stem` alone is
    too naive -- by_stem maps a stem to *every* candidate so the resolver can
    disambiguate (prefer same-directory) instead of silently picking one.
    """
    by_relpath: dict[str, Path] = {}
    by_name: dict[str, list[Path]] = {}
    by_stem: dict[str, list[Path]] = {}
    for d in docs:
        rel = d.relative_to(repo_root)
        by_relpath[rel.as_posix().lower()] = d
        by_relpath[rel.with_suffix("").as_posix().lower()] = d
        by_name.setdefault(d.name.lower(), []).append(d)
        by_stem.setdefault(d.stem.lower(), []).append(d)
    return by_relpath, by_name, by_stem


def _resolve_wikilink(
    raw: str,
    source: Path,
    repo_root: Path,
    by_relpath: dict[str, Path],
    by_name: dict[str, list[Path]],
    by_stem: dict[str, list[Path]],
) -> tuple[Path | None, bool]:
    """Resolve a wikilink target to a doc path. Returns (path, ambiguous)."""
    target = _strip_anchor_and_alias(raw)
    if not target:
        return None, False
    key = target.lower()
    # Path-qualified wikilink (`[[folder/note]]`): try the relative-path index,
    # which is keyed by both the suffixed and suffix-stripped relpath, so
    # `[[folder/note]]` and `[[folder/note.md]]` both resolve here.
    if "/" in target or "\\" in target:
        norm = key.replace("\\", "/")
        if norm in by_relpath:
            return by_relpath[norm], False
    # Bare note name: try basename (with and without .md), then stem.
    candidates: list[Path] = []
    if key in by_name:
        candidates = by_name[key]
    elif f"{key}.md" in by_name:
        candidates = by_name[f"{key}.md"]
    elif key in by_stem:
        candidates = by_stem[key]
    if not candidates:
        return None, False
    if len(candidates) == 1:
        return candidates[0], False
    # Collision: prefer a candidate in the same directory as the source.
    same_dir = [c for c in candidates if c.parent == source.parent]
    if len(same_dir) == 1:
        return same_dir[0], True
    return sorted(candidates)[0], True  # deterministic fallback


def _resolve_mdlink(
    raw: str, source: Path, repo_root: Path,
) -> Path | None:
    """Resolve a CommonMark relative link target to a real file path."""
    target = raw.strip()
    if not target or target.startswith("#"):
        return None
    if _EXTERNAL_RE.match(target):
        return None
    target = _strip_anchor_and_alias(target)
    if not target:
        return None
    # Absolute-from-repo-root ("/docs/x.md") vs relative-to-this-doc.
    if target.startswith("/"):
        candidate = (repo_root / target.lstrip("/"))
    else:
        candidate = (source.parent / target)
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError):
        return None
    if not resolved.is_file():
        return None
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError:
        return None
    return resolved


def _target_exists(raw: str, source: Path, repo_root: Path) -> bool:
    """True if a relative link resolves to an existing path (file OR directory)
    within the repo. Used so a link to a folder (`docs/guides/`) isn't mistaken
    for a broken link just because it isn't a file."""
    target = _strip_anchor_and_alias(raw)
    if not target or target.startswith("#") or _EXTERNAL_RE.match(target):
        return False
    candidate = (repo_root / target.lstrip("/")) if target.startswith("/") else (source.parent / target)
    try:
        resolved = candidate.resolve()
    except (OSError, RuntimeError):
        return False
    if not resolved.exists():
        return False
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError:
        return False
    return True


# Any indentation (a fence nested under a list item sits four or more spaces
# in), behind any CommonMark container prefix: blockquote `>` markers and a
# list-item marker (`- ~~~`, `1. ~~~`).
_FENCE_OPEN_RE = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:(?:[-*+]|\d+[.)])[ \t]+)?(`{3,}|~{3,})"
)


def strip_fenced_lines(text: str) -> str:
    """Drop CommonMark fenced blocks line by line: backtick or tilde fences,
    closed only by the same marker at least as long as the opener. An
    unclosed fence runs to the end of the document."""
    out: list[str] = []
    fence = ""
    for line in text.splitlines():
        m = _FENCE_OPEN_RE.match(line)
        if not fence:
            if m and not (m.group(1)[0] == "`" and "`" in line[m.end():]):
                fence = m.group(1)
            else:
                out.append(line)
        elif m and m.group(1)[0] == fence[0] and len(m.group(1)) >= len(fence) \
                and not line[m.end():].strip():
            fence = ""
    return "\n".join(out)


@dataclass
class LinkHarvest:
    """What the link pass collects besides graph edges, one per build."""

    rel: Callable[[Path], str]
    doc_to_code: list[DocToCodeEdge] = field(default_factory=list)
    ambiguous: int = 0
    broken: list[BrokenLink] = field(default_factory=list)
    broken_seen: set[tuple[str, str]] = field(default_factory=set)
    # Per-doc count of non-navigational URI-scheme links (mailto:/tel:/external
    # http) - the machine-extraction fingerprint a converted document carries.
    # Feeds raw-source-tree detection (issue #225).
    machine_links: dict[str, int] = field(default_factory=dict)

    def add_broken(self, src: Path, target: str, kind: str) -> None:
        key = (self.rel(src), target)
        if target and key not in self.broken_seen:
            self.broken_seen.add(key)
            self.broken.append({"from": self.rel(src), "target": target, "kind": kind})

    def count_machine_link(self, src: Path) -> None:
        self.machine_links[self.rel(src)] = self.machine_links.get(self.rel(src), 0) + 1


def _harvest_wikilinks(
    d: Path, link_text: str, lines: list[str], repo_root: Path, name_index: NameIndex,
    doc_set: set[Path], graph: nx.DiGraph, harvest: LinkHarvest,
) -> None:
    """Wikilinks resolve by note name across the vault. ``lines`` are the doc's
    lines with fences dropped but code spans kept, one per ``link_text`` line,
    so the TOML-header test still sees a backticked `config.toml`."""
    rel = harvest.rel
    for m in _WIKILINK_RE.finditer(link_text):
        # Strip alias/anchor first so the scheme check sees the bare target
        # (e.g. `tel:+1-555-1234` from `[[tel:+1-555-1234|Call us]]`).
        wikilink_target = _strip_anchor_and_alias(m.group(1))
        if _EXTERNAL_RE.match(wikilink_target):
            # Non-navigational URI (`tel:`, `mailto:`, etc.) -- not a note
            # reference; skip without counting as a broken link (issue #227).
            # Count it as a machine-extraction fingerprint (issue #225).
            harvest.count_machine_link(d)
            continue
        tgt, amb = _resolve_wikilink(m.group(1), d, repo_root, *name_index)
        if amb:
            harvest.ambiguous += 1
        if tgt is None:
            if not is_toml_table_header(  # raw contents: `[[a#b|c]]` is no TOML key
                m.group(1).strip(), lines[link_text.count("\n", 0, m.start())],
            ):
                harvest.add_broken(d, wikilink_target, "wikilink")
            continue
        if tgt in doc_set and tgt != d:
            graph.add_edge(rel(d), rel(tgt), kind="link")


def _harvest_mdlinks(
    d: Path, link_text: str, repo_root: Path, doc_set: set[Path],
    graph: nx.DiGraph, harvest: LinkHarvest, *, doc_exts: AbstractSet[str], code_exts: AbstractSet[str],
    routes: Routes | None,
) -> None:
    """CommonMark links resolve relative to the doc's directory. A target with
    a ``doc_exts`` suffix in ``doc_set`` is a graph edge; one with a
    ``code_exts`` suffix is a doc->code link."""
    rel = harvest.rel
    for m in _MDLINK_RE.finditer(link_text):
        raw = m.group(1)
        cleaned = _strip_anchor_and_alias(raw)
        claimed, tgt = routes(d, cleaned) if routes else (False, None)
        if not claimed:
            tgt = _resolve_mdlink(raw, d, repo_root)
        if tgt is None:
            if claimed:  # a site route naming no page
                harvest.add_broken(d, cleaned, "mdlink")
            else:
                _record_unresolved_mdlink(raw, d, repo_root, harvest)
            continue
        if tgt.suffix.lower() in doc_exts and tgt in doc_set:
            if tgt != d:
                graph.add_edge(rel(d), rel(tgt), kind="link")
        elif tgt.suffix.lower() in code_exts:
            harvest.doc_to_code.append({"doc": rel(d), "code": rel(tgt)})


def _record_unresolved_mdlink(
    raw: str, d: Path, repo_root: Path, harvest: LinkHarvest,
) -> None:
    """A relative-looking link that resolves to nothing is broken (a "ghost").
    External URLs, pure #anchors, and links to an existing directory are not."""
    cleaned = _strip_anchor_and_alias(raw)
    if cleaned and _EXTERNAL_RE.match(cleaned):
        # Non-navigational URI (mailto:/tel:/external http): the
        # machine-extraction fingerprint, not a broken link (#225).
        harvest.count_machine_link(d)
    elif (cleaned and not raw.strip().startswith("#")
            and not _target_exists(raw, d, repo_root)):
        harvest.add_broken(d, cleaned, "mdlink")


def harvest_links(
    docs: list[Path], texts: dict[Path, str], repo_root: Path, graph: nx.DiGraph,
    rel: Callable[[Path], str],
    *, doc_exts: AbstractSet[str], code_exts: AbstractSet[str], routes: Routes | None = None,
) -> LinkHarvest:
    """Add every wikilink and CommonMark link edge to ``graph`` and collect
    broken links, doc-to-code links, ambiguity, and machine-link counts.
    ``doc_exts`` / ``code_exts`` are ``lib.docs.doc_graph``'s extension sets;
    ``routes`` claims the targets a docs site resolves itself."""
    name_index = _build_name_index(docs, repo_root)
    doc_set = set(docs)
    harvest = LinkHarvest(rel=rel)
    for d in docs:
        text = texts.get(d)
        if text is None:  # unreadable: skipped, Layer 0 stays best-effort
            continue
        # Strip code spans before harvesting links: a link target inside a
        # fence or backtick span is a documentation sample (FORMAT specs,
        # wikilink-syntax demos), not a navigation edge.
        fenced = strip_fenced_lines(text)
        link_text = INLINE_CODE_RE.sub("", fenced)
        _harvest_wikilinks(
            d, link_text, fenced.split("\n"), repo_root, name_index, doc_set, graph, harvest,
        )
        _harvest_mdlinks(
            d, link_text, repo_root, doc_set, graph, harvest,
            doc_exts=doc_exts, code_exts=code_exts, routes=routes,
        )
    return harvest


# Conventional filenames that get mentioned all the time and don't need a
# cross-reference every time they're named - excluded from the missing-xref scan.
XREF_SKIP_NAMES = {
    "readme.md", "index.md", "_index.md", "license.md", "changelog.md",
    "contributing.md", "code_of_conduct.md", "security.md", "agents.md",
    "claude.md", "gemini.md", "home.md", "notes.md",
    "readme.rst", "index.rst", "index.txt",
    "readme.adoc", "index.adoc", "nav.adoc", "contributing.adoc",
}


def _xref_target(candidates: list[Path], source: Path) -> Path | None:
    """The one doc a bare filename names from ``source``, or None.

    A filename shared by several docs (every skill's ``SKILL.md``) names the one
    in the source's own directory, or no doc at all (#1229): picking one of the
    others would cite a doc the writer never meant."""
    if len(candidates) == 1:
        return candidates[0]
    same_dir = [c for c in candidates if c.parent == source.parent]
    return same_dir[0] if len(same_dir) == 1 else None


def missing_xrefs(
    docs: list[Path], texts: dict[Path, str], graph: nx.DiGraph, rel: Callable[[Path], str],
) -> list[MissingXref]:
    """Docs that name another doc's filename in prose but never link to it
    (Karpathy Lint: "missing cross-references").

    High-precision: matches the exact filename (e.g. `payments.md`) outside
    fenced code, only for non-conventional target docs, only when the name
    picks out one doc (``_xref_target``), and only when no link or reference
    edge to that target already exists.
    """
    by_name: dict[str, list[Path]] = {}
    for d in docs:
        if d.name.lower() not in XREF_SKIP_NAMES:
            by_name.setdefault(d.name.lower(), []).append(d)
    if not by_name:
        return []
    alt = "|".join(re.escape(n) for n in sorted(by_name, key=len, reverse=True))
    pattern = re.compile(r"(?<![\w./-])(" + alt + r")\b", re.IGNORECASE)
    edges = set(graph.edges())
    out: list[MissingXref] = []
    for d in docs:
        text = texts.get(d)
        if not text:
            continue
        seen: set[Path] = set()
        for m in pattern.finditer(strip_fenced_lines(text)):
            t = _xref_target(by_name.get(m.group(1).lower(), []), d)
            if t is None or t == d or t in seen:
                continue
            seen.add(t)
            if (rel(d), rel(t)) not in edges:  # already linked -> not missing
                out.append({"from": rel(d), "to": rel(t)})
    return out
