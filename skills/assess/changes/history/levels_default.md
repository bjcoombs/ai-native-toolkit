# Default maturity model `version` history

The version history of `version` in `skills/assess/levels/default.toml`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

default-2026.12.01 (5.1.0 release): one change since default-2026.11.30.
- skill-disclosure.1 reads four more skill authoring rules through
  `skill_disclosure.files_breaking` (issue #1894, part of #1850). A skill's `name` is at most
  64 characters of lowercase letters, digits and hyphens without `anthropic` or `claude`
  (`name_format`); its `description` has no first- or second-person pronoun outside code
  spans and quoted phrases (`description_person`); no skill or agent file has a backslash
  path in a link target or code span outside fences (`windows_path`); and no sentence outside
  fences and an "Old patterns" or "Deprecated" section ties an instruction to a month and year
  or an ISO date with before, after, until or as of (`dated_instruction`). A repository whose
  skills break only these rules now reads unmet where it read met. The criteria text is
  unchanged.

default-2026.11.30 (5.0.0 release): 25 changes since default-2026.11.24.
- layer-8-agent-ops.2 reads `agent_ops.summary.agent_work_present` where it read
  `agent_ops.summary.routines_present` (issues #815 and #847). It is true on a tracked file
  under `.claude/workflows/` or `.claude/routines/`, a scheduled workflow that runs an agent,
  or an issue, pull request, review or discussion workflow that runs an agent. The two
  workflow kinds feed one condition, never two. It reads not measured
  (`agent_workflows_unread`) when nothing is found but such a workflow calls a reusable
  workflow in another repository.
- layer-0-instructions.2 reads not measured (no_instruction_claims) with no
  instruction claim checked, and (no_loaded_instructions) with no Claude Code
  file loaded at launch, where it read met (#827, the empty-set rule). The criteria text
  is unchanged; the Layer 0 comment names the rule.
- MAJOR: two hazard rows (issue #828, part of #826), each `polarity = "hazard"` (never
  counted), tagged `behaviour` and naming `blocks = "ci_runs_tests"`, so while either is met
  the `ci_runs_tests` gate does not hold and Step 3 is out of reach. `ci-skip-label` level 1
  reads `ci_hazards.skip_labels gt 0`: a pull request label skips every check job of every GitHub
  Actions workflow that runs a check on pull requests. `ci-test-failures-ignored` level 1 reads
  `ci_hazards.test_failures_ignored gt 0`: a committed file sets Maven to ignore test failures.
  Unknown with `no_pr_checks` and `no_ci_files` when there is nothing to read.
- MAJOR: non-Claude agent configuration (issue #846, part of #826) widens the existing
  `layer-8-agent-ops` conditions and adds none. Level 2's `agent_ops.summary.hooks_present` also
  reads hook events in `.gemini/settings.json`, `.cursor/hooks.json` and Copilot's
  `.github/hooks/*.json`; level 1's `agent_ops.summary.permissions_encoded` also reads VS Code's
  `chat.tools.terminal.autoApprove` rules in `.vscode/settings.json`. A tracked hook file renamed
  with a `.disabled` suffix, while no live hook counts and agent work is not read absent, reads
  level 2 declined, not unmet. The
  instruction-file condition already counted the Copilot, Cursor, Codex and Gemini instruction
  files and is unchanged.
- MAJOR: a `skill-library` row (issue #848, part of #826): level 1 reads
  `skill_library.present eq true`, tagged `agent_context`: at least one committed `SKILL.md`
  with clean frontmatter (a `name` and a `description`) in a known skill location. Unknown
  (`not_a_git_repository`) outside a git repository. It gates no Step.
- MAJOR: two rows (issue #849, part of #826), both tagged `agent_runtime` and `governance` and
  gating no Step. `agent-least-privilege` level 1 reads
  `agent_ops.summary.agent_jobs_least_privilege eq true`: every committed workflow job that runs
  an agent has an effective token scope (its own `permissions:`, else the workflow's) with no
  write scope. `agent-job-write-access` level 1 is the default model's first hazard
  (`polarity = "hazard"`, never counted): `agent_ops.summary.agent_job_write_access gt 0`, an
  agent job with a write scope and no separate job that can write. Both unknown (`no_agent_jobs`) with
  no agent job, and (`agent_job_scope_unread`) when a scope cannot be read and settles nothing.
- MAJOR: one row (issue #850, part of #826), `agent-evals`, tagged `agent_runtime` and
  `behaviour` and gating no Step. Level 1 reads `ci_model_jobs.agent_evals.present eq true`: an
  eval suite folder that names a model (or holds a recorded-response fixture) is run by a
  committed CI file and holds a committed baseline (a snapshot, cached responses, a
  tool-budget file, a baseline or golden file). Unmet with no suite; unknown
  (`eval_ci_unread`) when a baselined suite is not run by any CI file read and a CI file or
  include was not read.
- two AI governance rows (issue #851, part of #826), tagged `governance`, gating no Step.
  `ai-policy-enforced` level 1 reads `ai_governance.enforced eq true`: a GitHub Actions
  workflow on pull requests reads the pull request body or the commit trailers for an AI
  disclosure or attribution marker and turns the check red or labels on it (graded measured,
  counted; unknown with `no_pr_workflows` when no workflow runs on pull requests).
  `ai-policy-declared` level 1 reads `ai_governance.policy_declared eq true`: an `AI_POLICY.md`
  at a fixed path or a disclosure checkbox in a pull request template (graded declared, listed,
  never counted).
- MAJOR: one row (issue #852, part of #826), `docs-kept-true`, tagged `docs` and
  `contracts` and gating no Step. Level 1 reads `doc_staleness.kept_true.present eq true`: a
  committed CI file, directly or through a script or make recipe it runs, regenerates files
  then fails on `git diff --exit-code` or `--quiet`, runs a `verify-<x>` script whose
  `update-<x>` sibling is tracked, or runs doc examples as tests. A masked diff (`|| echo
  changed`) does not count. Unknown (`ci_not_read`) when none is found and a CI file of a
  system the reader does not parse is tracked.
- MAJOR: one row (issue #853, part of #826), `api-compat`, tagged `contracts` and `structure`
  and gating no Step. Level 1 reads `api_compat.present eq true`: a committed CI file,
  directly or through a script, make recipe, Maven or Gradle build or root `package.json`
  script it runs, invokes `apidiff`, `api-extractor run`, `griffe check`, `cargo
  semver-checks`, `buf breaking`, `japicmp` or `revapi` in a form that can turn the job red
  (`apidiff` with an exit check, `japicmp` with a fail flag or setting), or uses
  `cargo-semver-checks-action` or `buf-breaking-action`; or a tracked test pins the public
  exports (`__all__ ==` a literal list of names, an `Object.keys` snapshot) and `ci_checks.enforced_check_runs` is
  true. A tool named only in a build file is declared, never counted. Unknown with
  `tests_not_read` or `ci_not_read` when the CI run cannot be settled.
- MAJOR: two rows (issue #854, part of #826), tagged `structure` and gating no Step.
  `repo-guards` level 1 reads `repo_guards.present eq true`: a CI job on an ordinary trigger
  runs, directly or through a script, make recipe or local action, a lint baseline that a
  tracked command updates, a boundary checker (import-boss, lint-imports, tach check, a
  check-layers or verify-imports script, an architecture test CI runs) or a file-size cap.
  A baseline no CI step reads, a benchmark baseline, a masked line, a GitLab `after_script`
  and an install do not count. `repo-guard-tested` level 1 reads `repo_guards.guard_tested
  eq true`: a guard that is a committed script has a test file named for it that names it;
  it requires `repo-guards.1`, and `repo-guards.1` names it as its `guarded_by` guard. Both
  read unknown (`ci_not_read`, `trigger_unknown`) when a CI file, step or trigger could
  hold a guard the reader cannot settle, and the second reads unknown (`no_guard_script`)
  when every guard is a third-party tool.
- MAJOR: a hazard row, `ci-instructions-unchecked` (issue #857, part of #826),
  `polarity = "hazard"` (never counted), tagged `agent_context` and `governance` and naming
  `blocks = "instructions"`, so while it is met the `instructions` gate does not hold and Step 2
  is out of reach. Level 1 reads `ci_hazards.instructions_unchecked gt 0`: every GitHub Actions
  workflow that runs a check on pull requests filters a tracked instruction file out with
  `paths` or `paths-ignore`. Unknown with `no_pr_checks` when no workflow checks pull requests.
- MAJOR: one hazard row (issue #858, part of #826), `agent-rewrites-instructions`, tagged
  `agent_context` and `agent_runtime`, `polarity = "hazard"` (never counted) and naming
  `blocks = "ci_runs_tests"`, so while it is met the `ci_runs_tests` gate does not hold and
  Step 3 is out of reach. Level 1 reads `agent_ops.summary.agent_instruction_rewrite gt 0`: an
  agent job that can write files while the root `AGENTS.md` or `CLAUDE.md`, a committed
  instruction file, its own workflow and its gh-aw `.lock.yml`, a local reusable workflow or
  local action that workflow runs, or the CODEOWNERS file itself has no CODEOWNERS owner. Unknown under the `agent-job-write-access` codes when nothing settles it.
- MAJOR: a `backlog-ready` row (issue #1324, part of #1318), "Backlog kept agent-ready". Level 1
  reads `backlog_ready.required_form_field`, `untriaged_on_open`, `ready_label_documented` and
  `stale_job_safe` `eq true`, tagged `agent_context` and `governance`; it is `config_text`, so it
  is listed, never counted. Level 2 reads `backlog_ready.first_response_met`, `untriaged_met` and
  `close_open_met` `eq true`, tagged the same; it is platform evidence, graded verified and
  counted. Without `--platform`, or with gh or glab signed out, level 2 is unknown (`no_network`,
  `no_platform_auth`, `unsupported_host`), never unmet. It gates no Step. The three numeric
  metrics (`first_response_median_days`, `untriaged_after_7d_share`, `close_open_ratio`) stay
  block fields but are no longer catalogued as signals, since no criterion reads them.
- `secrets-guard` level 1 reads not measured (`ci_includes_unresolved`), never unmet, when no
  source configures a secrets guard and a GitLab include that could hold a scan was not read
  (issue #1350). This reverses the #1173 decision, which left level 1 unmet there because a
  listed condition moved no count; level 1 now gates Step 3 (#1351), and a gate must not read
  unmet on evidence the scan lacks. `layer-6-coverage` level 1 reads not measured
  (`ci_includes_unresolved`) when no coverage gate is found in the checkout and the GitLab CI
  has a local, project, remote or component include, which the coverage scan does not read. The model comments say so.
- `agent-rewrites-instructions` (issue #1600): level 1 also reads as met when a file a gh-aw
  source's frontmatter `imports:` names, followed to any depth, has no CODEOWNERS owner. The
  model comment and the fix text name the imported files.
- MAJOR: the Steps are cumulative foundations (issue #1641, part of #1351). Each Step names
  what can be delegated and gates on the evidence that makes that delegation safe, keeping
  every gate below it. Step 2, "Supervised agent changes" (was "Supervised agent PRs"):
  `instructions` reads `layer-0-instructions` up to level 2 (was level 1), kept whole: a
  named check command, no failed instruction claim and the 200-line budget. Step 3,
  "Unattended agent changes" (was "Unattended agent PRs"): Step 2 plus `ci_runs_tests`
  (`layer-5-ci.1`), `review` (`layer-7-review.1`), `linters` (`layer-3-linters.1`) and
  `secrets_guard` (`secrets-guard.1`). Step 4, "Autonomous loops": Step 3 plus
  `coverage_gate` (`layer-6-coverage.1`), `wide_review` (`layer-7-review` up to level 2),
  `agent_permissions` (`layer-8-agent-ops.1`) and `boundaries` (`layer-4-architecture.1`).
  `review` stays a Step 3 gate: on a headless run without `--platform` and with no committed
  AI review step it reads not measured, so the run reads "Step 2, Step 3 not measured"
  (#1640), never Step 3 and never a gate not held. No row, criterion or condition changes,
  so no cell moves and the fleet Recount lists no line; every Step move below is the rules'.
  The `citizen` and `handover` profiles take the same Steps and gain the rows their gates
  read (their notes: `1641.profile_citizen.md`, `1641.profile_handover.md`).
- Recount (issue #1641): the Step moves caused only by the rule change, re-scored from the
  stored scans of the invented test fixtures, before -> after.
  `tests/fixtures/fleet_golden`: `grpa/sub/deep/svc2` Step 2 -> Step 1 (`instructions` unmet
  at level 2: no check command named); `grpa/svc1` Step 3 -> "Step 1, Step 2 not measured"
  (`instructions`, `no_instruction_claims`: the file makes no claim to check); `grpb/lib1`
  Step 1, unchanged. The `tests/test_level_tally.py` estate, whose `CLAUDE.md` names
  `make test` and makes one claim: `ci2` Step 3 -> Step 2 (`secrets_guard` unmet; `review`
  and `linters` not measured); `ci0` Step 2, unchanged (no CI); `ci1`, `inc` and `nci` Step 1,
  unchanged. No fixture moves up.
- issue #1643 (part of #1344): every row and Step gains `decides`, the decision its result
  supports, and `blind_to`, what the evidence cannot show and which evidence class would show
  it. Step 3's lines say the scan shows a CI check exists, not that it catches a change that
  stops the code working, and that a configuration-only or test-only repository can reach it
  with little review evidence. Text only: no criterion, condition or gate changes, so no cell
  and no Step moves.
- issue #1644: Step 3's `blind_to` now says "read this Step as a check on files" where it said
  "read its Step". Text only: no criterion, condition or gate changes, so no cell and no Step
  moves.
- issue #1644: Step 4's `blind_to` now reads "Static evidence can show most of these gates" where
  it said "Static evidence shows most gates are in place", which read as a claim about the run.
- layer-0-instructions.2 reads `instruction_claims.failed` as 0, measured, when the
  instruction files make no checkable claim (issue #1695, maintainer decision 2026-11-28):
  a file with no claims has none failed. It still reads not measured, now with the code
  `unchecked_instruction_claims` (was `no_instruction_claims`), when no claim was checked
  but one was found that the repository cannot settle, or an instruction file could not be
  read (`instruction_claims.unchecked` above 0), and on a stored block from before the count.
  The criteria text is unchanged; the Layer 0 comment names the rule
  (`signal_grades.UNCHECKED_SETS`).
- Recount (issue #1695): the Step moves caused only by the rule change, re-scored from the
  stored scans of the invented test fixtures, before -> after, under the default model and
  the `citizen` and `handover` profiles alike. `tests/fixtures/fleet_golden`: `grpa/svc1`
  "Step 1, Step 2 not measured" (`instructions`, `no_instruction_claims`) -> Step 2 (next
  Step 3: `secrets_guard` unmet; `review` and `linters` not measured);
  `grpa/sub/deep/svc2` and `grpb/lib1` Step 1, unchanged (no check command named). The
  `tests/test_level_tally.py` estate is unchanged: its `CLAUDE.md` makes one checked claim.
  `tests/test_assess_fix.py`: the Step 1 fixture reads Step 2 after `--fix` again, as it
  did before #1641. No fixture moves down.
- The `decides` line of the `ci-test-failures-ignored` row is reworded to follow the plain-language
  rules: two sentences, with no -ing noun. No criterion, state, tally or Step changes.
- `layer-5-ci.1` reads `ci_checks.enforced_test_runs` (was
  `ci_checks.enforced_check_runs`), so the `ci_runs_tests` gate needs a CI step that runs
  tests and can fail its job (issue #1775). Repositories with lint-only CI drop: they
  no longer reach Step 3.

default-2026.11.24 (4.0.0 release): two changes, without a bump.
- the Layer 0, Layer 4 and Layer 8 comments name the #922 rules; the criteria text is
  unchanged. layer-0-instructions.2 reads unmet on a named Make target that runs
  nothing, layer-4-architecture.1 on an architecture doc naming one module path, and
  layer-8-agent-ops.2 on settings hooks that run only true, :, exit 0 or nothing.
- a `model-ci-gated` row (issue #1242): level 1 reads `ci_model_jobs.ungated eq 0`, tagged
  `governance`, unknown (`no_model_jobs`) with no model-backed CI job. It gates no Step.

default-2026.11.24 (4.0.0 release): ten changes since default-2026.11.23.
- layer-4-architecture.2 reads stats_summary.loc_by_class.source.p95, the 95th-percentile
  file size of production source only, where it read stats_summary.loc.p95 over every scored
  file (#820). Test, fixture, example, vendored and generated paths (lib/path_classes.py) are
  set aside, so a repository can move either way: many small fixtures no longer hide a large
  source file, and large tests no longer fail clean source. With no source file scored the
  condition reads not measured (no_source_files), where it read no_scored_files.
- `layer-7-review.2` (wide review on merged pull requests) requires `layer-7-review.1` (review
  evidence present), so it cannot be met and counted while review evidence is unmet (#934).
- a `skill-disclosure` row (issue #1045): level 1 reads
  `skill_disclosure.files_breaking eq 0`, tagged `agent_context`, unknown (`no_skill_files`)
  with no skill or agent file. Read per skill unit; it gates no Step.
- a `contributor-files` row (issue #1045): level 1 reads `contributor_files.guide.present`
  and `contributor_files.policy.present` `eq true`,
  tagged `docs`, unknown (`knowledge_base`) for a knowledge base. It gates no Step.
- a `skill-script-tests` row (issue #1045): level 1 reads
  `skill_script_tests.skills_untested eq 0`, tagged `behaviour`, unknown
  (`no_skill_scripts`) with no skill holding a script. Read per skill unit; it gates no Step.
- a `skill-personal-data` row (issue #1045): level 1 reads
  `skill_personal_data.files_with_personal_data eq 0`, tagged `governance`, unknown
  (`no_skill_files`) with no skill or agent file. Read per skill unit; it gates no Step.
- Steps read gates only (issue #1083): the `[[steps]]` tables drop `threshold` (0, 1, 3, 5),
  so a Step needs its gates and nothing else and a condition added to the model never moves
  a Step. A repository held back only by the count now reaches the Step its gates allow.
  A `--levels` model with a `threshold` key fails to load with a message naming the removal.
- A `--levels` model whose Step after 1 adds no gate over the Step below now fails to load
  (issue #1083): with no count threshold, gates are all that tell two Steps apart, so such a
  Step would always be held with the one below. Breaking for custom models; the default
  model adds one gate per Step and is unaffected.
- Row titles name the practice only (issue #1099): "Layer 0: agent instructions" reads
  "Agent instructions", and so on for the nine former layer rows. No row id, condition id,
  gate or criterion changes, so results are the same; only the printed titles move.
- a `secrets-guard` row (issue #1173): level 1 reads `secrets_guard.configured`, level 2
  `secrets_guard.enforcement.present`, both `eq true`, tagged `governance`.

default-2026.11.23 (3.0.0 release): three changes since default-2026.11.22.
- the Layer 0 instructions comment changed with #821; the criterion did not.
- every condition gains "truth" (#843); no criterion, grade or Step changes.
- layer-5-ci.2 reads not measured (no_manifests) on a repository with no
  dependency manifest, where it read met (#927, the empty-set rule). The
  criteria text is unchanged; the Layer 5 comment names the rule.
