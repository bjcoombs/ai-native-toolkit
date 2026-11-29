"""Mintlify navigation and site routes in the doc graph (#1744).

All sites here are invented: a `site/` folder with a `docs.json` (or `mint.json`)
and a few pages.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from lib.docs.doc_graph import DocGraphResult, build_doc_graph
from lib.docs.doc_graph_layout import group_broken_links
from lib.docs.doc_mintlify import page_entries
from lib.run.run_scope import Scope
from lib.run_context_types import BrokenLink

SCHEMA = "https://mintlify.com/docs.json"


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _site(root: Path, nav: object = None, *, name: str = "docs.json",
          config: dict[str, object] | None = None, links: str = "") -> None:
    if nav is None:
        nav = {"groups": [{"group": "Start", "pages": [
            "index", {"group": "Guides", "pages": ["guides/install"]}]}]}
    body = {"$schema": SCHEMA, "navigation": nav} if config is None else config
    _write(root, f"site/{name}", json.dumps(body))
    _write(root, "site/index.mdx",
           "# Home\n\n[Install](/guides/install)\n[Gone](/guides/missing)\n" + links)
    _write(root, "site/guides/install.mdx", "# Install\n")
    _write(root, "site/notes/stray.mdx", "# Stray\n")


def _broken(result: DocGraphResult) -> set[tuple[str, str]]:
    return {(b["from"], b["target"]) for b in result.broken_links}


def test_listed_pages_are_reachable_and_routes_resolve(tmp_path: Path) -> None:
    _site(tmp_path)
    result = build_doc_graph(tmp_path)

    for page in ("site/index.mdx", "site/guides/install.mdx"):
        assert page not in result.orphans
        assert page not in result.unreachable
    assert _broken(result) == {("site/index.mdx", "/guides/missing")}
    assert "site/notes/stray.mdx" in result.unreachable
    assert "site/notes/stray.mdx" in result.orphans
    assert "site/docs.json" in result.entry_points
    assert result.graph is not None
    assert result.graph.has_edge("site/index.mdx", "site/guides/install.mdx")


def test_mint_json_is_read(tmp_path: Path) -> None:
    _site(tmp_path, name="mint.json", config={"navigation": [
        {"group": "Start", "pages": ["index", "guides/install"]}]})
    result = build_doc_graph(tmp_path)

    assert result.unreachable == ["site/notes/stray.mdx"]
    assert _broken(result) == {("site/index.mdx", "/guides/missing")}


def test_theme_and_navigation_without_schema_is_mintlify(tmp_path: Path) -> None:
    _site(tmp_path, config={"theme": "mint", "navigation": {"pages": ["index"]}})
    result = build_doc_graph(tmp_path)

    assert "site/docs.json" in result.entry_points
    assert "site/index.mdx" not in result.unreachable


@pytest.mark.parametrize("division", [
    "tabs", "anchors", "dropdowns", "versions", "languages",
])
def test_pages_are_read_at_any_depth(tmp_path: Path, division: str) -> None:
    _site(tmp_path, {division: [{"name": "a", "groups": [
        {"group": "g", "root": "index", "pages": [
            {"group": "h", "pages": ["/guides/install"]}]}]}]})
    result = build_doc_graph(tmp_path)

    assert result.unreachable == ["site/notes/stray.mdx"]


def test_navigation_entry_with_no_page_is_broken(tmp_path: Path) -> None:
    _site(tmp_path, {"pages": ["index", "guides/install", "guides/gone"]})
    result = build_doc_graph(tmp_path)

    assert ("site/docs.json", "/guides/gone") in _broken(result)
    kinds = {b["kind"] for b in result.broken_links if b["from"] == "site/docs.json"}
    assert kinds == {"mintlify"}
    assert result.dangling_links == 2


def test_navigation_with_no_existing_page_is_still_a_node(tmp_path: Path) -> None:
    _site(tmp_path, {"pages": ["guides/gone"]})
    result = build_doc_graph(tmp_path)

    assert ("site/docs.json", "/guides/gone") in _broken(result)
    assert result.graph is not None
    assert "site/docs.json" in result.graph


def test_a_page_both_listed_and_linked_is_one_missing_target(tmp_path: Path) -> None:
    _site(tmp_path, {"pages": ["index", "guides/missing"]})
    result = build_doc_graph(tmp_path)

    assert result.graph is not None
    assert group_broken_links(result.broken_links, result.graph.graph["site_roots"]) == [
        {"target": "site/guides/missing", "sources": ["site/index.mdx", "site/docs.json"]}]


def test_the_same_missing_route_in_two_places_stays_two_targets(tmp_path: Path) -> None:
    _site(tmp_path)
    _write(tmp_path, "api/docs.json", json.dumps({"$schema": SCHEMA, "navigation": {
        "pages": ["index"]}}))
    _write(tmp_path, "api/index.mdx", "[x](/guides/missing)\n")
    _write(tmp_path, "README.md", "[x](/guides/missing)\n")
    result = build_doc_graph(tmp_path)

    assert result.graph is not None
    groups = group_broken_links(result.broken_links, result.graph.graph["site_roots"])
    assert sorted(g["target"] for g in groups) == [
        "api/guides/missing", "guides/missing", "site/guides/missing"]


def test_a_site_at_the_repository_root_keys_routes_from_the_root() -> None:
    broken: list[BrokenLink] = [{"from": "index.mdx", "target": "/gone", "kind": "mdlink"}]
    assert group_broken_links(broken, [""]) == [{"target": "gone", "sources": ["index.mdx"]}]


def test_deeply_nested_navigation_does_not_crash(tmp_path: Path) -> None:
    _site(tmp_path)
    depth = 5000
    _write(tmp_path, "site/docs.json", '{"$schema": "%s", "navigation": %s%s}'
           % (SCHEMA, "[" * depth, "]" * depth))

    assert build_doc_graph(tmp_path).available


def test_entries_that_are_not_page_paths_are_not_broken() -> None:
    nav = {
        "tabs": [{"tab": "API", "openapi": "/api/spec.json", "pages": [
            "GET /pets", "/api/spec.json POST /pets/{id}", "WEBHOOK petAdded",
            "https://example.com/changelog", "overview"]}],
        "anchors": [{"anchor": "Blog", "href": "https://example.com"}],
    }
    assert page_entries(nav) == ["overview"]


def test_anchors_queries_assets_index_routes_and_root_route(tmp_path: Path) -> None:
    _site(tmp_path, links=(
        "[a](/guides/install#steps) [b](/guides/install?v=2) [c](/files/sheet.pdf)\n"
        "[d](/reference) [e](/) [f](/plain) [g](/guides)\n"))
    _write(tmp_path, "site/files/sheet.pdf", "x")
    _write(tmp_path, "site/reference/index.mdx", "# Ref\n")
    _write(tmp_path, "site/plain.md", "# Plain\n")
    result = build_doc_graph(tmp_path)

    # `/guides` is a folder with no index page, so the site has no such route.
    assert _broken(result) == {
        ("site/index.mdx", "/guides/missing"), ("site/index.mdx", "/guides")}
    assert result.graph is not None
    assert result.graph.has_edge("site/index.mdx", "site/reference/index.mdx")
    assert result.graph.has_edge("site/index.mdx", "site/plain.md")


def test_route_matching_only_at_the_repo_root_is_broken(tmp_path: Path) -> None:
    _site(tmp_path, links="[x](/handbook)\n[y](/CONTRIBUTING.md)\n")
    _write(tmp_path, "handbook.md", "# Handbook\n")
    _write(tmp_path, "CONTRIBUTING.md", "# Contributing\n")
    result = build_doc_graph(tmp_path)

    # An extensionless route is read against the site root alone; a target that
    # names a repository file keeps resolving from the repository root.
    assert ("site/index.mdx", "/handbook") in _broken(result)
    assert ("site/index.mdx", "/CONTRIBUTING.md") not in _broken(result)


def test_docs_outside_the_site_folder_keep_repo_root_links(tmp_path: Path) -> None:
    _site(tmp_path)
    _write(tmp_path, "README.md", "[s](/site/index.mdx) [r](/guides/install)\n")
    result = build_doc_graph(tmp_path)

    assert ("README.md", "/guides/install") in _broken(result)
    assert ("README.md", "/site/index.mdx") not in _broken(result)


@pytest.mark.parametrize("body", [
    json.dumps({"name": "api", "pages": ["index", "guides/install", "gone"]}),
    json.dumps({"navigation": {"pages": ["index"]}}),
    json.dumps({"theme": "dark"}),
    json.dumps({"$schema": "https://example.com/docs.json", "navigation": []}),
    json.dumps(["index"]),
    "not json {",
])
def test_unrelated_docs_json_changes_nothing(tmp_path: Path, body: str) -> None:
    with_file = tmp_path / "with"
    without = tmp_path / "without"
    for root in (with_file, without):
        _site(root)
        (root / "site/docs.json").unlink()
    _write(with_file, "site/docs.json", body)

    assert build_doc_graph(with_file).as_dict() == build_doc_graph(without).as_dict()


def test_excluded_navigation_file_is_ignored(tmp_path: Path) -> None:
    _site(tmp_path)
    result = build_doc_graph(tmp_path, extra_exclude_patterns=["docs.json"])

    assert "site/docs.json" not in result.entry_points
    assert ("site/index.mdx", "/guides/install") in _broken(result)


def test_untracked_navigation_file_is_ignored(tmp_path: Path) -> None:
    _site(tmp_path)
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "site/index.mdx",
                    "site/guides/install.mdx", "site/notes/stray.mdx"], check=True)
    result = build_doc_graph(tmp_path)

    assert "site/docs.json" not in result.entry_points
    assert ("site/index.mdx", "/guides/install") in _broken(result)


def test_scope_inside_a_site_still_reads_its_navigation(tmp_path: Path) -> None:
    _site(tmp_path, {"pages": ["index", "guides/install", "guides/gone"]})
    _write(tmp_path, "site/guides/other.mdx", "[home](/index)\n")
    result = build_doc_graph(tmp_path, scope=Scope.of(tmp_path, Path("site/guides")))

    assert "site/guides/install.mdx" in result.entry_points
    assert result.unreachable == ["site/guides/other.mdx"]
    assert result.graph is not None
    assert "site/docs.json" not in result.graph
    assert result.broken_links == []
