"""Tests for #1819: a ``make`` or ``just`` CI step is judged on the recipe it runs.

``lib.ci.ci_target_tests.target_tests`` reads the committed Makefile or justfile as text
(nothing is executed) and classifies each recipe line with ``ci_test_command.test_verdict``;
``ci_checks.enforced_test_runs`` takes the reading through ``lib.ci.ci_lines``.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from lib.ci.ci_checks import CiChecksBlock, scan_ci_checks
from lib.ci.ci_target_tests import target_reading, target_tests
from lib.ci.ci_test_command import test_verdict as verdict
from lib.ci.ci_workdirs import step_workdirs, workflow_workdirs

_LINT_AND_TEST = "check: lint test\n\nlint:\n\truff check .\n\ntest:\n\tpytest -q\n"
_LINT_ONLY = "check: lint types\n\nlint:\n\t@ruff check .\n\ntypes:\n\tmypy src\n"


def _write(tmp_path: Path, files: dict[str, str]) -> Path:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    for rel, text in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "-A"], check=True)
    return tmp_path


def _workflow(*steps: str) -> dict[str, str]:
    body = "".join(f"      - {step}\n" for step in steps)
    return {".github/workflows/ci.yml":
            f"on: [pull_request]\njobs:\n  ci:\n    runs-on: ubuntu-latest\n    steps:\n{body}"}


def _scan(tmp_path: Path, files: dict[str, str], *steps: str) -> CiChecksBlock:
    return scan_ci_checks(_write(tmp_path, {**_workflow(*steps), **files}))


def _read(files: dict[str, str]):  # type: ignore[no-untyped-def]
    def read(rel: str) -> str | None:
        return files.get(rel)
    return read


def _target(text: str, files: dict[str, str], cwd: str = "") -> bool | None:
    return target_tests(text, _read(files), frozenset(files), cwd)


# The three success criteria of #1819, through the whole scan.
def test_make_check_that_runs_pytest_holds_the_gate(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": _LINT_AND_TEST}, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (True, "enforced_test")


def test_make_check_that_only_lints_does_not(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": _LINT_ONLY}, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (False, "no_test_command")


def test_make_check_that_cannot_be_followed_is_not_measured(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": "check:\n\t$(TOOL) run\n"}, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (None, "check_target")


def test_make_check_with_no_makefile_is_not_measured(tmp_path: Path) -> None:
    block = _scan(tmp_path, {}, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (None, "check_target")


def test_a_masked_followed_target_is_not_enforced(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": _LINT_AND_TEST}, "run: make check || true")
    assert block["enforced_test_runs"] is False


def test_a_followed_test_target_that_only_lints_reads_false(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": "test:\n\truff check .\n"}, "run: make test")
    assert block["enforced_test_runs"] is False


def test_a_test_target_whose_recipe_is_unread_keeps_its_name(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": "test:\n\t$(RUNNER) unit\n"}, "run: make test")
    assert block["enforced_test_runs"] is True


def test_a_one_word_script_path_is_not_measured(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"scripts/ci": "#!/bin/sh\nruff check .\n"}, "run: scripts/ci")
    assert (block["enforced_test_runs"], block["test_basis"]) == (None, "check_target")


@pytest.mark.parametrize(("makefile", "expected"), [
    (_LINT_AND_TEST, True),
    (_LINT_ONLY, False),
    # prerequisites run first, each once; a file prerequisite with no rule is not a target
    ("check: src/app.py lint\n\tpytest\nlint:\n\truff check .\n", True),
    # a variable the Makefile sets, a ?= default and a += append
    ("PYTHON ?= python3\nPYTEST := $(PYTHON) -m pytest\ncheck:\n\t$(PYTEST) tests\n", True),
    ("ARGS = -q\nARGS += -x\ncheck:\n\tpytest $(ARGS)\n", True),
    ("check:\n\t$(PYTEST) tests\n", None),          # a program the Makefile does not set
    ("check:\n\tpytest $(PYTEST_ARGS)\n", True),    # an unset argument still runs pytest
    ("check:\n\t$(shell echo pytest)\n", None),
    # make stops at a failing line; a later line does not hide it
    ("check:\n\tpytest\n\techo done\n", True),
    ("check:\n\tcd tests && pytest\n", True),
    ("check:\n\t-pytest\n", None),                 # - ignores the failure
    ("check:\n\tpytest || true\n", None),
    ("check:\n\tpytest; echo done\n", None),
    ("check:\n\t(pytest)\n", None),
    ("check:\n\tpytest &\n", None),
    ("check:\n\texec pytest\n", None),
    ("check:\n\t-ruff check .\n", False),
    ("check:\n\tfor d in a b; do pytest $$d; done\n", None),
    ("check:\n\tif [ -n \"$$CI\" ]; then pytest; fi\n", None),
    ("check: ; pytest\n", True),                    # an inline recipe
    ("check:\n\t@echo linting\n\truff check . \\\n\t  --fix\n", False),
    # recursion: the same Makefile, and another directory's
    ("check:\n\t$(MAKE) lint test\nlint:\n\truff check .\ntest:\n\tpytest\n", True),
    ("check:\n\t$(MAKE) lint\nlint:\n\truff check .\n", False),
    ("check:\n\t$(MAKE) loop\nloop:\n\t$(MAKE) check\n", None),
    # what the reader does not model leaves the target unread
    (".ONESHELL:\ncheck:\n\tpytest\n", None),
    (".IGNORE:\ncheck:\n\tpytest\n", None),
    ("SHELL := pwsh\ncheck:\n\tpytest\n", None),
    ("MAKEFLAGS += -i\ncheck:\n\tpytest\n", None),
    (".RECIPEPREFIX = >\ncheck:\n> pytest\n", None),
    ("ifdef CI\ncheck:\n\tpytest\nendif\n", None),
    ("check:\nifdef CI\n\tpytest\nendif\n", None),
    ("check: test-unit\n%-unit:\n\tpytest\n", None),   # a pattern rule builds the prerequisite
    ("other:\n\tpytest\n", None),                   # no rule for the target asked for
    ("include missing.mk\ncheck:\n\truff check .\n", None),
    ("include $(CONF)\ncheck:\n\truff check .\n", None),
    ("-include missing.mk\ncheck:\n\truff check .\n", False),
    ("check: VERBOSE = 1\ncheck:\n\truff check .\n", False),
    ("RUNNER = $(PY) -m pytest\ncheck: RUNNER = ruff\ncheck:\n\t$(RUNNER)\n", None),
])
def test_make_targets(makefile: str, expected: bool | None) -> None:
    assert _target("make check", {"Makefile": makefile}) is expected


def test_an_included_makefile_is_read() -> None:
    files = {"Makefile": "include mk/test.mk\ncheck: test\n", "mk/test.mk": "test:\n\tpytest\n"}
    assert _target("make check", files) is True


def test_the_default_goal() -> None:
    assert _target("make", {"Makefile": "all: test\ntest:\n\tpytest\n"}) is True
    assert _target("make", {"Makefile": ".DEFAULT_GOAL := lint\ntest:\n\tpytest\nlint:\n\truff check .\n"}) is False


@pytest.mark.parametrize("text", ["make -n check", "make -i check", "make -q check", "make --help"])
def test_a_make_run_that_runs_nothing_or_ignores_failure_is_not_followed(text: str) -> None:
    assert _target(text, {"Makefile": _LINT_AND_TEST}) is None


def test_several_targets_combine() -> None:
    assert _target("make lint test", {"Makefile": _LINT_AND_TEST}) is True
    assert _target("make lint", {"Makefile": _LINT_AND_TEST}) is False


def test_make_options_pick_the_makefile() -> None:
    files = {"sub/Makefile": _LINT_AND_TEST, "ci.mk": _LINT_ONLY}
    assert _target("make -C sub check", files) is True
    assert _target("make -f ci.mk check", files) is False
    assert _target("make check", files, cwd="sub") is True
    assert _target("make -C sub check", {"sub/Makefile": _LINT_AND_TEST, "lib/Makefile": "x:\n"},
                   cwd="lib") is None   # lib/sub/Makefile is not tracked


def test_another_directory_makefile_through_a_recipe() -> None:
    files = {"Makefile": "check:\n\t$(MAKE) -C svc test\n", "svc/Makefile": "test:\n\truff check .\n"}
    assert _target("make check", files) is False


def test_a_working_directory_the_line_does_not_show_must_agree() -> None:
    """``working-directory:`` sits on another line, so every Makefile the step may use is read."""
    agree = {"Makefile": _LINT_AND_TEST, "svc/Makefile": _LINT_AND_TEST}
    differ = {"Makefile": _LINT_AND_TEST, "examples/Makefile": _LINT_ONLY}
    assert _target("make check", agree) is True
    assert _target("make check", differ) is None


@pytest.mark.parametrize(("justfile", "expected"), [
    ("check: lint test\n\nlint:\n  ruff check .\n\ntest:\n  pytest\n", True),
    ("check: lint\n\nlint:\n  ruff check .\n  mypy src\n", False),
    ("check:\n  @just test\n\ntest:\n  pytest\n", True),
    ("check: && test\n  ruff check .\n\ntest:\n  pytest\n", True),   # a subsequent dependency
    ("alias c := check\n\ncheck:\n  pytest\n", True),
    ('python := "python3"\n\ncheck:\n  {{python}} -m pytest\n', True),
    ("check:\n  {{runner}} unit\n", None),
    ("check:\n  -pytest\n", None),
    ("check:\n  #!/usr/bin/env bash\n  set -e\n  pytest\n", None),   # a shebang recipe
    ("set shell := [\"pwsh\", \"-c\"]\n\ncheck:\n  pytest\n", None),
    ("set shell := [\"bash\", \"-uc\"]\n\ncheck:\n  pytest\n", True),
    ("[linux]\ncheck:\n  pytest\n", None),
    ("[private]\ncheck:\n  pytest\n", True),
    ("check: (test \"unit\")\n\ntest kind:\n  pytest -m {{kind}}\n", None),
    ("import 'missing.just'\n\ncheck:\n  ruff check .\n", None),
    ("other:\n  pytest\n", None),
])
def test_just_recipes(justfile: str, expected: bool | None) -> None:
    assert _target("just check", {"justfile": justfile}) is expected


def test_a_just_recipe_takes_its_arguments() -> None:
    files = {"justfile": "lint target='.':\n  ruff check {{target}}\n\ntest:\n  pytest\n"}
    assert _target("just lint src", files) is False
    assert _target("just lint test", files) is False   # test is lint's argument
    assert _target("just test", files) is True
    assert _target("just", files) is False   # the first recipe


def test_just_reads_the_case_insensitive_file_names() -> None:
    assert _target("just check", {"Justfile": "check:\n  pytest\n"}) is True
    assert _target("just check", {".justfile": "check:\n  pytest\n"}) is True


def test_a_followed_just_check_holds_the_gate(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"justfile": "check:\n  ruff check .\n  pytest\n"}, "run: just check")
    assert block["enforced_test_runs"] is True


def test_followed_files_are_text_never_run(tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    makefile = f"check:\n\ttouch {marker}\n\tpytest\n"
    block = _scan(tmp_path, {"Makefile": makefile}, "run: make check")
    assert block["enforced_test_runs"] is True
    assert not marker.exists()


# Review of #1811 (#1819 comments): PowerShell is not read, and jest --init runs no test.
@pytest.mark.parametrize("text", [
    "pwsh -c Invoke-Pester", "powershell -Command Invoke-Pester -CI", "pwsh -File ./build.ps1",
    "./build.ps1 -Task Test", "pwsh.exe -c Invoke-Pester", "scripts/ci", "scripts/ci.py",
])
def test_an_unread_shell_or_script_is_null(text: str) -> None:
    assert verdict(text) is None


@pytest.mark.parametrize("text", ["jest --init", "npx jest --init", "pnpm exec jest --init"])
def test_jest_init_runs_no_test(text: str) -> None:
    assert verdict(text) is False


@pytest.mark.parametrize("text", ["pwsh -Command Invoke-Pester", "powershell.exe -File build.ps1"])
def test_powershell_reads_null_in_every_form(text: str) -> None:
    assert verdict(text) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("scripts/run_tests.py", True), ("scripts/test.ps1", True), ("ci/test.sh", True),
    ("scripts/lint.py", False), ("scripts/ci.py", None),
])
def test_a_script_path_with_a_suffix_reads_by_its_name(text: str, expected: bool | None) -> None:
    assert verdict(text) is expected


# Review of #1832: what make may skip or the reader cannot name is never a definite reading.
@pytest.mark.parametrize(("files", "expected"), [
    ({"Makefile": "check: test\ntest:\n\tpytest\n", "test/test_a.py": ""}, None),
    ({"Makefile": ".PHONY: check test\ncheck: test\ntest:\n\tpytest\n", "test/test_a.py": ""}, True),
    ({"Makefile": ".PHONY: $(T)\ncheck:\n\tpytest\n", "check": ""}, None),
    ({"Makefile": ".PHONY: check\ncheck:\n\tpytest\n", "check": ""}, True),
    ({"Makefile": "TESTS = test-unit\ncheck: lint $(TESTS)\nlint:\n\truff check .\n$(TESTS):\n\tpytest\n"}, None),
    ({"Makefile": "check: lint unit\nlint:\n\truff check .\n$(eval $(call rule,unit))\n"}, None),
    ({"Makefile": "check:\n\t$$PYTEST tests\n"}, None),
    ({"Makefile": "MAKEFLAGS += -ik\ncheck:\n\tpytest\n"}, None),
    ({"justfile": "check:\n  $PYTEST tests\n"}, None),
])
def test_review_cases(files: dict[str, str], expected: bool | None) -> None:
    command = "just check" if "justfile" in files else "make check"
    assert _target(command, files) is expected


# Review of #1832, second round: make runs the last recipe of a redefined rule, and a
# variable-named first rule is the default goal.
def test_a_redefined_rule_runs_its_last_recipe() -> None:
    files = {"Makefile": "include common.mk\ntest:\n\techo local\n", "common.mk": "test: lint\n\tpytest\nlint:\n\truff check .\n"}
    assert _target("make test", files) is False
    double = {"Makefile": "test::\n\tpytest\ntest::\n\techo local\n"}
    assert _target("make test", double) is True
    prereqs = {"Makefile": "check: unit\ncheck:\n\truff check .\nunit:\n\tpytest\n"}
    assert _target("make check", prereqs) is True


def test_a_variable_named_first_rule_leaves_the_default_unread() -> None:
    files = {"Makefile": "BIN = app\n$(BIN): main.go\n\tgo build\ntest:\n\tpytest\n"}
    assert _target("make", files) is None


def test_a_just_parameter_shadows_a_variable() -> None:
    files = {"justfile": "cmd := 'pytest'\n\ntest cmd:\n  {{cmd}} tests\n"}
    assert _target("just test x", files) is None


@pytest.mark.parametrize(("text", "expected"), [
    ("dune runtest", True), ("dune test", True), ("dune build @runtest", True), ("dune build", False),
    ("dune fmt", False), ("dune exec ./main.exe", None), ("dune runtest --build-info", False)])
def test_dune_is_classified(text: str, expected: bool | None) -> None:
    assert verdict(text) is expected


# Review of #1832, third round: a candidate that may supply the target stays in the reading.
@pytest.mark.parametrize("root", ["%:\n\t@echo skip $@\n", "T := test\n$(T):\n\techo nothing\n"])
def test_a_candidate_with_a_pattern_or_unnamed_rule_is_kept(root: str) -> None:
    files = {"Makefile": root, "sub/Makefile": ".PHONY: test\ntest:\n\tpytest\n"}
    assert _target("make test", files) is None


# Review of #1832, fourth round: readings that could credit tests make would not run.
def test_cd_on_the_ci_line_picks_the_makefile(tmp_path: Path) -> None:
    files = {"Makefile": "check:\n\tpytest\n", "svc/Makefile": _LINT_ONLY}
    assert _scan(tmp_path, files, "run: cd svc && make check")["enforced_test_runs"] is False


def test_an_unsettled_cd_is_not_followed(tmp_path: Path) -> None:
    files = {"Makefile": "check:\n\tpytest\n"}
    block = _scan(tmp_path, files, 'run: cd "$WORKDIR" && make check')
    assert block["enforced_test_runs"] is None


def test_cd_in_a_recipe_picks_the_nested_makefile() -> None:
    files = {"Makefile": "check:\n\tcd svc && $(MAKE) test\ntest:\n\tpytest\n", "svc/Makefile": "test:\n\truff check .\n"}
    assert _target("make check", files) is False


def test_make_f_keeps_the_invocation_directory() -> None:
    files = {"ci/wrapper.mk": "check:\n\t$(MAKE) test\n", "Makefile": "test:\n\truff check .\n",
             "ci/Makefile": "test:\n\tpytest\n"}
    assert _target("make -f ci/wrapper.mk check", files) is False


def test_simple_expansion_and_prerequisites_take_the_value_set_so_far() -> None:
    simple = "RUNNER = ruff check\nCMD := $(RUNNER)\nRUNNER = pytest\ncheck:\n\t$(CMD) .\n"
    assert _target("make check", {"Makefile": simple}) is False
    prereq = "DEP = lint\ncheck: $(DEP)\nDEP = unit\nlint:\n\truff check .\nunit:\n\tpytest\n"
    assert _target("make check", {"Makefile": prereq}) is False


def test_an_include_the_reader_returns_empty_is_unread() -> None:
    files = {"Makefile": "include mk/ignore.mk\ncheck:\n\tpytest\n", "mk/ignore.mk": ""}
    assert _target("make check", files) is None


def test_just_nested_imports_and_duplicates() -> None:
    nested = {"justfile": "import 'mk/entry.just'\n", "mk/entry.just": "import 'common.just'\n",
              "mk/common.just": "check:\n  ruff check .\n", "common.just": "check:\n  pytest\n"}
    assert _target("just check", nested) is False
    duplicate = {"justfile": "set allow-duplicate-recipes\n\ncheck:\n  pytest\n\ncheck:\n  ruff check .\n"}
    assert _target("just check", duplicate) is False


def test_a_shared_prerequisite_graph_is_read_once_per_target() -> None:
    lines = ["check: a0 b0"]
    for i in range(30):
        lines += [f"a{i}: a{i + 1} b{i + 1}", f"b{i}: a{i + 1} b{i + 1}"]
    lines += ["a30:\n\truff check .", "b30:\n\truff check ."]
    assert _target("make check", {"Makefile": "\n".join(lines) + "\n"}) is False


# Review of #1832, fifth round: prefixes after expansion, and options whose targets make skips.
@pytest.mark.parametrize(("makefile", "expected"), [
    ("Q = @\ncheck:\n\t$(Q)go test ./...\n", True),
    ("Q = @\ncheck:\n\t$(Q)pytest\n", True),
    ("IGNORE = -\ncheck:\n\t$(IGNORE) pytest\n", None),   # - after expansion ignores the failure
    ("MAKEFLAGS += -n\ncheck:\n\tpytest\n", None),
    ("MAKEFLAGS += --dry-run\ncheck:\n\tpytest\n", None),
    ("MAKEFLAGS += --no-print-directory -rR\ncheck:\n\tpytest\n", True),
])
def test_prefixes_and_makeflags(makefile: str, expected: bool | None) -> None:
    assert _target("make check", {"Makefile": makefile}) is expected


@pytest.mark.parametrize("text", [
    "make -o lint check", "make --old-file=lint check", "make --assume-old lint check", "make -W lint check",
    "make --dry check", "make --just-p check", "make --quest check", "make --ignore check", "make --env check",
])
def test_options_whose_targets_make_skips_are_not_followed(text: str) -> None:
    files = {"Makefile": "check: lint\n\truff check .\nlint:\n\tpytest\n"}
    assert _target(text, files) is None


@pytest.mark.parametrize("text", ["make -j4 check", "make -j 4 check", "make -k check", "make -s check",
                                  "make --no-print-directory check", "make -l2.5 check"])
def test_options_that_keep_the_reading(text: str) -> None:
    assert _target(text, {"Makefile": _LINT_AND_TEST}) is True


# Review of #1832, sixth round: just's ignore-errors and an environment set before the runner.
def test_just_ignore_errors_is_unread() -> None:
    assert _target("just test", {"justfile": "set ignore-errors\n\ntest:\n  pytest\n"}) is None
    assert _target("just test", {"justfile": "set ignore-errors := true\n\ntest:\n  pytest\n"}) is None


@pytest.mark.parametrize("text", ["MAKEFLAGS=-n make test", "PYTEST=echo make test", "CI=1 just test"])
def test_an_environment_before_the_runner_is_not_followed(text: str) -> None:
    files = {"Makefile": "PYTEST ?= pytest\ntest:\n\t$(PYTEST)\n", "justfile": "test:\n  pytest\n"}
    assert _target(text, files) is None


def test_an_environment_before_a_nested_run_is_not_followed() -> None:
    files = {"Makefile": "check:\n\tMAKEFLAGS=-n $(MAKE) test\ntest:\n\tpytest\n"}
    assert _target("make check", files) is None


def test_makeflags_print_directory_keeps_the_reading() -> None:
    assert _target("make check", {"Makefile": "MAKEFLAGS += --print-directory\ncheck:\n\tpytest\n"}) is True


# Review of #1832, seventh round: just's working directory and a recipe's missing script.
@pytest.mark.parametrize("justfile", [
    "set working-directory := 'sub'\n\ncheck:\n  make test\n", "[no-cd]\ncheck:\n  make test\n"])
def test_a_just_working_directory_is_unread(justfile: str) -> None:
    files = {"justfile": justfile, "Makefile": "test:\n\tpytest\n", "sub/Makefile": "test:\n\techo no\n"}
    assert _target("just check", files) is None


def test_a_recipe_script_the_tree_does_not_hold_is_unread() -> None:
    assert _target("make check", {"Makefile": "check:\n\t./scripts/run_tests.sh\n"}) is None
    files = {"Makefile": "check:\n\t./scripts/run_tests.sh\n", "scripts/run_tests.sh": "pytest\n"}
    assert _target("make check", files) is True


# Review of #1832, eighth round.
@pytest.mark.parametrize(("command", "expected"), [("make lint", None), ("make test", True)])
def test_each_target_of_a_rule_expands_its_own_name(command: str, expected: bool | None) -> None:
    for order in ("test lint", "lint test"):
        files = {"Makefile": f"{order}:\n\t./scripts/$@.sh\n", "scripts/test.sh": "pytest\n", "scripts/lint.sh": "ruff\n"}
        assert _target(command, files) is (False if command == "make lint" else expected)


@pytest.mark.parametrize(("text", "makefile"), [
    ("make check", "FLAGS = -n\nMAKEFLAGS += $(FLAGS)\ncheck:\n\tpytest\n"),
    ("make check", "MAKEFLAGS += $(EXTRA)\ncheck:\n\tpytest\n"),
    ("make MAKEFLAGS=-i check", "check:\n\tpytest\n"),
    ("make SHELL=/bin/true check", "check:\n\tpytest\n"),
    ("make -f a.mk -f Makefile check", "check:\n\tpytest\n"),
    ("make outer", "outer:\n\tmake check; cd svc && make check\ncheck:\n\tpytest\n"),
])
def test_runs_make_reads_differently_are_unread(text: str, makefile: str) -> None:
    files = {"Makefile": makefile, "a.mk": ".IGNORE:\n", "svc/Makefile": "check:\n\truff check .\n"}
    assert _target(text, files) is None


def test_just_no_cd_and_required_arguments() -> None:
    assert _target("just check", {"justfile": "set no-cd\n\ncheck:\n  pytest\n"}) is None
    required = {"justfile": "check required:\n  pytest\n"}
    assert _target("just check", required) is None
    assert _target("just check x", required) is True
    assert _target("just", required) is None
    assert _target("just ci", {"justfile": "ci: check\n\ncheck required:\n  pytest\n"}) is None
    assert _target("just check", {"justfile": "check opt='x' *rest:\n  pytest\n"}) is True


def test_a_long_prerequisite_chain_reads_null_without_raising() -> None:
    lines = [f"t{i}: t{i + 1}\n\techo {i}" for i in range(400)] + ["t400:\n\tpytest"]
    assert _target("make t0", {"Makefile": "\n".join(lines) + "\n"}) is None


# Review of #1832: a test recipe body_runs cannot show fails reads not measured, never the name's credit.
@pytest.mark.parametrize("recipe", ["-pytest", "pytest || true", "pytest; echo done", "(pytest)"])
def test_a_masked_test_recipe_reads_not_measured(tmp_path: Path, recipe: str) -> None:
    block = _scan(tmp_path, {"Makefile": f".PHONY: test\ntest:\n\t{recipe}\n"}, "run: make test")
    assert (block["enforced_test_runs"], block["test_basis"]) == (None, "check_target")


# Review of #1832, tenth round: a masked line reads false only under the default sh -c.
@pytest.mark.parametrize(("command", "files"), [
    ("make test", {"Makefile": ".SHELLFLAGS := -eo pipefail -c\nSHELL := bash\ntest:\n\tpytest; echo done\n"}),
    ("make test", {"Makefile": "SHELL := /bin/bash\ntest:\n\tpytest | tee log\n"}),
    ("make test", {"Makefile": ".POSIX:\ntest:\n\tpytest; echo done\n"}),
    ("just test", {"justfile": "set shell := [\"bash\", \"-euo\", \"pipefail\", \"-c\"]\n\ntest:\n  pytest | tee log\n"}),
])
def test_a_masked_line_under_a_set_shell_is_unread(command: str, files: dict[str, str]) -> None:
    assert _target(command, files) is None


# Review of #1832, eleventh round.
@pytest.mark.parametrize(("recipe", "expected"), [
    ("coverage run -m pytest && coverage report", True), ("go test ./... && go vet ./...", True),
    ("pytest && echo ok", True), ("ruff check . && pytest", True), ("pytest || echo x && echo y", None),
    ("pytest | tee log && echo ok", None), ("pytest && echo ok &", None),
    ("exit 0; pytest", None), ('test -n "$$SKIP" && exit 0; pytest', None), ("return; pytest && echo ok", None),
])
def test_a_test_joined_by_and_holds(recipe: str, expected: bool | None) -> None:
    assert _target("make check", {"Makefile": f"check:\n\t{recipe}\n"}) is expected


def test_target_name_is_empty_in_prerequisites() -> None:
    files = {"Makefile": "check: prep$@\nprep:\n\truff check .\nprepcheck:\n\tpytest\n"}
    assert _target("make check", files) is False


def test_just_parameter_defaults_are_whole() -> None:
    files = {"justfile": 'flavor := "unit"\n\ncheck suite=(flavor + "-tests") other="a b":\n  pytest\n'}
    assert _target("just check", files) is True


def test_a_bare_dependency_that_needs_arguments_is_unread() -> None:
    files = {"justfile": "check: needs\n  pytest\n\nneeds arg:\n  echo {{arg}}\n"}
    assert _target("just check", files) is None
    optional = {"justfile": "check: needs\n  pytest\n\nneeds arg='x':\n  echo {{arg}}\n"}
    assert _target("just check", optional) is True


# #1834: readings #1832 left null or unmet where a closer reading settles them.
_SPHINX = ("SPHINXBUILD ?= sphinx-build\nSOURCEDIR = source\nBUILDDIR = build\n"
           ".PHONY: help Makefile\nhelp:\n\t@$(SPHINXBUILD) -M help \"$(SOURCEDIR)\" \"$(BUILDDIR)\"\n"
           "%: Makefile\n\t@$(SPHINXBUILD) -M $@ \"$(SOURCEDIR)\" \"$(BUILDDIR)\" $(SPHINXOPTS) $(O)\n")


def test_a_step_working_directory_picks_the_makefile(tmp_path: Path) -> None:
    files = {"Makefile": _LINT_AND_TEST, "examples/Makefile": _LINT_ONLY}
    block = _scan(tmp_path, files, "run: make check\n        working-directory: examples")
    assert (block["enforced_test_runs"], block["test_basis"]) == (False, "no_test_command")


def test_a_job_default_working_directory_picks_the_makefile(tmp_path: Path) -> None:
    files = {"Makefile": _LINT_ONLY, "svc/Makefile": _LINT_AND_TEST, ".github/workflows/ci.yml": (
        "on: [pull_request]\njobs:\n  ci:\n    runs-on: ubuntu-latest\n"
        "    defaults:\n      run:\n        working-directory: ./svc\n"
        "    steps:\n      - run: make check\n")}
    block = scan_ci_checks(_write(tmp_path, files))
    assert (block["enforced_test_runs"], block["test_basis"]) == (True, "enforced_test")


def test_one_line_under_two_working_directories_is_not_settled(tmp_path: Path) -> None:
    files = {"Makefile": _LINT_AND_TEST, "examples/Makefile": _LINT_ONLY}
    block = _scan(tmp_path, files, "run: make check\n        working-directory: examples", "run: make check")
    assert block["enforced_test_runs"] is None


def test_an_expression_working_directory_is_not_settled(tmp_path: Path) -> None:
    files = {"Makefile": _LINT_AND_TEST, "examples/Makefile": _LINT_ONLY}
    block = _scan(tmp_path, files, "run: make check\n        working-directory: ${{ matrix.dir }}")
    assert block["enforced_test_runs"] is None


def test_a_working_directory_with_no_tracked_files_is_not_settled(tmp_path: Path) -> None:
    """A checkout under ``path: app`` with ``working-directory: app``: the root Makefile runs."""
    block = _scan(tmp_path, {"Makefile": _LINT_AND_TEST}, "run: make check\n        working-directory: app")
    assert block["enforced_test_runs"] is True


@pytest.mark.parametrize(("workflow", "expected"), [
    ("jobs:\n  a:\n    steps:\n      - run: make check\n        working-directory: ./svc/\n",
     [("make check", "svc", False)]),
    ("jobs:\n  a:\n    steps:\n      - working-directory: .\n        run: |\n          make lint\n          make check\n",
     [("make lint", "", False), ("make check", "", False)]),
    ("defaults:\n  run:\n    working-directory: svc\njobs:\n  a:\n    steps:\n      - run: make check\n",
     [("make check", "svc", False)]),
    ("jobs:\n  a:\n    defaults:\n      run:\n        working-directory: svc\n    steps:\n"
     "      - run: make check\n        working-directory: lib\n", [("make check", "lib", False)]),
    ("jobs:\n  a:\n    steps:\n      - run: make check\n", [("make check", None, True)]),
    ("jobs:\n  a:\n    steps:\n      - run: |\n          cd docs\n          make check\n",
     [("cd docs", None, True), ("make check", None, False)]),
    ("jobs:\n  a:\n    defaults:\n      run:\n        working-directory: svc\n    steps:\n"
     "      - uses: some/action@v1\n        with:\n          run: make check\n", [("make check", None, False)]),
    ("jobs:\n  a:\n    steps:\n      - run: make check\n        working-directory: ../up\n",
     [("make check", None, False)]),
    ("jobs:\n  a:\n    steps:\n      - run: make check\n        working-directory: /abs\n",
     [("make check", None, False)]),
])
def test_step_workdirs(workflow: str, expected: list[tuple[str, str | None, bool]]) -> None:
    assert step_workdirs(workflow) == expected


def test_workflow_workdirs_keeps_agreeing_held_directories() -> None:
    flow = ("jobs:\n  a:\n    steps:\n      - run: make check\n        working-directory: svc\n"
            "      - run: make lint\n        working-directory: svc\n")
    flows = [(flow, flow)]
    tracked = frozenset({"svc/Makefile"})
    assert workflow_workdirs(flows, [], tracked)[0] == {"make check": "svc", "make lint": "svc"}
    assert workflow_workdirs(flows, ["test:\n  script:\n    - make lint\n"], tracked)[0] == {"make check": "svc"}
    assert workflow_workdirs(flows, [], frozenset({"Makefile"}))[0] == {}
    start = "jobs:\n  a:\n    steps:\n      - run: make check\n"
    assert workflow_workdirs([(start, start)], [], tracked)[1] == {"make check"}
    assert workflow_workdirs([(start, start)], ["t:\n  script:\n    - make check\n"], tracked)[1] == frozenset()


def _prefer(text: str, files: dict[str, str]) -> bool | None:
    """A line known to start in the directory it names (``prefer_home``)."""
    return target_reading(text, _read(files), frozenset(files), prefer_home=True)[0]


def test_an_explicit_recipe_beats_a_sphinx_catch_all(tmp_path: Path) -> None:
    files = {"Makefile": "check: lint test\nlint:\n\truff check .\ntest:\n\tpytest\n", "docs/Makefile": _SPHINX}
    block = _scan(tmp_path, files, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (True, "enforced_test")
    assert _target("make check", files) is None   # where the line starts is not known
    # the exact-directory file without a recipe for the target keeps the pattern candidate
    assert _prefer("make html", {"Makefile": "check:\n\tpytest\n", "docs/Makefile": _SPHINX}) is None


@pytest.mark.parametrize("step", ["run: |\n          cd docs\n          make check",
                                  "run: make check\n        working-directory: ${{ matrix.dir }}"])
def test_a_line_that_may_not_start_at_the_root_keeps_the_catch_all(tmp_path: Path, step: str) -> None:
    files = {"Makefile": ".PHONY: check\ncheck:\n\tpytest\n", "docs/Makefile": _SPHINX}
    assert _scan(tmp_path, files, step)["enforced_test_runs"] is None


@pytest.mark.parametrize(("command", "root", "pkg"), [
    ("make check", "check:\n\truff check .\n", "%:\n\ttox -e $@\n"),
    ("make test", "test:\n\truff check .\n", "%:\n\tpytest\n"),
])
def test_a_catch_all_beside_a_root_that_runs_no_test_stays_null(command: str, root: str, pkg: str) -> None:
    """Only a root that reads true drops a pattern-only candidate: unknown never becomes unmet."""
    assert _prefer(command, {"Makefile": root, "pkg/Makefile": pkg}) is None


def test_an_unreadable_candidate_stays_beside_an_explicit_recipe() -> None:
    """A tracked ``svc/Makefile`` the reader cannot read (a symlink out of the checkout)."""
    files: dict[str, str] = {"Makefile": "test:\n\truff check .\n"}
    tracked = frozenset({"Makefile", "svc/Makefile"})
    assert target_reading("make test", _read(files), tracked, prefer_home=True)[0] is None


def test_an_interpreter_script_in_a_recipe_is_not_measured() -> None:
    files = {"Makefile": "check: unit\nunit:\n\tpython tools/run_suite.py\n",
             "tools/run_suite.py": "import pytest\nraise SystemExit(pytest.main())\n"}
    assert _target("make check", files) is None
    assert _target("make check", {**files, "Makefile": "check:\n\tnode tools/run.js\n", "tools/run.js": ""}) is None


def test_a_recipe_shell_script_is_followed(tmp_path: Path) -> None:
    files = {"Makefile": ".PHONY: check unit\ncheck: unit\nunit:\n\tbash tools/run_suite.sh\n",
             "tools/run_suite.sh": "set -e\npytest -q\n"}
    block = _scan(tmp_path, files, "run: make check")
    assert (block["enforced_test_runs"], block["test_basis"]) == (True, "enforced_test")


def test_a_missing_script_beside_a_followed_target_is_compared_per_command(tmp_path: Path) -> None:
    files = {"Makefile": "test:\n\truff check .\n"}
    block = _scan(tmp_path, files, "run: make test && ./scripts/setup.sh")
    assert (block["enforced_test_runs"], block["test_basis"]) == (False, "no_test_command")


def test_dune_runtest_in_a_recipe_holds() -> None:
    assert _target("make check", {"Makefile": "check:\n\tdune runtest\n"}) is True


@pytest.mark.parametrize("makefile", [
    ".SECONDEXPANSION:\nT = test\ncheck: $$(T)\ntest:\n\tpytest\n",
    ".DEFAULT:\n\tpytest\ncheck: unit\n",
    "check: $$(T)\n\truff check .\n",
])
def test_second_expansion_and_default_rules_are_not_read_as_files(makefile: str) -> None:
    assert _target("make check", {"Makefile": makefile}) is None


@pytest.mark.parametrize("run", ["cd sub/../.. && make check", "cd ./../x && make check"])
def test_a_cd_that_climbs_under_a_working_directory_is_not_followed(tmp_path: Path, run: str) -> None:
    files = {"Makefile": _LINT_ONLY, "app/Makefile": _LINT_AND_TEST, "app/sub/x": ""}
    assert _scan(tmp_path, files, f"run: {run}\n        working-directory: app")["enforced_test_runs"] is None


def test_a_composite_step_does_not_take_the_job_default(tmp_path: Path) -> None:
    """``defaults.run`` does not apply inside a local composite action: its ``make check``
    starts in the workspace root, so the job's ``svc`` default does not settle it."""
    files = {"Makefile": _LINT_ONLY, "svc/Makefile": _LINT_AND_TEST,
             ".github/actions/t/action.yml": ("runs:\n  using: composite\n  steps:\n"
                                              "    - run: make check\n      shell: bash\n"),
             ".github/workflows/ci.yml": (
                 "on: [pull_request]\njobs:\n  ci:\n    runs-on: ubuntu-latest\n"
                 "    defaults:\n      run:\n        working-directory: svc\n"
                 "    steps:\n      - uses: ./.github/actions/t\n")}
    assert scan_ci_checks(_write(tmp_path, files))["enforced_test_runs"] is not True


@pytest.mark.parametrize("block", ["cd examples", "pushd examples", "cd examples && ls"])
def test_a_block_line_after_a_cd_is_not_settled(tmp_path: Path, block: str) -> None:
    """``run: |`` with ``cd examples`` then ``make check``: the step's directory no longer holds."""
    files = {"Makefile": _LINT_AND_TEST, "examples/Makefile": _LINT_ONLY}
    step = f"working-directory: .\n        run: |\n          {block}\n          make check"
    assert _scan(tmp_path, files, step)["enforced_test_runs"] is None


def test_commands_before_an_unsettled_cd_are_followed(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": ".PHONY: check\ncheck:\n\tpytest\n"}, 'run: make check && cd "$WORKDIR"')
    assert (block["enforced_test_runs"], block["test_basis"]) == (True, "enforced_test")


def test_commands_after_an_unsettled_cd_are_not_followed(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"Makefile": "check:\n\truff check .\n"}, 'run: cd "$WORKDIR" && make check')
    assert block["enforced_test_runs"] is None


def test_a_recipe_script_after_an_unsettled_cd_is_not_followed() -> None:
    files = {"Makefile": ".PHONY: check\ncheck:\n\tcd \"$$DIR\" && bash tools/ci.sh\n",
             "tools/ci.sh": "set -e\npytest\n"}
    assert target_reading("make check", _read(files), frozenset(files),
                          runs=lambda text, test, directory: True)[0] is not True


@pytest.mark.parametrize("run", ['if [ -n "$D" ]; then cd "$D"; fi; make check',
                                 'ruff check . && { cd "$D"; make check; }',
                                 "case x in a) cd /x;; esac; make check"])
def test_a_cd_inside_a_compound_is_not_followed(tmp_path: Path, run: str) -> None:
    files = {"Makefile": _LINT_AND_TEST, "app/Makefile": _LINT_AND_TEST}
    assert _scan(tmp_path, files, f"run: {run}\n        working-directory: app")["enforced_test_runs"] is None


def test_commands_before_a_climbing_cd_are_followed(tmp_path: Path) -> None:
    files = {"Makefile": ".PHONY: check\ncheck:\n\tpytest\n"}
    block = _scan(tmp_path, files, "run: make check && cd sub/../.. && make check")
    assert block["enforced_test_runs"] is True
