# The guided first run (`/assess --tour`, issue #1102)

Loaded by `/assess` when its arguments contain `--tour`. The tour never assesses the user's repository and writes nothing into it. It builds a small sample repository in a new temporary directory, assesses it, walks the newcomer through the report one section at a time, has them make one fix, and re-runs so they see the Step move.

The sample is `tally`, a tiny Python expense ledger with tests, a CI workflow, a lint workflow, an AI review step, a pre-commit secret scan and an `AGENTS.md` that names its check command. It has one deliberate gap: its CI runs `pytest || true`, so a failing test never fails the build. It lands on **Step 2** (an agent makes changes and a person reviews each one), and the one gate between it and **Step 3** is `ci_runs_tests`. The whole sample ships in this skill as one data file, `tour/sample.toml` (each file's content and the history), with its one fix in `tour/fix.patch`; the script is `scripts/assess_tour.py`. It works the same from the plugin and from the standalone skill. The same build gives the same report every time.

## 1. Build and assess the sample

```bash
<!-- chat-replace:tour-build -->
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" build "$(mktemp -d)/tally"
```

`build` prints one JSON line whose `repo` is the sample's absolute path. Shell variables do not carry from one command to the next, so write that literal path into every later command where this page says `<sample>`; never pass an empty or relative path. `run` and `fix` refuse any path that is not the top of a sample `build` made, so they never write into the user's repository.

```bash
<!-- chat-replace:tour-run -->
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" run "<sample>"
```

`run` prints one JSON line: `step` (2), `next_gates` (`["ci_runs_tests"]`) and `report`, the path of the report (`<sample>/.assess/deterministic-report.md`). The Step ladder and the evidence waffle are beside it, in `<sample>/.assess/`. If `build` says the sample is missing, the skill's install is incomplete: say so and stop.

<!-- chat-skip:start -->
**On Windows (PowerShell).** There is no `mktemp`, so build into a new folder under the temp directory, then use the printed `repo` path as above. Every step of the tour takes the same three commands, and git must be on `PATH`:

```powershell
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" build (Join-Path ([IO.Path]::GetTempPath()) "tally-$([guid]::NewGuid().ToString('N').Substring(0, 8))")
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" run "<sample>"
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" fix "<sample>"
```

Without uv, run each as `python "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" ...` with the same arguments, after the one-time install in the skill's Windows section (`networkx` and `grimp` are the tour's only packages).
<!-- chat-skip:end -->

Tell the newcomer in two sentences what is about to happen: a sample repository has been assessed, and you will go through its report a section at a time before they fix one thing in it.

## 2. Walk the report, one section per message

Read the report and show one section per message, quoting its text, then wait for the newcomer to reply before the next. Keep your own words to two or three plain sentences per section. Use the report's words, never a condition id or a layer number.

1. **The summary**: the three lines at the top and the **Start here** line. Say what Step 2 means for them: an agent can open pull requests, and a person has to review each one.
2. **The Step ladder**: the "Where you are on the Steps" section. Give the path of `step-ladder.svg` so they can open it. Point at the "You are here" rung and the highlighted gate above it.
3. **The next gate**: the Next line, then the sample's `.github/workflows/ci.yml`. Show the line `pytest || true` and say why it holds the sample back: CI reports success even when a test fails, so nobody can leave an agent's pull request unwatched.
4. **The evidence**: the "Evidence behind the Step" section and the path of `evidence-waffle.svg`. Say that each square is one practice at one level, that the bordered squares are the gates the Steps read (a gate holds when its square and every square to its left are met, at any grade), that a warn-coloured border marks a gate still blocking the next Step, and that a hatched square was not measured and is never read as a zero.

## 3. Make the fix

Show the fix: delete `|| true` from the last line of `<sample>/.github/workflows/ci.yml` (the comment above it can go too). The same change is in this skill's `tour/fix.patch`. Offer two ways to make it: edit the file themselves, which is the point of the tour, or let you apply the patch. Either way, then run:

```bash
<!-- chat-replace:tour-fix -->
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" fix "<sample>"
```

It commits only the workflow file: their edit if they made one (`"fix": "edited"`) and applies and commits the patch if not (`"applied"`). `"already_fixed"` means the commit is already there. An error means their edit and the patch disagree: show `git -C "<sample>" diff` and help them finish the edit.

## 4. Re-run and see the Step move

```bash
<!-- chat-replace:tour-run -->
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_tour.py" run "<sample>"
```

`step` is now 3 and `next_gates` is `["coverage_gate", "wide_review", "agent_permissions", "boundaries"]`, the four gates Step 4 adds. Show the new top card, whose since line names the gate now in place. Say what Step 3 means: an agent's change can go through without a person watching, because CI now fails when a test fails, and review, a linter and a secrets scan were already in place.

## 5. Close

In two sentences, tell them the next gate on the sample is a coverage gate, and that `/assess` with no arguments runs the same assessment on their own repository. Tell them the sample is in `<sample>` and can be deleted.

A headless run has nobody to walk through the report: run steps 1, 3 (with the patch) and 4 and print both JSON lines.

<!-- chat-skip:start -->
## The sample report in CI

One command builds the sample in a temporary directory and writes its report to a known path; `--fixed` gives the report after the fix:

```bash
cd skills/assess && uv run --locked python scripts/assess_tour.py report --out /tmp/tour-sample-report.md
```

Tests: `tests/test_assess_tour.py` pins the Step, the next gate, the move by exactly one Step and byte-identical reports from two builds.

The `skills/assess pytest` job in `.github/workflows/tests.yml` writes the sample report on every run and uploads it as the `tour-sample-report` artifact. `tests/test_cold_reader.py` is the cold-reader test: it reads only the report's first screen (between the "Generated" line and the first section) and checks that it says where the repository is (the Step and what it means), the one next action and its Start here link, with no jargon outside a glossary link.
<!-- chat-skip:end -->
