# Profile `citizen` `version` history

The version history of `version` in `skills/assess/levels/profiles/citizen.toml`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

profile-citizen-2026.11.30 (5.0.0 release): six changes since profile-citizen-2026.11.24.
- MAJOR: the `citizen` profile takes the default model's cumulative Steps (issue #1641, part of
  #1351): Step 2 "Supervised agent changes" gates on `layer-0-instructions` up to level 2, and
  Step 3 "Unattended agent changes" adds `ci_runs_tests`, `review`, `linters` and
  `secrets_guard`. The profile gains the rows those gates read, `layer-0-instructions.2`,
  `layer-3-linters.1` and `layer-7-review.1`, so its bar needs them too.
- issue #1643 (part of #1344): every row and Step gains `decides` and `blind_to` lines. Steps and
  rows with the default model's levels take its lines; a row cut to fewer levels has both lines
  worded for its own levels and the evidence classes they read. Text only: no criterion or gate
  changes, so no practice of the bar and no Step moves.
- issue #1644: Step 3's `blind_to` now says "read this Step as a check on files" where it said
  "read its Step". Text only: no criterion, condition or gate changes, so no cell and no Step
  moves.
- issue #1645 (part of #1344): adds `lead_decisions`, the rows whose `decides` lines open the
  capability section for the citizen developer: agent instructions, CI running the tests, then the secrets
  guard. Selection only: no criterion or gate changes, so no practice of the bar and no Step moves.
- layer-0-instructions.2 reads `instruction_claims.failed` 0 as met when the instruction
  files make no checkable claim (issue #1695; the rule and the Recount are in
  `1695.levels_default.md`): `grpa/svc1` in `tests/fixtures/fleet_golden` moves from "Step 1,
  Step 2 not measured" to Step 2. The criteria are unchanged. The header names all four
  Step 4 gates this bar does not ask for, and the layer-0-instructions.2 note names the
  claims and the 200-line budget.
- `layer-5-ci.1` reads `ci_checks.enforced_test_runs`, as the default model does (issue
  #1775): a linter or type checker alone no longer holds the `ci_runs_tests` gate, so
  repositories with lint-only CI that held the Step
  needing it drop.

profile-citizen-2026.11.24: the version this profile shipped with, before it had a history file (#1667).
