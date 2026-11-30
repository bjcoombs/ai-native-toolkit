"""Whether a command runs tests, in three states, for the ``ci_runs_tests`` gate (#1775).

``test_verdict(text)`` reads one command with the vocabulary of ``lib.ci.check_command``
(wrappers, target runners, toolchains), narrowed from "a check" to "tests":

- true: a test program (``pytest``, ``jest``, ``rspec``, ``ctest``, ``phpunit``, ``tox``,
  ``nox``), a toolchain's test command (``go test``, ``cargo test``, ``mvn verify``,
  ``./gradlew check``, ``dotnet test``, ``dune runtest`` / ``dune test`` / ``dune build @runtest``,
  #1834), or a target, package script or committed script
  named for tests (``make test``, ``npm test``, ``./scripts/test.sh``), read through the
  wrappers ``check_command`` knows plus ``coverage run``, ``sudo``, ``env``, ``time`` and
  ``nice``;
- false: a command that runs none: a linter, type checker or formatter, an install, build
  or deploy step, a shell utility, a request for a version or test list;
- null: unread, so it may run tests: a target or script whose recipe is not read
  (``make check``, ``npm run foo``, ``./scripts/foo.sh``), a wrapped program this scan does
  not know, ``pre-commit run``, ``mvn package`` / ``install``, a test runner the
  classification does not recognise (``UNREAD_RUNNERS``, ``node --test``,
  ``python -m unittest``), PowerShell (``pwsh -c``, ``powershell``, a ``.ps1`` script given
  arguments), a one-word script path with no suffix (``run: scripts/ci``) and any other
  program or subcommand named for tests. Unknown is never read as no tests (#1819).

A script path with a script suffix (``scripts/run_tests.py``, ``scripts/test.ps1``) reads by
its name as ``./scripts/test.sh`` does. ``lib.ci.ci_target_tests`` reads a ``make`` / ``just``
command through its recipe where the scan has the tree (#1819).

A program this module does not know, with nothing test-shaped in its name or its first two
arguments, reads false, as ``check_command`` reads it. ``may_test_action(name)`` says
whether a ``uses:`` action named for tests may run them.

Pure: no file or network access (tox and nox environments come in through
``lib.runner_envs``). Inward-only imports; never an orchestrator.
Tests: ``tests/test_ci_test_runs.py``.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import PurePosixPath

from lib.ci.check_command import (
    LINT_PROGRAMS, LINT_WORDS, TARGET_RUNNERS, TEST_PROGRAMS, TEST_SUBCOMMANDS, TYPE_PROGRAMS,
    _DEPLOY_TOOLS, _NX_INFO, _PLAIN_PROGRAMS, _PM_INSTALL, _PM_TEST, _RUNNER_INFO_FLAGS, _hatch_run,
    _positionals, _setup_name, _targets, _toolchain_test, _wrapped, check_verdict,
    is_info_invocation)
from lib.ci.lint_vocabulary import ANALYSER_PROGRAMS, program_name
from lib.command_flags import _MAVEN_SKIP, SHELLS, make_args, shell_args
from lib.instructions.command_resolver import command_words
from lib.named_check import sourced_env
from lib.runner_args import (
    SCRIPT, gradle_build_verdict, gradle_run, gradle_skips_tests, gradle_tasks, is_gradle,
    runs_no_task)
from lib.runner_envs import selected_commands

# Test runners the command classification does not recognise: a call reads null.
UNREAD_RUNNERS = frozenset({
    "behave", "cucumber", "karma", "robot", "bats", "prove", "busted", "tape", "tap", "uvu",
    "nose2", "nosetests", "stestr", "ginkgo", "gotestsum", "sbt", "stack", "cabal", "lein",
    "clojure", "zig", "forge", "julia", "r", "rscript", "crystal", "elm-test", "wdio",
    "testcafe", "newman", "nyc", "c8", "ng", "meson", "ant", "vstest.console", "invoke-pester",
    "codecept", "phpspec", "kahlan", "cucumber-js", "ts-mocha", "web-test-runner", "wtr", "qunit",
    "japa", "trial", "ward", "shellspec", "richgo", "nose", "doctest",
})
# Toolchain subcommands that run tests and name no test word.
_UNREAD_SUBS = frozenset({"vstest", "coverage", "coveralls", "drive"})
_TEST_RUNNERS = (TEST_PROGRAMS | {"pytest", "py.test"}) - {"tox", "nox"}
_TEST_WORDS = frozenset({
    "test", "tests", "spec", "specs", "e2e", "unittest", "unittests", "pytest", "runtest"})
_CHECKISH = frozenset({"check", "checks", "verify", "validate", "ci", "all"})
_QUALITY = LINT_WORDS | TYPE_PROGRAMS | {
    "typecheck", "typechecks", "types", "fmt", "format", "style", "prettier", "black", "isort"}
# Programs that run no tests, whatever their arguments name (``ruff check tests``).
_NO_TESTS = (_PLAIN_PROGRAMS | _DEPLOY_TOOLS | LINT_PROGRAMS | TYPE_PROGRAMS | ANALYSER_PROGRAMS
             | {"prettier", "black", "isort", "gofmt", "gofumpt", "goimports", "bandit",
                "commitlint", "markdownlint", "markdownlint-cli2", "yamllint", "hadolint",
                "actionlint", "codespell", "typos", "vale", "cspell", "knip", "depcheck",
                "pip-audit", "semgrep", "trivy", "gitleaks", "clang-format", "swift-format",
                "pint", "php-cs-fixer", "dotnet-format", "coverage", "codecov", "build", "twine",
                "mkdocs", "sphinx-build", "pip", "pip3", "venv", "virtualenv", "apt", "apt-get",
                "brew", "choco", "yum", "apk", "dnf", "curl", "wget", "git", "mkdir", "rm", "cp",
                "mv", "touch", "chmod", "chown", "ln", "find", "grep", "rg", "sed", "awk", "jq",
                "yq", "tar", "unzip", "zip", "export", "set", "cd", "read", "test", "[", "[[",
                "for", "while", "until", "case", "esac", "fi", "done", "then", "else", "if",
                "trap", "which", "command", "type", "kubectl", "helm", "head", "tail", "tee",
                "sort", "uniq", "wc", "diff", "xargs", "exit", "return", "eval", "echo"})
_PROGRAM_SHAPE = re.compile(r"^[a-z0-9_./$+-]+$|^(?:R|Rscript|Invoke-Pester)$")
# A capital is allowed in a path (``./Scripts/run-tests.sh``) or a Windows ``.exe``.
_PATH_SHAPE = re.compile(r"^[\w.$+-]*/[\w./$+-]*$|^[\w.+-]+\.[eE][xX][eE]$")
_PREFIXES = {"sudo": frozenset({"-u", "-g"}), "env": frozenset({"-u", "-C", "--chdir"}),
             "time": frozenset(), "nice": frozenset({"-n"})}
_GRADLE_TEST = re.compile(
    r"^(?!compile|assemble|bundle|package|install|testFixtures|lint|ktlint|detekt|spotless|checkstyle)"
    r"(?:test|test[A-Z0-9]\w*|\w*Test)$")
_GRADLE_OTHER = re.compile(
    r"^(?:assemble|compile|clean|publish|bundle|jar|bootJar|package|dependencies|help|tasks|"
    r"wrapper|spotless|ktlint|detekt|lint|checkstyle|dokka|javadoc|jacoco|classes|testFixtures)\w*$"
    r"|^\w+Classes$")
_CARGO_NO_TESTS = frozenset({
    "build", "b", "check", "c", "clippy", "fmt", "doc", "d", "clean", "update", "fetch", "tree",
    "metadata", "publish", "package", "install", "run", "r", "add", "remove", "audit", "deny",
    "machete", "fix", "generate-lockfile", "vendor", "login", "search"})
_GO_NO_TESTS = frozenset({
    "vet", "build", "mod", "fmt", "install", "generate", "version", "env", "get", "list", "work",
    "clean", "doc", "fix"})
_PM_NO_TESTS = _PM_INSTALL | frozenset({
    "audit", "pack", "ls", "list", "config", "cache", "login", "version", "outdated", "why",
    "prune", "dedupe", "rebuild", "store", "info", "view", "whoami", "set", "immutable"})
_ACTION_TESTS = _TEST_WORDS | {"cypress", "playwright", "jest", "vitest", "tox"}
_ACTION_NOT_RUN = frozenset({
    "report", "reporter", "publish", "upload", "result", "results", "setup", "comment", "badge",
    "coverage", "summary", "annotate", "annotations"})


# A name with one of these beside a test word may not run the tests (``clean-test``).
_NOT_THE_RUN = frozenset({
    "install", "deps", "setup", "build", "compile", "clean", "report", "results", "image",
    "upload", "publish", "docker"})
_GRADLE_ABOUT_TESTS = re.compile(r"(?:Report|Reports|Upload|Publish|Image)$")


# Script file suffixes a CI line runs as a program (``scripts/run_tests.py``, ``./build.ps1``).
_SCRIPT_SUFFIXES = frozenset({".sh", ".bash", ".py", ".ps1", ".rb", ".pl"})
# PowerShell is not read: what ``pwsh -c`` or a ``.ps1`` script runs stays unread (#1819).
_POWERSHELL = frozenset({"pwsh", "powershell"})


def _parts(name: str) -> set[str]:
    return {p for p in re.split(r"[:_./@=+-]", name.lower()) if p}


def may_test_action(name: str) -> bool:
    """A ``uses:`` action named for tests that does not only report, upload or set them up
    (``cypress-io/github-action``, not ``dorny/test-reporter``), or ``pre-commit/action``,
    whose hooks are not read."""
    if name == "pre-commit/action":
        return True
    parts = set(re.split(r"[/_.-]", name.lower()))
    return bool(parts & _ACTION_TESTS) and not parts & _ACTION_NOT_RUN


def _name_verdict(name: str) -> bool | None:
    """What a target, script or environment name says: tests, none, or unread."""
    stem = PurePosixPath(name).name
    stem = stem[:-len(PurePosixPath(stem).suffix)] if PurePosixPath(stem).suffix in _SCRIPT_SUFFIXES else stem
    if re.fullmatch(r"py\d{2,3}", stem):
        return True
    parts = _parts(re.sub(r"type[-_]check", "typecheck", stem, flags=re.IGNORECASE))
    if parts & _TEST_WORDS:
        mixed = parts & _QUALITY or parts & _NOT_THE_RUN
        return None if mixed else True
    if parts & _QUALITY or _setup_name(name):
        return False
    return None


def _combine(verdicts: list[bool | None]) -> bool | None:
    if any(v is True for v in verdicts):
        return True
    return False if verdicts and all(v is False for v in verdicts) else None


def _named_for_tests(words: list[str]) -> bool:
    """A program, subcommand or flag with a test word in it (``sbt test``, ``node --test``)."""
    if any(w in ("==", "!=") for w in words):
        return False   # an expression line, not a command
    named = [words[0], *[w for w in words[1:] if not w.startswith("-")][:2]]
    return "--test" in words or any(
        _parts(w) & _TEST_WORDS for w in named if "*" not in w and " " not in w)


def _other(words: list[str]) -> bool | None:
    """A program no rule above reads."""
    head = words[0]
    if len(words) == 1:
        if "/" in head:   # run: scripts/ci may be a script: unread (never a glob or a directory)
            plain = "*" not in head and not head.endswith("/") and PurePosixPath(head).suffix == ""
            return None if plain else False
        if re.search(r"[-_]", head) and PurePosixPath(head).suffix == "" and _parts(head) & _TEST_WORDS:
            return None   # run-tests
        return False
    return None if _named_for_tests(words) else False


def _runner_env(words: list[str]) -> bool | None:
    """``tox`` / ``nox``: the commands the scan read for the selection, else the environment
    names. A bare run with no configuration read is unread, and a listing or install-only
    run (before any ``--``) runs none."""
    own = words[1:words.index("--")] if "--" in words else words[1:]
    if _runs_nothing(program_name(words[0]), own):
        return False
    selected = selected_commands(words)
    if selected is not None:
        commands, whole = selected
        verdicts = [test_verdict(c) for c in commands]
        if True in verdicts:
            return True
        return False if whole and all(v is False for v in verdicts) else None
    names: list[str] = []
    for i, word in enumerate(own, 1):
        if word in ("-e", "-s", "--env", "--session", "--sessions") and i + 1 < len(words):
            names += words[i + 1].split(",")
        elif word.startswith(("--env=", "--session=")):
            names += word.partition("=")[2].split(",")
        elif word.startswith(("-e", "-s")) and len(word) > 2 and not word.startswith("--"):
            names += word[2:].split(",")
    return _combine([_name_verdict(n) for n in names]) if names else None


def _maven(words: list[str]) -> bool | None:
    goals = [w for w in _positionals(words[1:]) if not w.startswith("$") and "=" not in w]
    if any(w.startswith("-D") and w[2:].partition("=")[0] in _MAVEN_SKIP
           and w[2:].partition("=")[2].lower() in ("", "true") for w in words[1:]):
        return False   # the tests are skipped whatever else is asked (checkstyle:check verify)
    verified = any(g == "verify" or g.endswith(":verify") for g in goals)
    if any(g in ("test", "verify", "integration-test") or g.endswith(":test")
           or g.endswith(":integration-test") and verified for g in goals):
        return True
    if any(g.endswith(":integration-test") for g in goals):
        return None   # Failsafe fails the build only at verify
    return None if {"package", "install", "deploy"} & set(goals) else False


def _gradle(words: list[str]) -> bool | None:
    build = gradle_build_verdict(words)
    tasks = gradle_tasks(words[1:])[0]
    verdicts: list[bool | None] = []
    for task in tasks:
        if _GRADLE_TEST.match(task) and _GRADLE_ABOUT_TESTS.search(task):
            verdicts.append(None)   # testReport: about the tests, may not run them
        elif task == "check" or _GRADLE_TEST.match(task) and not task.endswith("Classes"):
            verdicts.append(True)
        elif task == "build":
            verdicts.append(build)
        else:
            verdicts.append(False if _GRADLE_OTHER.match(task) else None)
    return _combine(verdicts) if verdicts else False


def _optional(words: list[str], verdict: bool | None) -> bool | None:
    """``--if-present``: a missing script exits 0, and package.json is not read here."""
    return None if verdict and "--if-present" in words else verdict


def _package_script(head: str, words: list[str]) -> bool | None:
    pos = _positionals(words[1:])
    if not pos:
        return False
    if pos[0] in ("run", "run-script"):
        return _optional(words, _name_verdict(pos[1]) if len(pos) > 1 else False)
    if pos[0] in ("workspace", "workspaces"):
        return None   # which script runs where is not read
    if pos[0] in _PM_TEST:
        return _optional(words, True)
    if pos[0] in _PM_NO_TESTS or pos[0] == "ci" and head in ("npm", "bun"):
        return False   # npm ci, bun ci: a frozen install; yarn ci, pnpm ci run a script
    return False if head == "npm" else _name_verdict(pos[0])


def _python(words: list[str]) -> bool | None:
    if "-m" in words:
        module = words[words.index("-m") + 1:]
        if not module:
            return False
        if module[0] in ("unittest", "doctest"):
            return None
        return _verdict(module)
    args = [w for w in words[1:] if not w.startswith("-")]
    if "-c" in words or not args:
        return False
    if args[0].endswith("manage.py") or args[0].endswith("setup.py"):
        return None if "test" in args[1:] else False
    name = PurePosixPath(args[0]).name
    if _parts(name) & _TEST_WORDS:
        return _name_verdict(name)   # lint_tests.py reads as ./lint_tests.py does
    return None if _parts(args[0]) & (_TEST_WORDS | _CHECKISH) else False


_COVERAGE_VALUED = frozenset({
    "--source", "--include", "--omit", "--rcfile", "--context", "--data-file", "--concurrency",
    "--debug"})


def _prefixed(words: list[str]) -> list[str] | None:
    """The command ``sudo``, ``env``, ``time``, ``nice`` or ``coverage run`` runs, else None."""
    head = words[0]
    if head in _PREFIXES:
        rest = words[1:]
        while rest and (rest[0].startswith("-") or "=" in rest[0]):
            rest = rest[2:] if rest[0] in _PREFIXES[head] else rest[1:]
        return rest
    if program_name(head) != "coverage" or words[1:2] != ["run"]:
        return None
    rest = words[2:]
    while rest and rest[0].startswith("-") and rest[0] != "-m":
        rest = rest[2:] if rest[0] in _COVERAGE_VALUED else rest[1:]
    return ["python", *rest] if rest else []


def _script_runner(hatch: list[str]) -> bool | None:
    """What ``hatch run``, ``pdm run`` or ``poe`` runs: a script name or a program."""
    if not hatch or hatch[0] == SCRIPT:
        return None if hatch else False
    if _parts(hatch[0]) & _TEST_WORDS and "/" not in hatch[0]:
        return _name_verdict(hatch[0])   # hatch run test, never the shell builtin
    inner = _verdict(hatch)
    return _name_verdict(hatch[0]) if inner is False and hatch[0] not in _NO_TESTS else inner


def _wrapper(words: list[str], program: list[str]) -> bool | None:
    """The verdict of the program a wrapper runs: unknown for one this module does not read."""
    inner = _verdict(program)
    if inner is False and program[0] not in _NO_TESTS and not _setup_name(program[0]) \
            and not _read_program(program):
        return None   # uv run foo, npx foo
    return inner


def _verdict(words: list[str]) -> bool | None:
    """``test_verdict`` on one command's words."""
    if words and is_gradle(words) and gradle_skips_tests(words):
        return None   # ./gradlew check -x test: check may still run another test task
    words = gradle_run(words)
    if not words or runs_no_task(words):
        return False
    head = words[0]
    rest = _prefixed(words)
    if rest is not None:
        return _verdict(rest)
    if re.fullmatch(r"python[\d.]*", PurePosixPath(head).name):
        return _python(words)
    if program_name(head) in ("tox", "nox"):
        return _runner_env(words)
    hatch = _hatch_run(words)
    if hatch is not None:
        return _script_runner(hatch)
    if head in ("docker", "docker-compose") and "up" in words:
        # detached services cannot fail the step; otherwise the Compose file says what runs
        return False if {"-d", "--detach"} & set(words) else None
    program = _wrapped(words)
    if program is not None:
        return _wrapper(words, program)
    if program_name(head).lower().removesuffix(".exe") in _POWERSHELL:
        return None   # pwsh -c Invoke-Pester, powershell -File build.ps1 (#1819)
    if head in SHELLS and shell_args(words) is None:
        return None   # bash -c "a && b": a plain string is read through _wrapped above
    if head in ("docker", "docker-compose"):   # a default command: what runs is not read
        return None if check_verdict(" ".join(words)) is None else False
    return _tool(words)


def _read_program(program: list[str]) -> bool:
    """A wrapped program a rule of ``_tool`` reads, or whose non-test form is definite."""
    head = PurePosixPath(program[0]).name
    return (head in TARGET_RUNNERS | TEST_SUBCOMMANDS | _TEST_RUNNERS
            | {"npm", "pnpm", "yarn", "bun", "mvn", "mvnw", "gradle", "gradlew", "go", "cargo",
               "uv", "poetry", "playwright", "php", "node", "tox", "nox"}
            or bool(re.fullmatch(r"python[\d.]*", head))
            or any(_setup_name(w) for w in _positionals(program[1:])[:2]))


def _cargo(words: list[str]) -> bool | None:
    sub = next((w for w in _positionals(words[1:]) if not w.startswith("+")), "")
    if sub in ("test", "t"):
        return True
    return False if sub in _CARGO_NO_TESTS or not sub else None


def _go(words: list[str]) -> bool | None:
    sub = next(iter(_positionals(words[1:])), "")
    if sub == "test":
        return True
    if sub in _GO_NO_TESTS:
        return False
    return None if any("test" in w.lower() for w in words[1:]) else False


def _script(words: list[str]) -> bool | None:
    """A committed or sourced script, by its file name; a sourced environment file runs none."""
    sourced = words[0] in ("source", ".")
    if sourced and sourced_env(" ".join(["source", *words[1:]])):
        return False
    args = words[1:2] if sourced else shell_args(words) if words[0] in SHELLS else [words[0]]
    if args and args[0].lower().endswith(".ps1") and len(words) > 1:
        return None   # ./build.ps1 -Task Test: its arguments pick what runs (#1819)
    return _name_verdict(PurePosixPath(args[0]).name) if args else False


def _target(words: list[str]) -> bool | None:
    """A target runner (``make``, ``just``, ``task``, ``rake``, ``turbo``, ``nx``)."""
    head, pos = words[0], _positionals(words[1:])
    if _RUNNER_INFO_FLAGS.intersection(words) or head == "nx" and pos[:1] and pos[0] in _NX_INFO:
        return False
    args = make_args(words[1:]) if head in ("make", "gmake") else words[1:]
    targets = _targets(head, args)
    return _combine([_name_verdict(t) for t in targets]) if targets else None


def _composer(words: list[str]) -> bool | None:
    named = {p for w in _positionals(words[1:])[:2] for p in _parts(w)}
    return None if named & (_TEST_WORDS | _CHECKISH) else False


_DUNE_NO_TESTS = frozenset({"build", "fmt", "clean", "install", "uninstall", "promote", "doc",
                            "init", "describe", "rules", "external-lib-deps", "installed-libraries"})


def _dune(words: list[str]) -> bool | None:
    """``dune runtest`` / ``dune test`` and ``dune build @runtest`` run the tests (#1834)."""
    pos = _positionals(words[1:])
    if "--build-info" in words:
        return False   # prints build information and exits
    if pos[:1] in (["runtest"], ["test"]) or pos[:1] == ["build"] and any(
            w.lstrip("@").split("/")[-1] == "runtest" for w in pos[1:] if w.startswith("@")):
        return True
    return False if pos[:1] and pos[0] in _DUNE_NO_TESTS else None


_BY_NAME: dict[str, Callable[[list[str]], bool | None]] = {
    "mvn": _maven, "mvnw": _maven, "cargo": _cargo, "go": _go, "composer": _composer, "dune": _dune}


# Arguments that list, configure, dry-run or only compile the tests, by program: none runs one.
_PHP_LISTS = frozenset({
    "--list-tests", "--list-groups", "--list-suites", "--list-test-files", "--list-tests-xml",
    "--generate-configuration", "--migrate-configuration", "--check-version"})
_PM_LISTS = frozenset({"--listTests", "--list", "--list-tests", "--collect-only"})   # forwarded
_PYTEST_LISTS = frozenset({
    "--collect-only", "--co", "--setup-plan", "--setup-only", "--fixtures", "--fixtures-per-test",
    "--markers"})
_GRADLE_DRY = frozenset({"--dry-run", "-m", "--test-dry-run"})
_RUNS_NOTHING: dict[str, frozenset[str]] = {
    "pytest": _PYTEST_LISTS, "py.test": _PYTEST_LISTS,
    "jest": frozenset({"--listTests", "--showConfig", "--clearCache", "--init"}),
    "mocha": frozenset({"--dry-run", "--list-files", "--list-reporters", "--list-interfaces"}),
    "playwright": frozenset({"--list"}), "rspec": frozenset({"--dry-run"}),
    "phpunit": _PHP_LISTS, "pest": _PHP_LISTS, "php": _PHP_LISTS,
    "ctest": frozenset({"-N", "--show-only", "--print-labels"}),
    "cargo": frozenset({"--no-run", "--list"}), "go": frozenset({"-c", "-list", "-n"}),
    "gradle": _GRADLE_DRY, "gradlew": _GRADLE_DRY,
    "just": frozenset({"-n", "--dry-run"}), "task": frozenset({"-n", "--dry"}),
    "rake": frozenset({"-n", "--dry-run"}), "turbo": frozenset({"--dry", "--dry-run", "--graph"}),
    "nx": frozenset({"--dry-run", "--graph"}), "dotnet": frozenset({"--list-tests", "-t"}),
    "swift": frozenset({"--list-tests"}), "bazel": frozenset({"--nobuild"}),
    "bazelisk": frozenset({"--nobuild"}), "deno": frozenset({"--no-run"}),
    "npm": _PM_LISTS, "pnpm": _PM_LISTS, "yarn": _PM_LISTS, "bun": _PM_LISTS,
    "nox": frozenset({"-l", "--list", "--list-sessions", "--install-only"}),
    "tox": frozenset({"-l", "-a", "--listenvs", "--listenvs-all", "--notest", "--showconfig"}),
}
# Listing subcommands, read as the first positional only (``vitest run list`` is a filter).
_LIST_SUBCOMMANDS = {
    "vitest": frozenset({"list"}),
    "tox": frozenset({"list", "l", "config", "c", "depends", "de", "devenv", "d"}),
}
# ``go test -run=^$``: a pattern no test name matches, so the packages only compile.
_GO_NO_MATCH = frozenset({"^$", "'^$'", '"^$"'})


def _runs_nothing(name: str, args: list[str]) -> bool:
    """Whether ``args`` ask ``name`` to list, configure or dry-run rather than run tests."""
    if _RUNS_NOTHING.get(name, frozenset()) & {w.split("=", 1)[0] for w in args}:
        return True
    if _positionals(args)[:1] and _positionals(args)[0] in _LIST_SUBCOMMANDS.get(name, frozenset()):
        return True
    if name == "swift" and _positionals(args)[:2] == ["test", "list"]:
        return True
    return name == "go" and any(
        w.startswith("-run=") and w[5:] in _GO_NO_MATCH
        or w == "-run" and args[i + 1:i + 2] != [] and args[i + 1] in _GO_NO_MATCH
        for i, w in enumerate(args))


def _toolchain(words: list[str]) -> tuple[bool, bool | None]:
    """``(read, verdict)`` for a test program, build tool or toolchain."""
    name, pos = program_name(words[0]), _positionals(words[1:])
    if name in _TEST_RUNNERS:
        return True, pos[:1] == ["run"] if name == "cypress" else True
    if name in _BY_NAME:
        return True, _BY_NAME[name](words)
    if is_gradle(words):
        return True, _gradle(words)
    if name == "deno" and pos[:1] == ["task"]:
        return True, _name_verdict(pos[1]) if pos[1:] else False
    if name == "playwright":
        return True, pos[:1] == ["test"]
    verdict = _toolchain_test(words)
    if verdict is False and (set(pos[:1]) & _UNREAD_SUBS or _named_for_tests(words)):
        return True, None   # rails test:system, dotnet vstest, mix coveralls
    return verdict is not None, verdict


def _tool(words: list[str]) -> bool | None:
    """An unwrapped command, by the program it runs."""
    if _runs_nothing(program_name(words[0]), words[1:]):
        return False
    read, verdict = _toolchain(words)
    if read:
        return verdict
    head, name = words[0], program_name(words[0])
    if head in SHELLS or head in ("source", ".") or head.startswith(("./", "bin/")) or head.endswith(".sh") \
            or "/" in head and PurePosixPath(head).suffix.lower() in _SCRIPT_SUFFIXES:
        return _script(words)
    if head in TARGET_RUNNERS:
        return _target(words)
    if head in ("npm", "pnpm", "yarn", "bun"):
        return _package_script(head, words)
    if head == "pre-commit":
        return None if _positionals(words[1:])[:1] == ["run"] else False
    if head in ("uv", "poetry", "hatch", "pipx", "docker", "docker-compose"):
        return False   # sync, install, build: setup (their run forms are unwrapped above)
    if name.lower() in UNREAD_RUNNERS:
        quality = _positionals(words[1:])[:1]
        return False if quality and quality[0] in _QUALITY and not _named_for_tests(words) else None
    if (name in _NO_TESTS or head in _NO_TESTS) and not ("/" in head and _parts(name) & _TEST_WORDS):
        return False
    return _other(words)


def test_verdict(text: str) -> bool | None:
    """True when ``text`` runs tests, false when it runs none, null when that is not read."""
    words = command_words(text)
    while words and words[0].startswith("-"):   # sudo -E make test: the wrapper's own options
        words = words[2:] if words[0] in ("-u", "-g", "-n") else words[1:]
    if not words or not (_PROGRAM_SHAPE.match(words[0]) or _PATH_SHAPE.match(words[0])) \
            or is_info_invocation(text):
        return False   # a YAML key, an expression or prose; or only a version or test list
    return _verdict(words)


def is_test_command(text: str) -> bool:
    """``test_verdict`` is true, as the script-body reader takes it (``lib.script_body``)."""
    return test_verdict(text) is True
