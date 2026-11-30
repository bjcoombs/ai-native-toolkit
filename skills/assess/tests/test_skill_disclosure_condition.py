"""The skill-disclosure condition (#1045): read per skill unit, met, unmet or not measured, no Step gate."""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest

import lib.scoring.level_tally as lt
import lib.manifest.check_manifest as cm
import lib.unit_readings as ur
from lib.manifest.manifest_whys import condition_fixes
from lib.scoring.next_step_guidance import guidance
from lib.skill_disclosure import scan_skill_disclosure
from lib.unit_components import KINDS
from test_unit_readings import _read, _write

CID = "skill-disclosure.1"
# The why, byte for byte: #1045's text, with #1845's router point (a split keeps behaviour only
# when SKILL.md becomes a short router; a long file still drops instructions, #1841).
WHY = ("A skill loads its whole SKILL.md each time it triggers, so detail only one branch needs "
       "spends context before work starts. A split works best when SKILL.md becomes a short router "
       "that names the reference each step needs; agents can still drop instructions from a long file.")
WHY_SOURCE = "https://docs.claude.com/en/docs/agents-and-tools/agent-skills/best-practices"

PLUGIN = {
    ".claude-plugin/plugin.json": '{"name": "p"}\n',
    "agents/reviewer.md": "---\nname: reviewer\ndescription: Reviews.\n---\n",
    "skills/good/SKILL.md": "---\nname: good\ndescription: Does good things.\n---\nSee [g](references/g.md).\n",
    "skills/good/references/g.md": "# G\n",
    "skills/bad/SKILL.md": "---\nname: bad\n---\nSee [gone](references/gone.md).\n",
}


def _condition(result: Any) -> Any:
    return next(c for c in result["conditions"] if c["id"] == CID)


# --- the condition ---------------------------------------------------------------------


@pytest.mark.parametrize(("files", "state", "reason"), [
    ({"skills/good/SKILL.md": PLUGIN["skills/good/SKILL.md"], "skills/good/references/g.md": "# G\n"}, "met", None),
    ({"skills/bad/SKILL.md": PLUGIN["skills/bad/SKILL.md"]}, "unmet", None),
    ({"README.md": "# No skills\n"}, "not_measured", "no_skill_files"),
])
def test_the_condition_reads_met_unmet_or_not_measured(tmp_path: Path, files: dict[str, str], state: str,
                                                       reason: str | None) -> None:
    repo = _write(tmp_path / "r", {".claude-plugin/plugin.json": '{"name": "p"}\n', **files})
    cond = _condition(lt.level_result(lt.default_model(), {"skill_disclosure": scan_skill_disclosure(repo)}))
    assert cond["state"] == state and cond.get("reason") == reason
    assert cond["grade"] == "measured"  # it reads the files' structure at the commit: counted


def test_it_gates_no_step() -> None:
    assert not [c for c in lt.gate_conditions(lt.default_model()) if c.startswith("skill-disclosure.")]


def test_the_why_is_the_approved_text_with_its_source() -> None:
    manifest = cm.core_manifest()
    cond = next(e for e in manifest["entries"] if e.get("key") == f"{CID}:skill_disclosure.files_breaking")
    assert (cond["why"], cond["why_source"]) == (WHY, WHY_SOURCE)  # type: ignore[typeddict-item]
    collector = next(c for c in cm.collectors(manifest) if c["id"] == "core.skill_disclosure")
    assert collector.get("whys", {}).get("skill_disclosure") == WHY



# --- the advice (#1845) ----------------------------------------------------------------

# The four points of progressive disclosure, as the advice words them: a router, references
# linked straight from SKILL.md, a before-and-after check run several times, and the target.
# The manifest fix (at most 300 characters) carries the short form; the next-step guidance
# carries every term.
# Both also keep the fixes for the other breaks the scan flags: a name, the description limit
# and a reference link to a file that exists.
FIX_TERMS = ("fix the rule", "a name", "1024 characters", "files that exist", "router",
             "the reference each step reads", "one level deep", "several times", "500 lines", "5,000 tokens")
ADVICE_TERMS = (
    "router", "steps", "decisions", "triggers", "refusals", "at each step the reference to read",
    "data, tables, examples and long detail", "references/", "one level deep", "contents list",
    "several times", "not once", "500 lines", "5,000 tokens", "fix the rule", "a name",
    "1024 characters", "a file that exists",
)


def test_the_advice_for_a_skill_over_the_limit_states_progressive_disclosure(tmp_path: Path) -> None:
    long_body = "".join(f"Step {n}.\n" for n in range(501))
    repo = _write(tmp_path / "r", {".claude-plugin/plugin.json": '{"name": "p"}\n',
                                   "skills/big/SKILL.md": f"---\nname: big\ndescription: Big.\n---\n{long_body}"})
    block = scan_skill_disclosure(repo)
    assert block["files"][0]["breaks"] == ["body_lines"]
    assert _condition(lt.level_result(lt.default_model(), {"skill_disclosure": block}))["state"] == "unmet"
    fix = condition_fixes(cm.core_manifest())[f"{CID}:skill_disclosure.files_breaking"]
    words = guidance("skill_disclosure.files_breaking", "eq", 0)
    assert words is not None
    for advice, terms in ((fix, FIX_TERMS), (words["change"] + " " + words["done_when"], ADVICE_TERMS)):
        plain = advice.replace("`", "").lower()
        assert [t for t in terms if t.lower() not in plain] == [], advice
        # The router and the repeated check are for a body over the limit, not every break.
        assert "for a body over" in plain.split("router")[0], advice


# --- per skill unit --------------------------------------------------------------------


def test_each_skill_unit_reads_its_own_skill_and_other_kinds_inherit(tmp_path: Path) -> None:
    block = _read(_write(tmp_path / "plugin", PLUGIN))
    units = {u["path"]: u for u in block["units"]}
    assert units["skills/good"]["kind"] == units["skills/bad"]["kind"] == "skill"
    good = units["skills/good"]["blocks"]["skill_disclosure"]
    bad = units["skills/bad"]["blocks"]["skill_disclosure"]
    assert (good["files_considered"], good["files_breaking"]) == (1, 0)
    assert (bad["files_considered"], bad["files_breaking"]) == (1, 1)
    origin = {u: next(c["origin"] for c in units[u]["conditions"] if c["id"] == CID) for u in units}
    assert origin["skills/good"] == origin["skills/bad"] == "unit"
    assert "skill_disclosure" not in units["agents"]["blocks"] and origin["agents"] == "inherited"


def test_a_root_skill_owns_only_the_files_outside_its_member_skills() -> None:
    # A repository that is itself a skill, holding member skills: the root unit reads its own
    # files, not skills/bad's breaks, which are that unit's.
    block: Any = {"available": True, "files": [
        {"path": "SKILL.md", "breaks": []},
        {"path": "skills/bad/SKILL.md", "breaks": ["description_missing"]},
    ], "files_considered": 2, "files_breaking": 1}
    members = ["skills/bad"]
    assert ur._root_owns("skill_disclosure", block, members) is False
    own = ur._root_without("skill_disclosure", block, members, None)
    assert own is not None and [f["path"] for f in own["files"]] == ["SKILL.md"]
    assert (own["files_considered"], own["files_breaking"]) == (1, 0)
    assert ur._root_owns("skill_disclosure", block, []) is True  # no member: all its own
    assert ur._root_owns("skill_disclosure", {"available": True, "files": [{"path": "SKILL.md"}]}, members)


def test_only_skill_units_own_the_block() -> None:
    kinds = ur.unit_kinds(cm.core_manifest())
    assert kinds == {"skill_disclosure": frozenset({"skill"}), "skill_script_tests": frozenset({"skill"}),
                     "skill_personal_data": frozenset({"skill"})}
    assert set(cm.UNIT_KINDS) == set(KINDS)  # the manifest's list is the units block's
    assert ur._kind_blocks(["skill_disclosure", "structure"], kinds, "package") == ["structure"]
    assert ur._kind_blocks(["skill_disclosure", "structure"], kinds, "skill") == ["skill_disclosure", "structure"]


@pytest.mark.parametrize("value", [["plugin"], [], "skill"])
def test_a_bad_unit_kinds_fails_the_manifest(value: Any) -> None:
    edited: Any = copy.deepcopy(cm.core_manifest())
    next(e for e in edited["entries"] if e["id"] == "core.skill_disclosure")["unit_kinds"] = value
    errors = cm.validate_manifest(edited)
    assert errors and all("unit_kinds" in e["path"] for e in errors)
