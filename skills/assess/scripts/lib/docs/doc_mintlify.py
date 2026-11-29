"""Mintlify navigation and site routes for the doc graph (#1744).

A Mintlify site lists its pages in a navigation file and links them by site
route (``/guides/install``), so a graph that reads neither shows the site as
orphans, islands and broken links.

Detection: a folder above a doc (up to the repository root) holding
``mint.json``, or a ``docs.json`` with Mintlify's shape (a ``$schema`` on
``mintlify.com``, or ``theme`` with ``navigation``). ``docs.json`` wins over
``mint.json`` in one folder. Any other ``docs.json`` is ignored, as is a
navigation file that is untracked, excluded or not a JSON object.

Routes: in a doc under a site folder (the nearest one wins), a link target
starting with one ``/`` is read from the site folder: the exact file (static
assets), then ``route.mdx``, ``route.md`` and ``route/index.mdx``. A route
matching none is broken, even when the folder ``route/`` exists. One exception: a
target with a file extension that names a file at the same path from the
repository root keeps resolving there, as it does outside a site.

Navigation: every string in a ``pages`` list and every ``root`` value, at any
depth of ``navigation``, is a page; OpenAPI endpoint entries (``GET /pets``) and
URLs are not. The navigation file joins the graph as a hub node and an entry
point, as an Obsidian ``.base`` view does, with a ``link`` edge to each page. An
entry with no page is a broken link of kind ``mintlify``, its target spelt as a
route (``/guides/gone``). In a scoped run whose
scope leaves the navigation file out, no node is added: the listed pages in
scope are entry points instead.

Not read: relative extensionless links, JSX ``href`` attributes, ``$ref``
includes, redirects and generated endpoint pages.

``lib.docs.doc_graph`` is the only caller. Tests:
``tests/test_doc_graph_mintlify.py``.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from lib.history.git_churn import tracked_files

if TYPE_CHECKING:  # annotation only; the caller owns the networkx import
    import networkx as nx

    from lib.docs.doc_links import LinkHarvest
    from lib.run.run_scope import Scope

# Read in this order: a folder holding both is configured by ``docs.json``.
NAV_FILE_NAMES = ("docs.json", "mint.json")
_PAGE_SUFFIXES = (".mdx", ".md")
_SCHEMA_RE = re.compile(r"^https?://(?:www\.)?mintlify\.com/", re.IGNORECASE)
# A `pages` string that is no page file: an OpenAPI endpoint or a URL.
_NOT_A_PAGE_RE = re.compile(
    r"(?:^|\s)(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|WEBHOOK)\s+\S"
    r"|^[A-Za-z][A-Za-z0-9+.-]*:"
)


def page_entries(navigation: object) -> list[str]:
    """Page entries at any depth of ``navigation``, in file order."""
    return list(dict.fromkeys(e for e in _walk(navigation) if not _NOT_A_PAGE_RE.search(e)))


def _walk(node: object) -> Iterator[str]:
    if isinstance(node, list):
        for item in node:
            yield from _walk(item)
    elif isinstance(node, dict):
        for key, value in node.items():
            if key == "root" and isinstance(value, str):
                yield value
            elif key == "pages" and isinstance(value, list):
                for item in value:
                    if isinstance(item, str):
                        yield item
                    else:
                        yield from _walk(item)
            else:
                yield from _walk(value)


def _file_for(site_root: Path, route: str, *, exact: bool) -> Path | None:
    """The file a route names under ``site_root``, or None. ``exact`` also
    accepts the route as a file name (an asset, or a page with its extension)."""
    route = route.strip("/")
    names = [f"{route}{s}" for s in _PAGE_SUFFIXES] + [f"{route}/index.mdx"] if route else [
        f"index{s}" for s in _PAGE_SUFFIXES]
    for name in ([route] if exact and route else []) + names:
        try:
            found = (site_root / name).resolve()
            if found.is_file() and found.is_relative_to(site_root):
                return found
        except (OSError, RuntimeError, ValueError):
            continue
    return None


@dataclass
class _Site:
    nav: Path
    pages: list[str]


@dataclass
class MintlifySites:
    """The Mintlify sites above a repository's docs, keyed by site folder."""

    repo_root: Path
    by_root: dict[Path, _Site]

    def route(self, source: Path, target: str) -> tuple[bool, Path | None]:
        """``(claimed, file)`` for a link ``target`` written in ``source``.
        Unclaimed targets resolve as they do outside a site; a claimed one with
        no file is broken."""
        if not target.startswith("/") or target.startswith("//"):
            return False, None
        root = next((p for p in source.parents if p in self.by_root), None)
        if root is None:
            return False, None
        found = _file_for(root, target, exact=True)
        if found is None and Path(target).suffix and (self.repo_root / target.lstrip("/")).is_file():
            return False, None
        return True, found

    def add_navigation(
        self, graph: nx.DiGraph, docs: list[Path], rel: Callable[[Path], str],
        harvest: LinkHarvest, scope: Scope | None,
    ) -> list[str]:
        """Add each navigation file's edges and broken entries; return the entry
        points it gives (the hub node, or the listed pages out of scope)."""
        doc_set = set(docs)
        # Where each site's `/route` links start, for the graph's broken-link grouping.
        graph.graph["site_roots"] = sorted(
            "" if r == self.repo_root else r.relative_to(self.repo_root).as_posix()
            for r in self.by_root)
        entries: list[str] = []
        for root, site in sorted(self.by_root.items()):
            in_scope = scope is None or scope.contains(site.nav)
            listed: list[str] = []
            missing = False
            for entry in site.pages:
                exact = Path(entry).suffix.lower() in _PAGE_SUFFIXES
                found = _file_for(root, entry, exact=exact)
                if found is None:
                    if in_scope:  # spelt as a route, so it groups with links to it
                        harvest.add_broken(site.nav, "/" + entry.strip("/"), "mintlify")
                        missing = True
                elif found in doc_set:
                    listed.append(rel(found))
            if not in_scope:
                entries.extend(listed)
                continue
            if not (listed or missing):
                continue
            hub = rel(site.nav)
            graph.add_node(hub)  # the source of its broken entries, edges or not
            graph.add_edges_from(((hub, page) for page in listed), kind="link")
            entries.append(hub)
        return entries


def _read_site(folder: Path, readable: Callable[[Path], bool]) -> _Site | None:
    """The site whose navigation file sits in ``folder``, or None."""
    for name in NAV_FILE_NAMES:
        nav = folder / name
        if not nav.is_file() or not readable(nav):
            continue
        try:
            data = json.loads(nav.read_text(encoding="utf-8-sig", errors="replace"))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(data, dict):
            continue
        if name == "docs.json" and not (
            _SCHEMA_RE.match(str(data.get("$schema", "")))
            or ("theme" in data and "navigation" in data)
        ):
            continue
        try:
            return _Site(nav, page_entries(data.get("navigation")))
        except RecursionError:  # nested past what the walk can follow
            continue
    return None


def find_sites(
    docs: list[Path], repo_root: Path, extra_exclude_dirs: set[str] | None = None,
    extra_exclude_patterns: list[str] | None = None,
) -> MintlifySites:
    """The Mintlify sites in any folder from each doc up to ``repo_root``."""
    from lib.assess_config import is_user_excluded
    from lib.docs.doc_graph import is_repo_file  # doc_graph imports this module

    tracked = tracked_files(repo_root)

    def readable(nav: Path) -> bool:
        return is_repo_file(nav, repo_root, tracked) and not is_user_excluded(
            nav.relative_to(repo_root), extra_exclude_dirs or set(), extra_exclude_patterns or [])

    folders: set[Path] = set()
    for doc in docs:
        for parent in doc.parents:
            if parent in folders or not parent.is_relative_to(repo_root):
                break
            folders.add(parent)
    found = {folder: _read_site(folder, readable) for folder in sorted(folders)}
    return MintlifySites(repo_root, {f: s for f, s in found.items() if s is not None})
