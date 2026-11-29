"""Tests for #1775: the ``ci_runs_tests`` gate needs a CI step that runs tests.

``lib.ci.ci_test_command.test_verdict`` reads one command three ways: true (it runs tests),
false (it runs none) and null (unread, so it may). ``ci_checks.enforced_test_runs`` carries
that over the CI files with the masking and trigger rules of ``enforced_check_runs``.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from lib.ci.ci_checks import CiChecksBlock, scan_ci_checks
from lib.ci.ci_test_command import test_verdict as verdict
from lib.scoring.levels import load_levels

_RUNS = [
    "pytest", "py.test -q", "uv run pytest", "poetry run pytest", "python -m pytest",
    "python3.12 -m pytest", "coverage run -m pytest", "uv run coverage run -m pytest",
    "sudo make test", "env CI=1 pytest", "npm test", "npm t", "npm run test:unit",
    "yarn test", "pnpm -r test", "npx jest", "pnpm exec vitest run", "vendor/bin/phpunit",
    "playwright test", "npx playwright test", "go test ./...", "cargo test", "bun test",
    "mvn test", "mvn -B verify", "./mvnw verify", "./gradlew test", "./gradlew check",
    "./gradlew :app:testReleaseUnitTest", "dotnet test", "swift test", "mix test",
    "bazel test //...", "rails test", "php artisan test", "xcodebuild test -scheme App",
    "make test", "make check-tests", "just test", "task test", "rake spec", "turbo run test",
    "npx nx affected -t test", "hatch run test", "./scripts/test.sh", "bash ci/run-tests.sh",
    "docker compose run app pytest", "bundle exec rspec", "./build/unit_tests", "xvfb-run -a npm test", "ctest",
]

_UNREAD = [
    # A target, script or wrapped program whose recipe is not read.
    "make check", "make ci", "make", "make foo", "npm run check", "npm run foo",
    "./scripts/foo.sh", "./scripts/check.sh", "tox -e foo", "uv run foo", "docker compose run app",
    "pre-commit run --all-files", "yarn check-all", "mvn package", "mvn install",
    # Test runners the command classification does not recognise.
    "python -m unittest", "python manage.py test", "node --test", "sbt test", "zig build test",
    "stack test", "cabal test", "lein test", "julia -e 'using Pkg; Pkg.test()'", "behave",
    "bats tests/", "prove -l t/", "busted", "karma start --single-run", "cucumber",
    "robot tests/", "nose2", "nosetests", "ginkgo ./...", "gotestsum ./...", "forge test",
    "cargo nextest run", "cargo llvm-cov", "meson test -C build", "composer test", "R CMD check .",
    "Rscript -e 'devtools::test()'", "stestr run", "crystal spec", "elm-test", "wdio run wdio.conf.js",
    "testcafe chrome tests/",
    "newman run api.json", "nyc mocha", "scripts/test", "yarn workspaces foreach run test",
    "docker compose up --exit-code-from tests",
    "vstest.console app.dll", "dotnet vstest app.dll", "rails test:system", "mix coveralls",
    "bazel coverage //...", "vendor/bin/codecept run", "ant", "earthly +test",
    "Invoke-Pester -CI", "go tool gotestsum",
]

_NO_TESTS = [
    "ruff check .", "uv run ruff check .", "ruff format --check", "npx eslint src", "mypy src",
    "uv run mypy tests", "golangci-lint run", "go vet ./...", "cargo clippy", "cargo check",
    "cargo fmt --check", "make lint", "npm run lint", "pnpm lint", "npm run typecheck",
    "tsc --noEmit", "npx prettier --check .", "black --check tests", "tox -e lint", "nox -s lint",
    "./scripts/lint.sh", "hatch run lint", "npm ci", "npm install", "uv sync --extra test",
    "pip install -r requirements-test.txt", "python -m pip install pytest", "make install",
    "make build", "npm run build", "mvn compile", "mvn spotless:check", "./gradlew ktlintCheck",
    "go build ./...", "dotnet build", "echo run tests", "mkdir -p test-results",
    "git diff --exit-code", "docker build -t test .", "pytest --version", "pytest --collect-only",
    "make -n test", "python -m build", "npx playwright install", "coverage report",
    "name: Run tests", "needs: test", "test:", "path: test-results/x.xml", "for f in tests/*; do",
]


# Review findings on #1811: no credit for a listing or compile-only run, no "no tests" for a
# wrapper option, an optional script or a test-named program.
_RUNS += ["sudo -E make test", "./node_modules/.bin/playwright test", "python scripts/run_tests.py"]
_UNREAD += [
    "coverage run -m unittest", "python -m doctest README.md", "python -m nose",
    "run-tests", "run-tests --all", "python scripts/lint_tests.py",
    "./gradlew build -x check", "npm run test --if-present", "docker compose up",
]
_NO_TESTS += [
    "jest --listTests", "npx jest --listTests", "cargo test --no-run", "go test -c ./...",
    "go test -list . ./...", "playwright test --list", "vitest list", "cargo test -- --list",
    "./gradlew testClasses testFixturesJar", "source tests.env", ". ./test.env",
    "docker compose up -d", "sudo -E apt-get update",
]


# A listing or dry run runs no test; a cleanup or report target may not either.
_NO_TESTS += [
    "nox -l --json", "nox --list", "nox --list-sessions", "nox --install-only", "uvx nox -l",
    "tox -l", "tox -a", "tox --notest", "tox list", "tox --listenvs", "python -m tox -l",
    "rspec --dry-run", "bundle exec rspec --dry-run",
]
_UNREAD += ["make clean-test", "make test-report", "npm run test:report", "make test-results"]
_RUNS += ["tox -e py312 -- -l", "make test-coverage"]


_NO_TESTS += ["mocha --dry-run", "npx mocha --dry-run"]
_UNREAD += ["npm test --if-present", "yarn test --if-present", "pnpm t --if-present"]


# Every runner's list-only, dry-run and compile-only forms run no test.
_NO_TESTS += [
    "pytest --setup-plan", "pytest --setup-only", "pytest --fixtures", "pytest --fixtures-per-test",
    "pytest --markers", "python -m pytest --setup-plan", "jest --showConfig", "jest --clearCache",
    "mocha --list-files", "mocha --list-reporters", "cypress info", "cypress open",
    "cypress cache list", "phpunit --list-groups", "phpunit --list-suites",
    "phpunit --list-test-files", "phpunit --generate-configuration", "vendor/bin/pest --list-tests",
    "php artisan test --list-tests", "ctest --print-labels", "go test -n ./...",
    "go test -run=^$ ./...", "go test -run '^$' ./...", "go test -run=^$ -bench=. ./...",
    "gradle test --test-dry-run", "./gradlew test --dry-run", "just -n test", "just --dry-run test",
    "task --dry test", "task -n test", "rake -n test", "rake --dry-run spec", "turbo run test --dry",
    "turbo test --dry=json", "turbo run test --dry-run", "nx test app --dry-run",
    "nx affected -t test --graph", "dotnet test -t", "swift test list", "bazel test --nobuild //...",
    "deno test --no-run", "tox config", "tox --showconfig", "tox depends", "tox devenv",
    "npm test -- --listTests", "yarn test --listTests", "npm run test -- --list",
]
_RUNS += ["pytest -n 4", "go test -run=TestX ./...", "cypress run", "go test -run '^TestX$' ./..."]


# A -c string that is not one plain command is unread, as the check reading has it.
_UNREAD += [
    "bash -c 'npm test && npm run lint'", "bash -lc 'pytest && mypy'", "sh -c 'pytest; echo done'",
    "docker run --rm img bash -c 'pytest && mypy .'",
]


# A bare tox or nox run earns credit only from a configuration the scan read.
_UNREAD += ["tox", "nox", "tox -q", "mvn failsafe:integration-test"]
_NO_TESTS += [
    "mvn -Dmaven.test.skip=true checkstyle:check verify",
    "coverage run --parallel-mode -m pytest --collect-only",
]
_RUNS += [
    "mvn -DskipTests=false verify", "mvn failsafe:integration-test failsafe:verify",
    "coverage run --parallel-mode -m pytest", "coverage run --source src -m pytest", "npx vitest run list",
]


# A capital in a path or a Windows program name never reads as "no tests".
_RUNS += ["./Scripts/run-tests.sh", "./Tools/Build/test.sh", "bash Scripts/test.sh"]
_UNREAD += ["./Build/check.sh", "VSTest.Console.exe app.dll"]
_NO_TESTS += ["Run tests", "./Scripts/lint.sh"]


# A target that builds, uploads or reports something test-named may run no test.
_UNREAD += [
    "make docker-test-image", "npm run test:coverage:upload", "make publish-test-results",
    "./gradlew testReport", "./gradlew testUpload",
]


# ``ci`` installs only under npm and bun; in yarn and pnpm it is a package script.
_UNREAD += ["yarn ci", "pnpm ci", "pnpm run ci", "yarn run ci"]
_NO_TESTS += ["npm ci", "bun ci", "npm ci --ignore-scripts"]


@pytest.mark.parametrize("text", _RUNS)
def test_a_test_command_runs_tests(text: str) -> None:
    assert verdict(text) is True


@pytest.mark.parametrize("text", _UNREAD)
def test_an_unread_command_is_null_never_false(text: str) -> None:
    assert verdict(text) is None


@pytest.mark.parametrize("text", _NO_TESTS)
def test_a_command_that_runs_no_tests_is_false(text: str) -> None:
    assert verdict(text) is False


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


def _scan(tmp_path: Path, files: dict[str, str]) -> CiChecksBlock:
    return scan_ci_checks(_write(tmp_path, files))


@pytest.mark.parametrize(("steps", "tests", "basis"), [
    (("uses: actions/checkout@v4", "name: Lint tests", "run: ruff check ."), False, "no_test_command"),
    (("run: npm ci", "run: npm run lint", "run: npx tsc --noEmit"), False, "no_test_command"),
    (("uses: astral-sh/ruff-action@v3",), False, "no_test_command"),
    (("uses: actions/upload-artifact@v4", "uses: dorny/test-reporter@v1", "run: ruff check ."),
     False, "no_test_command"),
    (("run: pytest",), True, "enforced_test"),
    (("run: ruff check .", "run: coverage run -m pytest"), True, "enforced_test"),
    (("run: pytest || true", "run: ruff check ."), False, "not_enforced"),
    (("run: pytest || echo failed",), None, "check_may_pass"),
    (("run: make check",), None, "check_target"),
    (("run: ruff check .", "run: sbt test"), None, "check_target"),
    (("uses: cypress-io/github-action@v6", "run: npm run lint"), None, "check_target"),
    (("uses: pre-commit/action@v3",), None, "check_target"),
    (("run: mvn -DskipTests verify",), False, "no_test_command"),
    (("run: ./gradlew check -x test",), None, "check_target"),
    (("run: ./scripts/test.sh",), None, "script_not_found"),
    (("run: bash -c 'pytest && mypy .'",), None, "check_target"),
])
def test_enforced_test_runs(tmp_path: Path, steps: tuple[str, ...], tests: bool | None, basis: str) -> None:
    block = _scan(tmp_path, _workflow(*steps))
    assert block["enforced_test_runs"] is tests
    assert block["test_basis"] == basis


def test_lint_only_ci_still_runs_a_check(tmp_path: Path) -> None:
    block = _scan(tmp_path, _workflow("run: ruff check ."))
    assert (block["enforced_check_runs"], block["enforced_test_runs"]) == (True, False)


def test_no_ci_reads_false(tmp_path: Path) -> None:
    block = _scan(tmp_path, {"README.md": "x\n"})
    assert (block["enforced_test_runs"], block["test_basis"]) == (False, "no_ci")


def test_an_unread_ci_system_reads_null(tmp_path: Path) -> None:
    block = _scan(tmp_path, {**_workflow("run: ruff check ."), "Jenkinsfile": "pipeline {}\n"})
    assert (block["enforced_test_runs"], block["test_basis"]) == (None, "unread_ci_system")


def test_a_lone_value_under_matrix_is_not_a_run(tmp_path: Path) -> None:
    text = ("lint:\n  parallel:\n    matrix:\n      - SUITE:\n          - behave\n  script:\n"
            "    - ruff check .\n")
    block = _scan(tmp_path, {".gitlab-ci.yml": text})
    assert block["enforced_test_runs"] is False


@pytest.mark.parametrize("model", ["default", "citizen", "handover"])
def test_the_gate_reads_the_test_signal(model: str) -> None:
    assess = Path(__file__).resolve().parents[1] / "levels"
    path = assess / "default.toml" if model == "default" else assess / "profiles" / f"{model}.toml"
    rows = {r["id"]: r for r in load_levels(path)["rows"]}
    criteria = rows["layer-5-ci"]["levels"][0]["criteria"]
    assert [c["signal"] for c in criteria] == ["ci_checks.enforced_test_runs"]


_PY = "[testenv]\ncommands = pytest {posargs}\n"
_LINT_ENV = "[testenv:lint]\ncommands = ruff check .\n"


@pytest.mark.parametrize(("run", "files", "tests"), [
    ("tox", {"tox.ini": "[tox]\nenvlist = lint\n" + _LINT_ENV}, False),
    ("tox", {"tox.ini": "[tox]\nenvlist = py311,py312\n" + _PY + _LINT_ENV}, True),
    ("tox", {"tox.ini": "[tox]\nenvlist = lint\n" + _PY + _LINT_ENV}, False),
    ("tox", {"tox.ini": _PY}, True),
    ("tox -e lint,py312", {"tox.ini": _PY + _LINT_ENV}, True),
    ("tox -e lint,docs", {"tox.ini": _LINT_ENV}, None),
    ("tox -e lint", {"tox.ini": _PY + _LINT_ENV}, False),
    ("tox", {"tox.ini": "[testenv]\ncommands =\n    py311: pytest\n    ruff check .\n"}, None),
    ("tox", {}, None),
    # ignore_outcome: the environment cannot fail the job, its own or inherited.
    ("tox", {"tox.ini": "[testenv]\nignore_outcome = true\ncommands = pytest\n"}, None),
    ("tox -e py312", {"tox.ini": _PY + "[testenv:py312]\nignore_outcome = true\n"}, None),
    ("tox -e py312", {"tox.ini": "[testenv]\nignore_outcome = true\ncommands = pytest\n[testenv:py312]\ndeps = x\n"}, None),
    ("tox -e py312", {"tox.ini": "[testenv]\nignore_outcome = true\ncommands = ruff check .\n"
                                 "[testenv:py312]\nignore_outcome = false\ncommands = pytest\n"}, True),
    ("nox", {"noxfile.py": "import nox\n\n@nox.session\ndef lint(session):\n    session.run('ruff', 'check')\n"}, False),
    ("nox", {"noxfile.py": "import nox\n\n@nox.session\ndef tests(session):\n    session.install('pytest')\n"
             "    session.run('pytest')\n"}, True),
    ("nox", {"noxfile.py": "import nox\nnox.options.sessions = ['lint']\n\n@nox.session\ndef lint(session):\n"
             "    session.run('ruff', 'check')\n\n@nox.session\ndef tests(session):\n    session.run('pytest')\n"}, False),
    # TOXENV / NOXSESSION in the CI file change what a bare run selects: unread.
    ("TOXENV=py tox", {"tox.ini": "[tox]\nenvlist = lint\n" + _PY + _LINT_ENV}, None),
    ("NOXSESSION=lint nox", {"noxfile.py": "import nox\n\n@nox.session\ndef tests(session):\n    session.run('pytest')\n"}, None),
    # nox skips a default=False session on a bare run.
    ("nox", {"noxfile.py": "import nox\n\n@nox.session\ndef lint(session):\n    session.run('ruff', 'check')\n\n"
             "@nox.session(default=False)\ndef tests(session):\n    session.run('pytest')\n"}, False),
    ("nox", {"noxfile.py": "import nox\nX = False\n\n@nox.session(default=X)\ndef tests(session):\n    session.run('pytest')\n"}, None),
    ("nox -s tests", {"noxfile.py": "import nox\n\n@nox.session(default=False)\ndef tests(session):\n    session.run('pytest')\n"}, True),
    ("nox", {"noxfile.py": "import nox\n\n@nox.session\ndef lint(session):\n    if session.posargs:\n"
             "        session.run('pytest')\n"}, None),
])
def test_tox_and_nox_credit_comes_from_the_configuration(
        tmp_path: Path, run: str, files: dict[str, str], tests: bool | None) -> None:
    block = _scan(tmp_path, {**_workflow(f"run: {run}"), **files})
    assert block["enforced_test_runs"] is tests
