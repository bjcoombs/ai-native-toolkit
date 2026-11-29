# Writing the basics for the next gate (`--fix` and `--starter`, issue #1154)

Loaded by `/assess` when the arguments contain `--fix` or `--starter`. Only these two arguments let `/assess` write starter files into the target; every other run writes nothing outside `.assess/` unless an end-of-run offer is accepted, and `/fleet` has no fix path.

- **`--fix`:** run the assessment as usual, then run the fix script on `$REPO_ROOT`. It writes a file for each gate blocking the next Step.
- **`--starter`:** for an empty or new repository, such as one a scaffolding flow just created. Skip the assessment steps and run the script with `--starter`; it writes a file for every gate up to the top Step. Add `--language <name>` and `--check-command "<command>"` when the repository has no source or build file yet, and `--ci github|gitlab` when it has no remote.

<!-- chat-skip:start -->
```bash
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_fix.py" "$REPO_ROOT" --fix
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_fix.py" "$REPO_ROOT" --starter --language python --check-command "pytest"
```
<!-- chat-skip:end -->

The script never pushes on its own: it commits to a local branch and prints the exact command that pushes it and opens the pull request. `--pr` (opt-in) also pushes and opens the pull (merge) request. In an interactive run, offer to open one after the files are written and rerun with `--pr` only after the user says yes; a non-interactive run adds `--pr` only when its caller asked for a pull request. On an `--offline` run, pass `--offline` and never `--pr`: the script refuses the pair, since `--pr` pushes and opens the request over the network. `--json` gives a machine-readable report.

## What it writes

Each file is built from what the repository already has, read by the existing detectors: the dominant language, the check command its build exposes (a test target first, then a check target, then the build's own test command), and its CI system (a tracked GitHub Actions or GitLab CI file, else the `origin` remote's host, else GitHub).

| Gate | File |
|------|------|
| `instructions` | `CLAUDE.md` naming the check command |
| `ci_runs_tests` | `.github/workflows/tests.yml`, or a `tests` job in `.gitlab-ci.yml`; a manual step when no check command is found, or the one found is not read as running tests (a `--check-command` override is written as given) |
| `coverage_gate` | `.github/workflows/coverage.yml`, or a `coverage` job, at 50 percent (pytest-cov, cargo-llvm-cov, c8) |
| guardrail | `.claude/settings.json` with the deny rule, when no permission rule is committed |
| any other gate (`review`, `linters`, `secrets_guard`, `wide_review`, `agent_permissions`, `boundaries`) | no file: the report names the gate's task as a manual step |

It never overwrites a file. An existing one is reported as a conflict, with the text to add by hand. An existing `.gitlab-ci.yml` is left as it is: the job goes in `.gitlab/ci/<name>.yml` and the manual step is the `include:` line.

## Proof and delivery

The script stages the files, reads the Step again and reports, per gate, whether it now holds or the one manual step left: an `include:` line, a check command to name, a coverage threshold for a language with no coverage form it knows, or the task for a gate with no starter file. The `instructions` gate reads `layer-0-instructions` up to level 2: a named check command, no checkable claim that does not hold, and at most 200 lines of always-loaded instruction text. The starter `CLAUDE.md` names the check command and makes no checkable claim, and a file with no claim has none that does not hold, so the gate holds once the file is written. When it does not (a claim the repository contradicts, or one it cannot settle, in a file that was already there), the report says to rerun `/assess`, whose Blocks line names the gate.

When the tree was clean before the run (the assessment's own `.assess/` output aside; it is never committed), it commits the files to a new local `assess/fix-<gate>` branch, leaves the checkout on that branch, and ends its report with the command to push it and open the pull request. On a dirty tree it commits nothing and the files stay staged. With `--pr` it also pushes and opens the pull (merge) request, but only when `gh` or `glab` is authenticated for `origin` and the run started on the default branch's tip. Off that tip, with or without `--pr`, the report says "run from <default> to open a fix PR" and prints no push command, so no other branch's commits reach a fix PR. Relay the report to the user as written.
