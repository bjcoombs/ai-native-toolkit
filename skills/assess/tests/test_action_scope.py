"""Each action's root or unit scope, and the CODEOWNERS owner the filed item goes to (lib/report/action_scope.py, #1648)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import assess_actions_render as render
from assess_finalize import finalize_run
from lib.docs.ownership_parser import codeowners_owners
from lib.report.action_scope import action_owners, action_scope
from lib.report.blocker_actions import build_blocker_actions
from test_assess_finalize import _seed_log_md
from test_blocker_actions import CI_FIX, PRESCRIBED, _no_ci_test_step

CODEOWNERS = ".github/workflows/ @acme/platform\n/plugins/billing/ @acme/billing\n/plugins/search/ @acme/search\n"
FILE_ACTION = {"rank": 2, "action": "Fix or delete the doc.", "files": ["plugins/billing/src/pay.py"],
               "finding": "lying_map", "done_when": "`pytest` passes", "scope_fence": "That file only"}


def _monorepo(tmp_path: Path, codeowners: str | None = CODEOWNERS) -> Path:
    """Two plugins, one shared CI workflow, and a CODEOWNERS file when given; not a git checkout."""
    for rel in (".github/workflows/ci.yml", "plugins/billing/src/pay.py", "plugins/search/src/find.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x\n", encoding="utf-8")
    if codeowners is not None:
        (tmp_path / ".github" / "CODEOWNERS").write_text(codeowners, encoding="utf-8")
    return tmp_path


def _finalize(repo: Path, *rest: dict[str, Any]) -> dict[int, dict[str, Any]]:
    assess = repo / ".assess"
    assess.mkdir(exist_ok=True)
    level = _no_ci_test_step()
    ctx = {"run_id": "r1", "level": level, "blocker_actions": build_blocker_actions(level),
           "prescribed_actions": PRESCRIBED}
    (assess / "run-context.json").write_text(json.dumps(ctx), encoding="utf-8")
    blocker = {"rank": 1, "action": CI_FIX, "condition": "layer-5-ci.1", "done_when": "`x` passes",
               "scope_fence": "CI only", "scope": "unit"}  # a written scope is never read
    _seed_log_md(assess)
    (assess / "finalize-input.json").write_text(
        json.dumps({"run_id": "r1", "top_action": "Add CI", "actions": [blocker, *rest]}), encoding="utf-8")
    finalize_run(assess_dir=assess)
    written = json.loads((assess / "actions.json").read_text(encoding="utf-8"))["actions"]
    return {a["rank"]: a for a in written}


def _items(repo: Path, capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    capsys.readouterr()
    assert render.main([str(repo), "items"]) == 0
    return json.loads(capsys.readouterr().out)


def test_the_blocker_goes_to_the_ci_owner_and_a_unit_file_finding_to_its_units_owner(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _monorepo(tmp_path)
    written = _finalize(repo, FILE_ACTION)
    assert [written[1]["scope"], written[2]["scope"]] == ["root", "unit"]
    blocker, finding = _items(repo, capsys)
    assert blocker["owners"] == ["@acme/platform"]
    assert "- Owner (CODEOWNERS): @acme/platform\n" in blocker["body"]
    assert finding["owners"] == ["@acme/billing"]
    assert "- Owner (CODEOWNERS): @acme/billing\n" in finding["body"]


@pytest.mark.parametrize("codeowners", [None, "", "/docs/ @acme/docs\n", "* someone@example.com\n"])
def test_without_a_codeowners_entry_the_items_are_as_before(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], codeowners: str | None,
) -> None:
    repo = _monorepo(tmp_path, codeowners)
    written = _finalize(repo, FILE_ACTION)
    items = _items(repo, capsys)
    entries = [{k: v for k, v in written[n].items() if k != "scope"} for n in (1, 2)]
    assert items == render.render_items(entries, model=render.model_version(repo / ".assess"))  # no owners key and no Owner line
    assert all("owners" not in i and "Owner" not in i["body"] for i in items)


def test_a_sub_item_goes_where_its_parent_goes_and_the_plan_keeps_the_owners(
    tmp_path: Path, capsys: pytest.CaptureFixture[str],
) -> None:
    repo = _monorepo(tmp_path)
    _finalize(repo, {**FILE_ACTION, "sub_items": [{"label": "a", "action": "Add a test.", "done_when": "`x` passes"}]})
    existing = tmp_path / "existing.json"
    existing.write_text("[]", encoding="utf-8")
    capsys.readouterr()
    assert render.main([str(repo), "plan", "--existing", str(existing)]) == 0
    planned = json.loads(capsys.readouterr().out)
    assert [i["owners"] for i in planned] == [["@acme/platform"], ["@acme/billing"], ["@acme/billing"]]


@pytest.mark.parametrize(("entry", "scope"), [
    ({"blocker_gate": "ci_runs_tests", "files": ["src/a.py"]}, "root"),
    ({"action": "Add a test job."}, "root"),  # names no file: a repository-wide practice
    ({"finding": "lying_map"}, "root"),
    ({"finding": "lying_map", "files": ["plugins/billing/a.py"]}, "unit"),
    ({"finding": "lying_map", "path": "plugins/billing/a.py", "condition": "layer-5-ci.1"}, "unit"),
    ({"finding": "accretion_ratchet", "files": ["./.github/workflows/ci.yml", ".gitlab-ci.yml"]}, "root"),
    ({"condition": "layer-6-coverage.1", "files": ["plugins/billing/a.py"]}, "root"),  # a practice, not the file
    ({"action": "Generate a  coverage report.", "files": ["plugins/billing/a.py"]}, "root"),  # a gap action
    ({"condition": "layer-5-ci.1", "files": ["src/m0.py"]}, "unit"),  # a prescribed path: a file finding
    ({"action": "Pin the behaviour.", "files": ["plugins/billing/a.py"]}, "unit"),
])
def test_scope_rules(entry: dict[str, Any], scope: str) -> None:
    ctx = {"gap_actions": [{"action": "Generate a coverage report."}], "prescribed_actions": PRESCRIBED}
    assert action_scope(entry, ctx) == scope


def test_root_owners_are_those_of_most_shared_ci_files_and_all_of_a_tie(tmp_path: Path) -> None:
    repo = _monorepo(tmp_path, ".github/workflows/ @acme/platform\n.github/workflows/billing.yml @acme/billing\n")
    (repo / ".github/workflows/billing.yml").write_text("x\n", encoding="utf-8")
    assert action_owners({"scope": "root"}, repo) == ["@acme/billing", "@acme/platform"]  # one file each
    (repo / ".github/workflows/lint.yml").write_text("x\n", encoding="utf-8")
    assert action_owners({"scope": "root"}, repo) == ["@acme/platform"]


@pytest.mark.parametrize("unowned", [["ci.yml", "lint.yml"], ["ci.yml", "lint.yml", "docs.yml"]])
def test_unowned_shared_ci_files_vote_so_product_workflows_do_not_draw_a_root_item(
    tmp_path: Path, unowned: list[str],
) -> None:
    repo = _monorepo(tmp_path, ".github/workflows/billing.yml @acme/billing\n.github/workflows/search.yml @acme/search\n")
    for name in [*unowned, "billing.yml", "search.yml"]:
        (repo / ".github/workflows" / name).write_text("x\n", encoding="utf-8")
    assert action_owners({"scope": "root"}, repo) == []  # unowned files tie or lead


def test_one_owner_set_written_in_two_orders_counts_once(tmp_path: Path) -> None:
    repo = _monorepo(tmp_path, ".github/workflows/ci.yml @a @b\n.github/workflows/lint.yml @b @a\n"
                               ".github/workflows/billing.yml @acme/billing\n")
    for name in ("lint.yml", "billing.yml"):
        (repo / ".github/workflows" / name).write_text("x\n", encoding="utf-8")
    assert action_owners({"scope": "root"}, repo) == ["@a", "@b"]


def test_one_ci_file_spelled_two_ways_is_still_a_root_action() -> None:
    files = [".github/workflows/ci.yml", "./.github/workflows/ci.yml"]
    assert action_scope({"finding": "lying_map", "files": files}, {}) == "root"


def test_owners_of_a_unit_action_and_the_cases_that_name_none(tmp_path: Path) -> None:
    repo = _monorepo(tmp_path)
    both = {"scope": "unit", "files": ["plugins/search/src/find.py", "plugins/billing/src/pay.py"]}
    assert action_owners(both, repo) == ["@acme/billing", "@acme/search"]
    assert action_owners({"scope": "unit", "files": ["README.md"]}, repo) == []
    assert action_owners({"files": ["plugins/billing/src/pay.py"]}, repo) == []  # written before #1648
    (repo / ".github/workflows/ci.yml").unlink()
    assert action_owners({"scope": "root"}, repo) == []  # no shared CI file to own


def test_codeowners_owners_reads_the_last_matching_line_and_gitlab_sections() -> None:
    assert codeowners_owners("* @a\n/src/ @b  # comment\n", "src/x.py") == ["@b"]
    assert codeowners_owners("* @a\n/src/\n", "src/x.py") == []  # a later ownerless line takes it back
    sections = "* @all\n\n[Docs] @docs\n*.md\n\n^[Optional] @maybe\n*.md\n\n[CI][2] @ci\n.github/\n!.github/x.md\n"
    assert codeowners_owners(sections, "a.md") == ["@all", "@docs", "@maybe"]  # approval is optional, ownership is not
    assert codeowners_owners(sections, ".github/ci.yml") == ["@all", "@ci"]
    assert codeowners_owners(sections, ".github/x.md") == ["@all", "@docs", "@maybe"]


def test_codeowners_owners_merges_same_named_sections_and_keeps_an_exclusion() -> None:
    merged = "[Docs] @a\n*.md\n[CI]\n.github/ @ci\n[DOCS] @b\n/a.md\n"
    assert codeowners_owners(merged, "a.md") == ["@b"]  # one section: the later line wins
    assert codeowners_owners(merged, "z.md") == ["@a"]  # each line keeps its own header's default
    excluded = "[Docs] @a\n*.md\n!a.md\n/a.md @c\n[docs]\na.md @d\n"
    assert codeowners_owners(excluded, "a.md") == []  # no later line of the section brings it back
