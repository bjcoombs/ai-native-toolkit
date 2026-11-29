"""The fleet page's "Capability by Step and practice" section (#1644): decision, evidence, then limits.

The bundle carries each Step's and team practice's ``decides`` and ``blind_to`` lines and the
evidence classes its criteria read (``lib/fleet/fleet_page_data.py``); the script draws one entry
per Step and practice in that order (``lib/fleet/fleet_page_assets.py``).
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

import fleet_data_fixture as fdf
import fleet_page_fixture as fx
from lib.fleet.fleet_page_data import page_bundle
from test_fleet_page import _parts

NODE = shutil.which("node")
HEADING = "Capability by Step and practice"


def test_the_bundle_carries_each_line_and_evidence_class() -> None:
    model = fdf.model()
    bundle = page_bundle(fdf.build(fx.VARIANTS["counts-only"]), None, model)
    team = [r for r in model["rows"] if r["scope"] == "team"]
    assert [r["decides"] for r in bundle["rows"]] == [r["decides"] for r in team]
    assert [r["blind_to"] for r in bundle["rows"]] == [r["blind_to"] for r in team]
    assert all(r["evidence"] == [] for r in bundle["rows"])  # fixture signals have no producer class
    assert [r["hazard"] for r in bundle["rows"]] == [False] * len(team)
    steps = sorted(model["steps"], key=lambda s: s["step"])
    assert [s["decides"] for s in bundle["steps"]] == [s["decides"] for s in steps]
    assert [s["blind_to"] for s in bundle["steps"]] == [s["blind_to"] for s in steps]


def test_a_model_without_lines_gives_none() -> None:
    model = fdf.model()
    for entry in (*model["rows"], *model["steps"]):
        entry.pop("decides", None)  # type: ignore[misc]
        entry.pop("blind_to", None)  # type: ignore[misc]
    bundle = page_bundle(fdf.build(fx.VARIANTS["counts-only"]), None, model)
    assert all(r["decides"] is None and r["blind_to"] is None for r in (*bundle["rows"], *bundle["steps"]))


def _section(bundle: dict[str, Any], script: str) -> str:
    runner = """
const vm = require("node:vm"); const fs = require("node:fs");
const input = JSON.parse(fs.readFileSync(0, "utf8")); const ctx = {}; vm.createContext(ctx);
vm.runInContext(input.script, ctx); const b = input.bundle;
process.stdout.write(JSON.stringify(ctx.FleetView.renderPage(b, {view: "ownership", unit: b.views[0].units[0].key,
  repo: null}, b.targets, false, {})));
"""
    done = subprocess.run([NODE or "node", "-e", runner], input=json.dumps({"script": script, "bundle": bundle}),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    page: str = json.loads(done.stdout)
    return page.split(f"<h2>{HEADING}</h2>", 1)[1].split("<h2>", 1)[0]


@pytest.mark.parametrize("name", sorted(fx.VARIANTS))
def test_each_step_and_practice_reads_decides_then_evidence_then_limits(name: str) -> None:
    if NODE is None:
        pytest.skip("node is not on PATH")
    script, bundle = _parts(fx.goldens()[f"expected-{name}.html"])
    section = _section(bundle, script)
    entries = re.findall(r"<li><strong>(.*?)</strong><ul>(.*?)</ul></li>", section)
    names = [f"Step {s['step']} · {s['name']}" for s in bundle["steps"]] + [r["title"] for r in bundle["rows"]]
    assert [head for head, _ in entries] == names
    for _, body in entries:
        assert re.findall(r"<li>(Decides|Evidence|Limits)\b", body) == ["Decides", "Evidence", "Limits"]
    for (_, body), entry in zip(entries, [*bundle["steps"], *bundle["rows"]]):
        assert f"<li>Decides: {entry['decides']}</li>" in body.replace("&#39;", "'")
        assert f"<li>Limits: {entry['blind_to']}</li>" in body
    assert "<li>Evidence: held by every measured repository below this unit" in entries[0][1]
    assert re.search(r"<li>Evidence: (\d+ of \d+ measured repositories at the top level|not measured below this unit)\.</li>",
                     entries[-1][1])


def test_a_hazard_row_is_never_read_as_none_at_the_top_level() -> None:
    if NODE is None:
        pytest.skip("node is not on PATH")
    script, bundle = _parts(fx.goldens()["expected-full.html"])
    bundle["rows"][0]["hazard"] = True
    section = _section(bundle, script)
    first = re.findall(r"<li><strong>(.*?)</strong><ul>(.*?)</ul></li>", section)[len(bundle["steps"])][1]
    assert "a harm, not a practice" in first and "at the top level" not in first


def test_an_evidence_class_reaches_the_page() -> None:
    if NODE is None:
        pytest.skip("node is not on PATH")
    script, bundle = _parts(fx.goldens()["expected-full.html"])
    bundle["rows"][0]["evidence"] = ["static", "practice"]
    section = _section(bundle, script)
    assert "<li>Evidence (static, practice): " in section
