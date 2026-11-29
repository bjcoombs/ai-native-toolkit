"""``lead_decisions`` on a rendered report and fleet page, with the field and without it (#1815).

The handover profile is read from its shipped file, and again from a copy with the field cut out.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

import fleet_data_fixture as fdf
import lib.profiles
from assess_report import render_report
from lib.fleet.fleet_data import build_fleet_data
from lib.fleet.fleet_page import write_page
from lib.fleet.fleet_units import build_trees, parse_units, repo_owners
from lib.profiles import profile_path
from lib.report.capability_section import HEADING, LEAD_HEADING
from lib.scoring.level_tally import level_result
from lib.scoring.levels import MaturityModel, load_levels
from test_assess_report import _full_ctx
from test_fleet import make_repo
from test_fleet_cli import fleet_cli
from test_fleet_page import _parts

NODE = shutil.which("node")


def _named(model: MaturityModel) -> list[str]:
    """The head each entry the shipped handover file names reads with, in its order."""
    titles = {r["id"]: r["title"] for r in model["rows"]}
    steps = {s["step"]: f"Step {s['step']} · {s['name']}" for s in model["steps"]}
    return [titles[ref["row"]] if "row" in ref else steps[ref["step"]] for ref in model["lead_decisions"]]


def _without_field(tmp_path: Path) -> Path:
    """A copy of ``handover.toml`` with its ``lead_decisions`` array cut out, and nothing else."""
    text = profile_path("handover").read_text(encoding="utf-8")
    cut, count = re.subn(r"^lead_decisions = \[\n(?:  .*\n)*?\]\n", "", text, flags=re.M)
    assert count == 1
    directory = tmp_path / "profiles"
    directory.mkdir()
    path = directory / "handover.toml"
    path.write_text(cut, encoding="utf-8", newline="\n")
    return path


def _report(model: MaturityModel) -> str:
    return render_report({**_full_ctx(), "level": level_result(model, {})}, "repo")


def _section(report: str) -> str:
    return report.split(f"{HEADING}\n", 1)[1].split("\n## ", 1)[0]


def _heads(text: str) -> list[str]:
    return [line.split("**")[1] for line in text.splitlines() if line.startswith("**")]


def test_the_handover_report_leads_with_the_decisions_its_profile_names(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    model = load_levels(profile_path("handover"))
    named = _named(model)
    with_field = _report(model)
    section = _section(with_field)
    assert section.index(LEAD_HEADING) < section.index("### Steps")
    assert "Under Practices, those in place come first." in section
    lead = section.split(LEAD_HEADING, 1)[1].split("### Steps", 1)[0]
    assert _heads(lead) == named
    assert _heads(section)[: len(named)] == named

    stripped = _without_field(tmp_path)
    monkeypatch.setattr(lib.profiles, "PROFILES_DIR", stripped.parent)
    without = _report(load_levels(stripped))
    assert without != with_field
    assert LEAD_HEADING not in without
    assert "Under Practices" not in without
    # the same entries, each once, whichever order they read in
    assert sorted(_heads(_section(without))) == sorted(_heads(section))
    assert len(set(_heads(section))) == len(_heads(section))


def test_a_default_run_has_no_lead_heading() -> None:
    assert LEAD_HEADING not in _report(load_levels(profile_path("handover").parents[1] / "default.toml"))


def _page(model: MaturityModel, out: Path) -> str:
    mapping = parse_units(tomllib.loads(fdf.UNITS))
    repos = [row["repo"] for row in fdf.ROWS]
    data = build_fleet_data(dict(fdf.STAMP), fdf.ROWS, model,  # type: ignore[arg-type]
                            build_trees(repos, mapping, {}, fdf.CODEOWNERS),
                            owners=repo_owners(mapping, fdf.CODEOWNERS, repos))
    out.mkdir()
    path = write_page(out, data, None, model, [])
    assert path is not None
    return path.read_text(encoding="utf-8")


def _capability(page: str) -> str:
    """The capability section as the page's own script draws it for the root unit."""
    if NODE is None:
        pytest.skip("node is not on PATH")
    script, bundle = _parts(page)
    runner = """
const vm = require("node:vm"); const fs = require("node:fs");
const input = JSON.parse(fs.readFileSync(0, "utf8")); const ctx = {}; vm.createContext(ctx);
vm.runInContext(input.script, ctx); const b = input.bundle;
process.stdout.write(JSON.stringify(ctx.FleetView.renderPage(b, {view: "ownership", unit: b.views[0].units[0].key,
  repo: null}, b.targets, false, {})));
"""
    done = subprocess.run([NODE, "-e", runner], input=json.dumps({"script": script, "bundle": bundle}),
                          capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    html: str = json.loads(done.stdout)
    return html.split("<h2>Capability by Step and practice</h2>", 1)[1].split("<h2>", 1)[0]


def _page_heads(section: str) -> list[str]:
    return [h.replace("&#39;", "'") for h in re.findall(r"<li><strong>(.*?)</strong>", section)]


def test_the_handover_fleet_page_leads_with_the_decisions_its_profile_names(tmp_path: Path) -> None:
    model = load_levels(profile_path("handover"))
    named = _named(model)
    with_field = _page(model, tmp_path / "with")
    without = _page(load_levels(_without_field(tmp_path)), tmp_path / "without")
    assert with_field != without
    assert "lead" in _parts(with_field)[1] and "lead" not in _parts(without)[1]

    section = _capability(with_field)
    lead = section.split("<h3>Decisions that lead</h3>", 1)[1].split("<h3>", 1)[0]
    assert _page_heads(lead) == named
    assert _page_heads(section)[: len(named)] == named
    plain = _capability(without)
    assert "Decisions that lead" not in plain
    assert sorted(_page_heads(plain)) == sorted(_page_heads(section))


def test_a_fleet_profile_run_writes_a_page_that_carries_the_lead(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_repo(tmp_path / "root", "grpa/svc1", files={"README.md": "# svc1\n"})
    monkeypatch.chdir(tmp_path)
    assert fleet_cli.main([str(tmp_path / "root"), "--profile", "handover", "--out", "out"]) == 0
    _, bundle = _parts((tmp_path / "out" / "fleet-view.html").read_text(encoding="utf-8"))
    refs = [{"row": bundle["rows"][e["row"]]["title"]} if "row" in e else e for e in bundle["lead"]]
    model = load_levels(profile_path("handover"))
    titles = {r["id"]: r["title"] for r in model["rows"]}
    assert refs == [{"row": titles[r["row"]]} if "row" in r else dict(r) for r in model["lead_decisions"]]
