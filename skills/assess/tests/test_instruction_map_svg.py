"""instruction-map-svg.py and lib/instructions/instruction_map_view.py: the instruction-file map
(#1897, part of #1850).

A fixture repository's ``instruction_map`` block is rendered and read back through the
``data-*`` attributes: block area follows token order, the always-loaded and disclosure-break
markers sit on the expected files, a file with no instruction units is grey and the SVG calls
itself a proxy. The in-process tests stand in a slice layout for squarify (area kept, so the
area order is the real one); one test runs the shipped script through ``uv run --script``
with the real squarify.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import types
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import pytest

from assess_test_support import quiet_git_maintenance, stub_heavy_deps
from lib.instructions import instruction_map_view as view
from lib.instructions.instruction_map import scan_instruction_map
from lib.svg_scope import SCOPES
from svg_cascade import overridden_text_attributes
from test_diagram_scoping import scope_problems
from test_instruction_map import FILES

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "instruction-map-svg.py"
_SVG = "{http://www.w3.org/2000/svg}"

# The test_instruction_map fixture, plus a skill that breaks a disclosure rule (no
# description) and a reference with no instruction units (a heading only).
MAP_FILES = {
    **FILES,
    ".claude/skills/bare/SKILL.md": ("---\nname: bare\n---\n# Bare\n\nSee "
                                     "[notes](references/notes.md).\n\n"
                                     + "If the build is red, stop and say why.\n" * 40),
    ".claude/skills/bare/references/notes.md": "# Notes\n",
}


def _slice_squarify() -> types.ModuleType:
    """A squarify stand-in: area-preserving slices along the longer side."""
    mod = types.ModuleType("squarify")

    def normalize_sizes(sizes: list[float], dx: float, dy: float) -> list[float]:
        total = sum(sizes)
        return [s * dx * dy / total for s in sizes]

    def squarify(sizes: list[float], x: float, y: float, dx: float, dy: float) -> list[dict[str, float]]:
        out = []
        for s in sizes:
            if dx >= dy:
                w = s / dy
                out.append({"x": x, "y": y, "dx": w, "dy": dy})
                x += w
            else:
                h = s / dx
                out.append({"x": x, "y": y, "dx": dx, "dy": h})
                y += h
        return out

    mod.normalize_sizes = normalize_sizes  # type: ignore[attr-defined]
    mod.squarify = squarify  # type: ignore[attr-defined]
    return mod


@pytest.fixture(scope="module")
def script() -> Iterator[types.ModuleType]:
    with pytest.MonkeyPatch.context() as mp:
        stub_heavy_deps(mp, ("numpy",))
        mp.setitem(__import__("sys").modules, "squarify", _slice_squarify())
        spec = importlib.util.spec_from_file_location("instruction_map_svg", _SCRIPT)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        yield mod


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   text=True, encoding="utf-8", errors="replace")


@pytest.fixture(scope="module")
def run_context(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("map") / "repo"
    root.mkdir()
    _git(root, "init", "-q")
    quiet_git_maintenance(root)
    _git(root, "config", "user.email", "t@example.com")
    _git(root, "config", "user.name", "t")
    for rel, body in MAP_FILES.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    out = root / ".assess" / "run-context.json"
    out.parent.mkdir()
    out.write_text(json.dumps({"instruction_map": scan_instruction_map(root)}), encoding="utf-8")
    return out


def _blocks(svg: str) -> dict[str, dict[str, str]]:
    tree = ET.fromstring(svg)
    return {r.attrib["data-path"]: dict(r.attrib) for r in tree.iter(f"{_SVG}rect")
            if r.attrib.get("class") == "blk"}


def _markers(svg: str, kind: str) -> set[str]:
    tree = ET.fromstring(svg)
    return {e.attrib["data-for"] for e in tree.iter() if e.attrib.get("data-marker") == kind}


@pytest.fixture(scope="module")
def rendered(script: types.ModuleType, run_context: Path) -> str:
    out = run_context.parent / "instruction-map.svg"
    assert script.main([str(run_context)]) == 0
    return out.read_text(encoding="utf-8")


def test_block_area_follows_token_order(rendered: str, run_context: Path) -> None:
    files = json.loads(run_context.read_text(encoding="utf-8"))["instruction_map"]["files"]
    blocks = _blocks(rendered)
    assert set(blocks) == {f["path"] for f in files}
    area = {p: float(b["width"]) * float(b["height"]) for p, b in blocks.items()}
    tokens = {p: int(b["data-tokens"]) for p, b in blocks.items()}
    by_tokens = sorted(tokens, key=lambda p: (tokens[p], p))
    assert [area[p] for p in by_tokens] == sorted(area[p] for p in by_tokens)
    total_area = sum(area.values())
    for p in blocks:  # area is proportional to tokens across folders
        assert abs(area[p] / total_area - tokens[p] / sum(tokens.values())) < 1e-4  # no approx: numpy is stood in for


def test_markers_sit_on_the_expected_files(rendered: str) -> None:
    assert _markers(rendered, "always") == {"CLAUDE.md", "docs/rules.md", ".cursor/rules/always.mdc"}
    assert _markers(rendered, "disclosure") == {".claude/skills/bare/SKILL.md"}
    blocks = _blocks(rendered)
    assert "description_missing" in blocks[".claude/skills/bare/SKILL.md"]["data-disclosure-breaks"]
    assert "data-disclosure-breaks" not in blocks["CLAUDE.md"]
    assert blocks["CLAUDE.md"]["data-load"] == "always"
    assert blocks[".claude/agents/helper.md"]["data-load"] == "on_demand"


def test_a_file_with_null_ratios_is_grey(rendered: str) -> None:
    block = _blocks(rendered)[".claude/skills/bare/references/notes.md"]
    assert block["fill"] == view.NULL_GREY and block["data-band"] == "none"
    assert "data-conditional-share" not in block and "data-directive-density" not in block
    measured = _blocks(rendered)[".claude/skills/demo/SKILL.md"]
    assert measured["fill"] != view.NULL_GREY and measured["data-conditional-share"] == "0.75"


def test_the_svg_carries_the_proxy_label_and_its_readings(rendered: str) -> None:
    tree = ET.fromstring(rendered)
    assert "proxy" in (tree.find(f"{_SVG}title").text or "")
    assert "proxy" in (tree.find(f"{_SVG}desc").text or "")
    assert view.PROXY_NOTE in rendered and "not a grade" in rendered
    block = _blocks(rendered)[".claude/skills/demo/SKILL.md"]
    for key in ("data-token-family", "data-conditional-share", "data-nested-conditions",
                "data-nested-per-unit", "data-directive-density", "data-commits", "data-kind"):
        assert key in block
    assert "estimate_chars_4" in rendered or "ctok_v" in rendered


def test_the_svg_is_scoped_and_themed(rendered: str) -> None:
    scope = SCOPES["instruction-map"]
    assert scope_problems(rendered, scope) == []
    assert overridden_text_attributes(rendered) == []
    assert "prefers-color-scheme: dark" in rendered and 'class="f-bg"' in rendered


def test_an_empty_block_skips_with_one_line(script: types.ModuleType, tmp_path: Path,
                                            capsys: pytest.CaptureFixture[str]) -> None:
    for body in ({"instruction_map": {"available": True, "files": []}}, {},
                 {"instruction_map": "not run under profile handover"}):
        ctx = tmp_path / "run-context.json"
        ctx.write_text(json.dumps(body), encoding="utf-8")
        assert script.main([str(ctx)]) == 0
        assert not (tmp_path / "instruction-map.svg").exists()
        assert capsys.readouterr().out.count("\n") == 1
    assert script.main([str(tmp_path / "missing.json")]) == 1


def test_no_history_keeps_band_colours_and_calibrate_prints(script: types.ModuleType,
                                                            run_context: Path, tmp_path: Path,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    block = json.loads(run_context.read_text(encoding="utf-8"))["instruction_map"]
    for f in block["files"]:
        f["commits"] = None
    block["churn_window"] = None
    ctx = tmp_path / "run-context.json"
    ctx.write_text(json.dumps({"instruction_map": block}), encoding="utf-8")
    out = tmp_path / "map.svg"
    assert script.main([str(ctx), "-o", str(out), "--calibrate"]) == 0
    text = capsys.readouterr().out
    assert "Five largest" in text and "Five most conditional" in text
    blocks = _blocks(out.read_text(encoding="utf-8"))
    assert blocks[".claude/skills/demo/SKILL.md"]["fill"] == view.BAND_COLOURS[-1]
    assert "data-commits" not in blocks["CLAUDE.md"]
    assert "No readable git history" in out.read_text(encoding="utf-8")


def test_bands_and_labels() -> None:
    assert view.band_of(None) is None
    assert view.band_of(0.0) == 0
    assert view.band_of(view.BAND_EDGES[0]) == 1
    assert view.band_of(1.0) == len(view.BAND_EDGES)
    labels = [view.band_label(i) for i in range(len(view.BAND_COLOURS))]
    assert labels[0].startswith("<") and labels[-1].endswith("%+")
    assert len(view.BAND_COLOURS) == len(view.BAND_EDGES) + 1


def _file(path: str, tokens: int, share: float | None) -> dict[str, object]:
    return {"path": path, "kind": "skill", "load": "on_demand", "tokens": tokens,
            "token_family": "estimate_chars_4",
            "ratios": {"conditional_share": share, "nested_conditions": 0,
                       "nested_per_unit": None if share is None else 0.0,
                       "directive_density": None if share is None else 0.0},
            "sections": [], "commits": 1, "disclosure_breaks": [], "mirrors": []}


def test_calibration_names_a_band_that_holds_most_files() -> None:
    files = [_file(f"s{i}.md", 10 * i, 0.0) for i in range(9)] + [_file("x.md", 5, None)]
    lines = view.calibration_lines(files)  # type: ignore[arg-type]
    assert lines[1] == "- `s8.md` 80"
    assert any(re.search(r"Bands over 80% of files: <\d+% \(9 of 10\)", line) for line in lines)
    few = view.calibration_lines(files[:1] + files[-1:])  # type: ignore[arg-type]
    assert "Bands over 80% of files: none" in few


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not on PATH")
def test_the_shipped_script_renders_with_real_squarify(run_context: Path, tmp_path: Path) -> None:
    out = tmp_path / "real.svg"
    result = subprocess.run(["uv", "run", "--script", str(_SCRIPT), str(run_context), "-o", str(out)],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    assert result.returncode == 0, result.stderr
    blocks = _blocks(out.read_text(encoding="utf-8"))
    area = {p: float(b["width"]) * float(b["height"]) for p, b in blocks.items()}
    tokens = {p: int(b["data-tokens"]) for p, b in blocks.items()}
    order = sorted(tokens, key=lambda p: tokens[p])
    assert all(area[a] <= area[b] + 1e-6 for a, b in zip(order, order[1:]) if tokens[a] < tokens[b])


@pytest.mark.toolkit_repo
def test_the_map_renders_every_skill_of_this_repository(script: types.ModuleType, tmp_path: Path) -> None:
    from assess_test_support import TOOLKIT_ROOT
    ctx = tmp_path / "run-context.json"
    ctx.write_text(json.dumps({"instruction_map": scan_instruction_map(TOOLKIT_ROOT)}), encoding="utf-8")
    assert script.main([str(ctx)]) == 0
    blocks = _blocks((tmp_path / "instruction-map.svg").read_text(encoding="utf-8"))
    skills = {p.relative_to(TOOLKIT_ROOT).as_posix() for p in (TOOLKIT_ROOT / "skills").glob("*/SKILL.md")}
    assert skills and skills <= set(blocks)


def test_zero_commits_keeps_the_band_hue_and_one_file_reads_singular(
        script: types.ModuleType, tmp_path: Path) -> None:
    files = [_file("a.md", 50, 0.5), _file("b.md", 50, 0.5)]
    files[0]["commits"], files[1]["commits"] = 0, 4
    fills = script.fills(files)
    assert fills["a.md"] != fills["b.md"]
    r, g, b = (int(fills["a.md"][i:i + 2], 16) for i in (1, 3, 5))
    assert max(r, g, b) - min(r, g, b) > 20  # still a hue, not the churn grey
    ctx = tmp_path / "run-context.json"
    ctx.write_text(json.dumps({"instruction_map": {
        "available": True, "proxy": True, "token_family": "estimate_chars_4",
        "churn_window": "last 12mo", "files": files[:1]}}), encoding="utf-8")
    assert script.main([str(ctx)]) == 0
    assert "1 instruction file," in (tmp_path / "instruction-map.svg").read_text(encoding="utf-8")


def test_a_block_too_small_for_the_border_is_named_in_the_legend() -> None:
    """An always-loaded file under the border's 4px floor is listed in the legend (#1907)."""
    tiny = _file("AGENTS.md", 1, 0.0)
    big = _file("CLAUDE.md", 5000, 0.5)
    tiny["load"] = big["load"] = "always"
    block = {"available": True, "proxy": True, "token_family": "estimate_chars_4",
             "churn_window": None, "files": [big, tiny]}
    placed = [view.Placed(16, 64, 680, 500, big, view.BAND_COLOURS[3]),  # type: ignore[arg-type]
              view.Placed(696, 64, 0.31, 500, tiny, view.BAND_COLOURS[0])]  # type: ignore[arg-type]
    svg = view.render_svg(placed, block)  # type: ignore[arg-type]
    assert _markers(svg, "always") == {"CLAUDE.md"}
    texts = [t.text or "" for t in ET.fromstring(svg).iter(f"{_SVG}text")]
    assert any("too small" in t and "AGENTS.md" in t and "CLAUDE.md" not in t for t in texts)
    roomy = view.render_svg(placed[:1], {**block, "files": [big]})  # type: ignore[arg-type,typeddict-item]
    assert not any("too small" in t for t in (e.text or "" for e in ET.fromstring(roomy).iter(f"{_SVG}text")))


def test_a_mirror_is_named_in_the_title_and_data() -> None:
    f = _file("AGENTS.md", 100, 0.2)
    f["mirrors"] = ["CLAUDE.md"]
    assert "mirrored by CLAUDE.md" in view.block_title(f, None)  # type: ignore[arg-type]
    assert view.block_values(f)["mirrors"] == "CLAUDE.md"  # type: ignore[arg-type]
    f["mirrors"] = []
    assert view.block_values(f)["mirrors"] is None  # type: ignore[arg-type]


def test_the_too_small_line_fits_the_width_and_counts_the_rest() -> None:
    files = [_file(f".cursor/rules/backend-conventions-{i}.mdc", 1, 0.0) for i in range(6)]
    for f in files:
        f["load"] = "always"
    placed = [view.Placed(16, 64, 0.3, 500, f, view.BAND_COLOURS[0]) for f in files]  # type: ignore[arg-type]
    line = view._unmarked(placed)
    assert line is not None and len(line) * 6.6 <= view.W - 32
    shown = line.count(".mdc")
    assert 1 <= shown < 6 and line.endswith(f"and {6 - shown} more")
    one = view._unmarked(placed[:1] + [view.Placed(16, 64, 0.3, 500, {**files[0], "path": "x/" * 80 + "AGENTS.md"},  # type: ignore[arg-type,dict-item]
                                                   view.BAND_COLOURS[0])])
    assert one is not None and len(one) * 6.6 <= view.W - 32 and one.endswith("and 1 more")
    long = view._unmarked([view.Placed(16, 64, 0.3, 500, {**files[0], "path": "x/" * 80 + "AGENTS.md"},  # type: ignore[arg-type,dict-item]
                                       view.BAND_COLOURS[0])])
    assert long is not None and len(long) * 6.6 <= view.W - 32 and long.endswith("x/AGENTS.md")
