# Profile `handover` `version` history

The version history of `version` in `skills/assess/levels/profiles/handover.toml`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

profile-handover-2026.11.30 (5.0.0 release): seven changes since profile-handover-2026.11.23.
- MAJOR: the `handover` profile takes the default model's cumulative Steps (issue #1641, part
  of #1351): Step 2 "Supervised agent changes" gates on `layer-0-instructions` up to level 2,
  Step 3 "Unattended agent changes" adds `ci_runs_tests`, `review`, `linters` and
  `secrets_guard`, and Step 4 adds `coverage_gate`, `wide_review`, `agent_permissions` and
  `boundaries`. The profile gains the rows those gates read, `layer-0-instructions.2`,
  `layer-4-architecture.1`, `layer-7-review.2`, `layer-8-agent-ops.1` and `secrets-guard.1`,
  so "Ready for handover" needs them too.
- issue #1643 (part of #1344): every row and Step gains `decides` and `blind_to` lines. Steps and
  rows with the default model's levels take its lines; a row cut to fewer levels has both lines
  worded for its own levels and the evidence classes they read. Text only: no criterion or gate
  changes, so no practice of the bar and no Step moves.
- issue #1644: Step 3's `blind_to` now says "read this Step as a check on files" where it said
  "read its Step". Text only: no criterion, condition or gate changes, so no cell and no Step
  moves.
- issue #1644: Step 4's `blind_to` now reads "Static evidence can show most of these gates" where
  it said "Static evidence shows most gates are in place", which read as a claim about the run.
- issue #1645 (part of #1344): adds `lead_decisions`, the rows and Steps whose `decides` lines
  open the capability section for the receiving team: CI running the tests, review, the secrets guard, then
  Step 3. Selection only: no criterion or gate changes, so no practice of the bar and no Step moves.
- layer-0-instructions.2 reads `instruction_claims.failed` 0 as met when the instruction
  files make no checkable claim (issue #1695; the rule and the Recount are in
  `1695.levels_default.md`): `grpa/svc1` in `tests/fixtures/fleet_golden` moves from "Step 1,
  Step 2 not measured" to Step 2. The criteria are unchanged.
- `layer-5-ci.1` reads `ci_checks.enforced_test_runs`, as the default model does (issue
  #1775): a linter or type checker alone no longer holds the `ci_runs_tests` gate, so
  repositories with lint-only CI that held the Step
  needing it drop.

profile-handover-2026.11.23: the version this profile shipped with, before it had a history file (#1667).
