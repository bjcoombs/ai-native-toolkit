"""The lens TOML, its loader, its per-lens output directory and its stamp (lib/lenses.py, #1698).

Pins that a lens only composes what exists (a model ref, packs, a headline kind, an ordered
list of sections from the report's fixed menu, disclosure ids and its own ``lens_version``),
that the loader's key set is closed and refuses an unknown section, kind or disclosure at
load, that a lens has no inheritance, that its ``lens_version`` never enters the level
block, the ``prior-level.json`` record or the fleet history key, and the proof: the shipped
``handover`` lens over a full run renders byte for byte the report a ``--profile handover``
run renders.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from lib.headline_kinds import DISCLOSURES, KIND_DISCLOSURES
from lib.lenses import (LENS_KEYS, LENSES_DIR, SECTION_IDS, Lens, LensError, lens_choice, lens_dir, lens_names,
                        lens_path, lens_stamp, load_lens, parse_lens)
from lib.packs import parse_pack
from test_headline import ci2  # noqa: F401 - ci2 is a fixture

HANDOVER: dict[str, Any] = {
    "lens_version": "lens-handover-2",
    "model": "handover",
    "packs": [],
    "headline_kind": "readiness",
    "sections": list(SECTION_IDS),
    "disclosures": ["unmeasured_not_met", "model_scope"],
}


def _lens(**changes: Any) -> dict[str, Any]:
    data = {**HANDOVER, **changes}
    return {k: v for k, v in data.items() if v is not None}


# --- the format -----------------------------------------------------------------


def test_the_shipped_lens_is_handover_and_loads() -> None:
    assert lens_names() == ("handover",)
    assert lens_path("handover") == LENSES_DIR / "handover.toml"
    lens = load_lens(lens_path("handover"))
    assert lens == Lens(name="handover", lens_version="lens-handover-2", model="handover", packs=(),
                        headline_kind="readiness", sections=SECTION_IDS,
                        disclosures=("unmeasured_not_met", "model_scope"))


def test_the_key_set_is_closed() -> None:
    assert LENS_KEYS == frozenset({"lens_version", "model", "packs", "headline_kind", "sections", "disclosures"})
    with pytest.raises(LensError, match="unknown key 'layout'"):
        parse_lens("x", _lens(layout="wide"))


@pytest.mark.parametrize("key", ["extends", "inherits", "base", "include"])
def test_a_lens_has_no_inheritance(key: str) -> None:
    with pytest.raises(LensError, match=f"unknown key '{key}'.*no inheritance"):
        parse_lens("x", _lens(**{key: "handover"}))


@pytest.mark.parametrize("key", sorted(LENS_KEYS - {"packs"}))
def test_every_key_but_packs_is_required(key: str) -> None:
    data = dict(HANDOVER)
    del data[key]
    with pytest.raises(LensError, match=f"missing key '{key}'"):
        parse_lens("x", data)


def test_packs_defaults_to_none() -> None:
    data = dict(HANDOVER)
    del data["packs"]
    assert parse_lens("x", data).packs == ()


def test_an_unknown_section_fails_at_load_naming_the_menu() -> None:
    with pytest.raises(LensError, match="unknown section 'charts'.*card, in_place"):
        parse_lens("x", _lens(sections=["card", "charts"]))


def test_the_sections_open_with_the_card_and_name_each_once() -> None:
    with pytest.raises(LensError, match="first section must be 'card'"):
        parse_lens("x", _lens(sections=["metrics", "card"]))
    with pytest.raises(LensError, match="section 'metrics' twice"):
        parse_lens("x", _lens(sections=["card", "metrics", "metrics"]))
    assert parse_lens("x", _lens(sections=["card", "measured"])).sections == ("card", "measured")
    with pytest.raises(LensError, match="'measured', the report's appendix, must be the last"):
        parse_lens("x", _lens(sections=["card", "measured", "metrics"]))


@pytest.mark.parametrize("kind", ["lens", "Readiness", "", 3])
def test_an_unknown_kind_fails_at_load(kind: Any) -> None:
    with pytest.raises(LensError, match="step, readiness, rollup, level"):
        parse_lens("x", _lens(headline_kind=kind))


def test_an_unknown_disclosure_fails_at_load() -> None:
    with pytest.raises(LensError, match="unknown disclosure 'legal'"):
        parse_lens("x", _lens(disclosures=["unmeasured_not_met", "model_scope", "legal"]))


def test_a_lens_may_add_a_disclosure_but_never_drop_one_its_kind_carries() -> None:
    with pytest.raises(LensError, match="drops model_scope"):
        parse_lens("x", _lens(disclosures=["unmeasured_not_met"]))
    added = parse_lens("x", _lens(disclosures=["unmeasured_not_met", "model_scope", "not_attestation"]))
    assert added.disclosures[-1] == "not_attestation"
    assert set(KIND_DISCLOSURES["rollup"]) <= set(DISCLOSURES)


def test_the_model_is_the_default_or_a_shipped_profile() -> None:
    assert parse_lens("x", _lens(model="default")).model == "default"
    with pytest.raises(LensError, match="unknown model 'my.toml'.*default, citizen, handover"):
        parse_lens("x", _lens(model="my.toml"))


def test_lens_version_is_its_own_counter_never_a_model_version() -> None:
    for bad in ("default-2026-11-01", "profile-handover-2026-11-01", "", 1):
        with pytest.raises(LensError, match="lens_version"):
            parse_lens("x", _lens(lens_version=bad))


def test_packs_are_pack_names_each_once() -> None:
    assert parse_lens("x", _lens(packs=["soc2", "team"])).packs == ("soc2", "team")
    with pytest.raises(LensError, match="pack 'soc2' twice"):
        parse_lens("x", _lens(packs=["soc2", "soc2"]))
    with pytest.raises(LensError, match="packs"):
        parse_lens("x", _lens(packs=["../soc2.pack.toml"]))


def test_a_lens_file_name_is_its_name(tmp_path: Path) -> None:
    bad = tmp_path / "Hand Over.toml"
    bad.write_text("", encoding="utf-8")
    with pytest.raises(LensError, match="lens name"):
        load_lens(bad)
    broken = tmp_path / "broken.toml"
    broken.write_text("model = ", encoding="utf-8")
    with pytest.raises(LensError, match="broken.toml"):
        load_lens(broken)
    with pytest.raises(LensError, match="unknown lens 'nope'; the lenses are: handover"):
        lens_path("nope")


# --- the model choice -------------------------------------------------------------


FRAMEWORK_PACK = parse_pack({
    "pack": {"name": "soc2", "version": "2026.11", "kind": "framework"},
    "checks": [{"id": "policy", "title": "Change policy", "why": "An auditor reads it first.",
                "exists": "docs/change-policy.md"}],
})


def test_the_choice_is_the_lens_model_with_its_packs_layered() -> None:
    choice = lens_choice(load_lens(lens_path("handover")))
    assert (choice.kind, choice.name) == ("profile", "handover")
    default = lens_choice(parse_lens("x", _lens(model="default", headline_kind="step", disclosures=[])))
    assert (default.kind, default.name) == ("default", "default")
    with_pack = lens_choice(parse_lens("x", _lens(packs=["soc2"])), (FRAMEWORK_PACK,))
    assert with_pack.name == "handover"


def test_the_choice_needs_exactly_the_packs_the_lens_names() -> None:
    lens = parse_lens("x", _lens(packs=["soc2"]))
    with pytest.raises(LensError, match="names the packs soc2; pass --pack for each"):
        lens_choice(lens)
    with pytest.raises(LensError, match="names the packs none"):
        lens_choice(parse_lens("x", _lens()), (FRAMEWORK_PACK,))


def test_a_step_lens_needs_a_model_with_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.lenses as lenses

    monkeypatch.setattr(lenses, "top_step", lambda model: None)
    with pytest.raises(LensError, match="headline kind step needs a model with Steps"):
        lens_choice(parse_lens("x", _lens(model="default", headline_kind="step", disclosures=[])))


# --- the output paths and the stamp ----------------------------------------------


def test_each_lens_writes_under_its_own_directory(tmp_path: Path) -> None:
    assert lens_dir(tmp_path / ".assess", "handover") == tmp_path / ".assess" / "lenses" / "handover"
    assert lens_stamp(load_lens(lens_path("handover"))) == {"lens": "handover", "lens_version": "lens-handover-2"}


def _core(repo: Path, *argv: str) -> dict[str, Any]:
    from assess_core import main

    assert main([str(repo), "--non-interactive", *argv]) == 0
    ctx: dict[str, Any] = json.loads((repo / ".assess" / "run-context.json").read_text(encoding="utf-8"))
    return ctx


def _lens_run(repo: Path, *argv: str) -> int:
    from assess_lens import main

    return main([str(repo), *argv])


def _git_config(repo: Path, key: str) -> str:
    return subprocess.run(["git", "-C", str(repo), "config", "--get", key], check=True, capture_output=True,
                          encoding="utf-8", errors="replace").stdout.strip()


def test_fixture_repositories_turn_off_git_auto_maintenance(ci2: Path, git_repo: tuple[Path, Any]) -> None:  # noqa: F811
    # git commit otherwise starts a detached `git maintenance run --auto` that holds
    # .git/objects/maintenance.lock after commit returns, and a copy taken next races it (#1731)
    for repo in (ci2, git_repo[0]):
        assert (_git_config(repo, "maintenance.auto"), _git_config(repo, "gc.auto")) == ("false", "0")


def test_handover_as_a_lens_renders_the_profile_report_byte_for_byte(ci2: Path, tmp_path: Path) -> None:  # noqa: F811
    from assess_report import render_report

    twin = tmp_path / "twin" / "ci2"
    shutil.copytree(ci2, twin, ignore=shutil.ignore_patterns("*.lock"))  # a stray git lock never fails the copy
    # today's report: a --profile handover run over every scan
    profile = render_report(_core(ci2, "--profile", "handover", "--all-scans"), "ci2", ci2 / ".assess")
    # the lens: one full default run, then the handover lens scored over it
    _core(twin)
    assert _lens_run(twin, "--lens", "handover") == 0
    assert "for handover ([profile: handover](" in profile  # the readiness verdict leads the card
    out = twin / ".assess" / "lenses" / "handover"
    assert (out / "deterministic-report.md").read_bytes() == profile.encode("utf-8")
    # the default run's own outputs stay where they were
    assert json.loads((twin / ".assess" / "run-context.json").read_text(encoding="utf-8"))["headline"]["kind"] == "step"
    assert {p.name for p in out.iterdir()} >= {"deterministic-report.md", "run-context.json", "badge.json",
                                                "prior-level.json", "lens.json"}


def test_the_lens_version_stamps_each_output_and_never_a_model_key(ci2: Path) -> None:  # noqa: F811
    from lib.fleet.fleet_history import _MATCH_KEYS

    assert not any("lens" in key for key in _MATCH_KEYS)  # the fleet history key never reads a lens
    _core(ci2)
    assert _lens_run(ci2, "--lens", "handover") == 0
    out = ci2 / ".assess" / "lenses" / "handover"
    ctx = json.loads((out / "run-context.json").read_text(encoding="utf-8"))
    assert ctx["lens"] == {"lens": "handover", "lens_version": "lens-handover-2"}
    stamp = json.loads((out / "lens.json").read_text(encoding="utf-8"))
    assert stamp["lens"] == "handover" and stamp["lens_version"] == "lens-handover-2"
    assert stamp["levels_version"] == ctx["level"]["levels_version"]
    assert ctx["level"]["levels_version"].startswith("profile-handover")
    for text in ((out / "prior-level.json").read_text(encoding="utf-8"), json.dumps(ctx["level"]),
                 json.dumps(ctx["headline"])):
        assert "lens" not in text


def test_a_lens_over_a_narrowed_run_is_refused(ci2: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _core(ci2, "--profile", "citizen")
    assert _lens_run(ci2, "--lens", "handover") == 2
    assert "a full run" in capsys.readouterr().err
    assert not (ci2 / ".assess" / "lenses").exists()


def test_an_unknown_lens_is_refused_before_any_write(ci2: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    _core(ci2)
    assert _lens_run(ci2, "--lens", "nope") == 2
    assert "unknown lens 'nope'" in capsys.readouterr().err
    assert not (ci2 / ".assess" / "lenses").exists()


def test_a_pack_edited_since_the_run_is_refused(ci2: Path, capsys: pytest.CaptureFixture[str],  # noqa: F811
                                               tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.lenses as lenses

    pack = tmp_path / "soc2.pack.toml"
    pack.write_text('[pack]\nname = "soc2"\nversion = "1"\nkind = "framework"\n\n[[checks]]\nid = "policy"\n'
                    'title = "Change policy"\nwhy = "An auditor reads it first."\nexists = "README.md"\n',
                    encoding="utf-8")
    _core(ci2, "--pack", str(pack))
    pack.write_text(pack.read_text(encoding="utf-8").replace('version = "1"', 'version = "2"'), encoding="utf-8")
    soc2 = tmp_path / "lenses"
    soc2.mkdir()
    (soc2 / "soc2.toml").write_text(
        'lens_version = "lens-soc2-1"\nmodel = "default"\npacks = ["soc2"]\nheadline_kind = "rollup"\n'
        'sections = ["card", "measured"]\n'
        'disclosures = ["not_attestation", "unmeasured_not_met", "token_scope", "plan_gates"]\n', encoding="utf-8")
    monkeypatch.setattr(lenses, "LENSES_DIR", soc2)
    assert _lens_run(ci2, "--lens", "soc2", "--pack", str(pack)) == 2
    assert "the same --pack files the run used" in capsys.readouterr().err


def test_a_rollup_lens_renders_only_its_sections(ci2: Path, tmp_path: Path,  # noqa: F811
                                                 monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.lenses as lenses

    shipped = tmp_path / "lenses"
    shipped.mkdir()
    (shipped / "estate.toml").write_text(
        'lens_version = "lens-estate-1"\nmodel = "default"\nheadline_kind = "rollup"\n'
        'sections = ["card", "catalogue_coverage", "measured"]\n'
        'disclosures = ["not_attestation", "unmeasured_not_met", "token_scope", "plan_gates", "model_scope"]\n',
        encoding="utf-8")
    monkeypatch.setattr(lenses, "LENSES_DIR", shipped)
    _core(ci2)
    assert _lens_run(ci2, "--lens", "estate") == 0
    report = (ci2 / ".assess" / "lenses" / "estate" / "deterministic-report.md").read_text(encoding="utf-8")
    headings = [line for line in report.splitlines() if line.startswith("## ")]
    assert headings == ["## Catalogue Coverage", "## How this was measured"]
    assert "**Roll-up of " in report
    assert report.index(DISCLOSURES["plan_gates"]) < report.index(DISCLOSURES["model_scope"])


def _soc2_pack(where: Path, name: str = "soc2") -> Path:
    pack = where / f"{name}.pack.toml"
    pack.write_text(f'[pack]\nname = "{name}"\nversion = "1"\nkind = "framework"\n\n[[checks]]\nid = "policy"\n'
                    'title = "Change policy"\nwhy = "An auditor reads it first."\nexists = "README.md"\n',
                    encoding="utf-8")
    return pack


def test_a_lens_names_only_its_own_packs_in_its_outputs(ci2: Path, tmp_path: Path) -> None:  # noqa: F811
    _core(ci2, "--pack", str(_soc2_pack(tmp_path)))
    assert _lens_run(ci2, "--lens", "handover") == 0  # the handover lens names no pack
    out = ci2 / ".assess" / "lenses" / "handover"
    assert json.loads((out / "run-context.json").read_text(encoding="utf-8"))["packs"] == []
    assert "soc2" not in (out / "prior-level.json").read_text(encoding="utf-8")


def test_the_run_packs_may_be_passed_in_any_order(ci2: Path, tmp_path: Path,  # noqa: F811
                                                  monkeypatch: pytest.MonkeyPatch) -> None:
    import lib.lenses as lenses

    first, second = _soc2_pack(tmp_path, "soc2"), _soc2_pack(tmp_path, "team")
    _core(ci2, "--pack", str(first), "--pack", str(second))
    shipped = tmp_path / "lenses"
    shipped.mkdir()
    (shipped / "soc2.toml").write_text(
        'lens_version = "lens-soc2-1"\nmodel = "default"\npacks = ["soc2"]\nheadline_kind = "rollup"\n'
        'sections = ["card", "measured"]\n'
        'disclosures = ["not_attestation", "unmeasured_not_met", "token_scope", "plan_gates"]\n', encoding="utf-8")
    monkeypatch.setattr(lenses, "LENSES_DIR", shipped)
    assert _lens_run(ci2, "--lens", "soc2", "--pack", str(second), "--pack", str(first)) == 0
    ctx = json.loads((ci2 / ".assess" / "lenses" / "soc2" / "run-context.json").read_text(encoding="utf-8"))
    assert [p["name"] for p in ctx["packs"]] == ["soc2"]
