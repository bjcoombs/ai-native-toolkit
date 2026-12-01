# `SIGNALS_SCHEMA_VERSION` history

The version history of `SIGNALS_SCHEMA_VERSION` in `skills/assess/scripts/lib/run/signals.py`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

6 (5.1.0 release): eight changes since 5.
- issue #1750, each `change_controls.branches` entry gains `code_owner_review` (the branch
  requires a code owner's approval, from the rules or classic protection) and
  `code_owners_present` (a CODEOWNERS file on the branch names an owner), each true, false or
  null with a `_reason` code; GitLab reads both null with `not_supported`. Counts-only keeps
  both flags and their reason codes.
- issue #1753, the headless `agent_ops` block gains `agent_jobs[].trusted_author_guard` and
  `summary.agent_job_write_access_guarded` (with its `_reason`), both kept in counts-only
  output. `agent_job_write_access` keeps its meaning: a guarded job still counts.
- issue #1781, `skill_script_tests.skills` entries gain `tested_elsewhere_cut` (a count, kept
  in counts-only output). `skill_script_tests.skills_untested` changes meaning: a test-named
  file outside a `tests`/`test` folder that defines no test is now a script, not a test, so a
  skill can move between tested and untested.
- issue #1790, the headless `ci_hazards` block gains `skip_label_files` and
  `test_failure_files` (repo-relative paths, hashed when hashing is on), splitting
  `ci_hazard_files` by hazard. No signal changes meaning.
- issue #1895, the headless document gains the `instruction_contradictions` scan block (the
  same block as run-context.json: `available`, `files_considered`, `rules_tagged`, `pairs`,
  `pairs_total`, `backstop`). Counts-only keeps the counts, each side's path, line and
  modality, and drops each pair's subject and text. Informational: no condition reads it.
- The headless signals document gains the `instruction_map` block (issue #1896): one record
  per instruction file with its token count and counter, complexity ratios, commits in the
  churn window, load mode and skill disclosure breaks. In counts-only output section headings
  are dropped. Adds a block; no existing signal changes meaning.
- `instruction_map.files` gains `mirrors` (issue #1907), and a mirrored `CLAUDE.md` is listed
  once under its `AGENTS.md`; JSON and YAML files under `references/` are no longer listed.
  In counts-only output `mirrors` is a path list. No existing signal changes meaning.
- The `instruction_map` block's `token_family` (issue #1910) can read
  `estimate_chars_4:ctok_import_error`, `estimate_chars_4:ctok_api_missing` or
  `estimate_chars_4:ctok_count_error` when ctok is installed but could not count, and
  `mixed` at block level when the files were counted by different counters. A ctok reading
  is `ctok_v4.8:<version>`, which counts-only output now keeps. The token counts keep their
  meaning; no existing signal changes meaning.

5 (5.0.0 release): 46 changes since 4.
- the `agent_ops` block gains `agent_workflows` and `agent_workflows_unread`, and its summary
  `scheduled_agent_workflows`, `event_agent_workflows`, `agent_work_present` and
  `agent_work_present_reason` (issues #815 and #847). In counts-only output the workflow
  paths are kept (hashed under `--hash-paths`) and triggers, signs and the reason are kept as
  tokens.
- `doc_staleness` gains `normalisation`, rows gain `measured_code_count` and
  `renamed_children_named`, and `summary` gains `stale_pct_reason` (issue #822). The tokens
  and counts are kept in counts-only output.
- `structure.reason` gains the code `no_builder:<language>` (issue #825): no import-graph builder
  covers the dominant source language. It replaces `no_import_graph_<language>` for languages
  with no builder (Rust, Java, Kotlin, shell and others), which now names only a covered language
  whose builder found nothing to graph. Counts-only output keeps `no_builder:<language>` for a
  language the assess skill recognises, else `unavailable`.
- a new headless block, `ci_hazards` (issue #828): `skip_labels` and `test_failures_ignored`
  (counts, null with a `<leaf>_reason` code) and `ci_hazard_files` (repo-relative paths),
  described in signals.schema.json and repos.schema.json. No existing signal changes meaning.
- `agent_ops.settings` entries gain `tool` (`claude_code`, `gemini`, `cursor`, `copilot`,
  `vscode`) and may now name a non-Claude settings or hook file; `agent_ops.summary` gains
  `hooks_disabled` (issue #846). `agent_ops.summary.hooks_present` and
  `agent_ops.summary.permissions_encoded` change meaning: they also read the other harnesses'
  files. `agent_harness.findings.kind` may be `broad_auto_approve`.
- a new headless block, `skill_library` (issue #848), described in signals.schema.json and
  repos.schema.json. In counts-only output the paths are kept (hashed under `--hash-paths`),
  the counts and `present` are kept and the reason is kept as its code. Adds a block; no
  existing signal changes meaning.
- the headless `agent_ops` block gains `agent_jobs` and four summary fields (issue #849),
  described in signals.schema.json and repos.schema.json. In counts-only output the job id is
  dropped, the path is kept (hashed under `--hash-paths`), the scope, write scopes and reasons
  are kept as tokens and the counts and booleans are kept. Adds fields; no existing signal
  changes meaning.
- the headless `ci_model_jobs` block gains `agent_evals` (issue #850), described in
  signals.schema.json and repos.schema.json. In counts-only output the suite path is kept
  (hashed under `--hash-paths`), the baseline kinds and the reason are kept as tokens and the
  counts and booleans are kept. Adds fields; no existing signal changes meaning.
- a new headless block, `ai_governance` (issue #851): `enforced` (null with `enforced_reason`
  `no_pr_workflows`), `policy_declared`, `disclosure_checkboxes`, and the repo-relative paths
  `enforcing_workflows`, `policy_files`, `template_files` and `opt_out_files`, described in
  signals.schema.json and repos.schema.json. No existing signal changes meaning.
- the headless `doc_staleness` block gains `kept_true` and the row field `kept_true_by`
  (issue #852), described in signals.schema.json and repos.schema.json. In counts-only
  output the CI file and covered paths are kept as paths (hashed under `--hash-paths`), the
  kinds and the reason as tokens, and the counts and booleans as they are.
  `doc_staleness.summary.stale_docs` and `doc_staleness.summary.stale_pct` change meaning: a
  doc in a subtree a CI check keeps true no longer counts as stale (list both in
  `MEANING_CHANGES` at the bump).
- a new headless block, `api_compat` (issue #853): `files_read`, `tools_run`,
  `pinning_tests`, `declared_only`, `present` (null with `present_reason` `tests_not_read` or
  `ci_not_read`), and the `runs`, `pins` and `declared` lists, described in
  signals.schema.json and repos.schema.json. No existing signal changes meaning.
- the headless signals gain the `repo_guards` block (issue #854), described in
  signals.schema.json and repos.schema.json. In counts-only output the CI file, target,
  script and test paths are kept as paths (hashed under `--hash-paths`), the kind, tool,
  trigger and reasons as tokens, and the counts and booleans as they are. No existing signal
  changes meaning (an empty `MEANING_CHANGES` entry at the bump).
- the headless signals gain the `behaviour_pins` block (issue #855), described in
  signals.schema.json. In counts-only output the declaring paths are kept as paths (hashed
  under `--hash-paths`), the practices, arms and reason as tokens. No existing signal changes
  meaning (an empty `MEANING_CHANGES` entry at the bump).
- the headless signals gain the `review_rules` block (issue #856), described in
  signals.schema.json; `review_reality` gains `merge_queue` and `merge_queue_source` under
  `--platform`. In counts-only output the rule and unsettled paths are kept as paths (hashed
  under `--hash-paths`), the arms and the merge queue source as tokens. No existing signal
  changes meaning (an empty `MEANING_CHANGES` entry at the bump).
- the `ci_hazards` block gains `instructions_unchecked` (a count, null with
  `instructions_unchecked_reason` `no_pr_checks`) and `unchecked_instruction_files`
  (repo-relative paths) (issue #857). `ci_hazard_files` also lists the workflows behind the new
  count. No existing signal changes meaning.
- the headless `agent_ops` block gains `agent_instruction_rewrite_files` and
  `summary.agent_instruction_rewrite` with its `_reason` (issue #858). In counts-only output
  the files are kept as paths (hashed under `--hash-paths`), the reason as a token and the
  count as a number. Adds fields; no existing signal changes meaning.
- meaning changes (issue #922): `layer_grades.instruction_presence` gains the token `stub`
  and `layer_grades.instruction_file_present` reads false for it;
  `observability.instrumented.present` and `observability.rung` no longer count a
  dependency alone, and `observability.instrumented.kinds` gains `launcher`;
  `review_evidence.present` reads null (unavailable) for a review app's config file
  alone while `review_reality` is unread.
- The headless signals document gains the concurrency block (issue #985), described in
  signals.schema.json and repos.schema.json: touch share, median files per merge, generated
  churn and registry fan-in over the newest 100 first-parent commits of --window. Adds a
  block; no existing signal changes meaning.
- `stamp.scope` may name several folders or a glob (issue #1110): `assess_signals.py` takes
  `--scope` more than once, or a glob, and the stamp then holds the sorted patterns joined by
  `,`. Counts-only output still writes `set`, or the salted hash under `--hash-paths`.
- `assess_signals.py --pack FILE` (issue #1276) adds a `pack` block to `scans`,
  `{<pack>: {<check>: value}}`: a boolean, a file count or `{available: false}` per check. Absent
  without `--pack`, so such a document is unchanged.
- a new headless block, `backlog_ready` (issue #1322): four booleans, their reason codes kept as
  tokens, and file counts; no path, label or file text leaves the run.
- `backlog_ready` gains the level 2 outcome signals (#1323): `first_response_median_days`,
  `untriaged_after_7d_share`, `close_open_ratio`, `first_response_met`, `untriaged_met`,
  `close_open_met` and the `outcomes` counts. Without `--platform` they read null with
  `no_network`; `backlog_ready` joins `PLATFORM_SCANS`.
- `backlog_ready` gains `first_response_met_reason`, `untriaged_met_reason` and
  `close_open_met_reason` (issue #1324), each beside a null `<x>_met` bool and kept as a token
  under counts-only: the metric's reason, or for `first_response_met` over a measured median
  `window_truncated`, `response_unread` or the new code `response_pending` (issues still
  unanswered could tip the median). The backlog-ready
  condition reports that code where it read `no_value` before.
- `backlog_ready.first_response_met` reads an overdue unanswered issue's wait as at least its age
  so far, where it read it as unbounded on both sides (issue #1324): a fast answer beside one issue
  three days unanswered, with a two-day threshold, is null (`response_pending`), not false.
- `ci_checks.includes[].status` gains `input_ref` (issue #1339): a `$[[ inputs.<name> ]]` ref
  with no value known from the include's `inputs:` or the spec default, read `ref_missing`
  before. A token, kept in counts-only output.
- meaning changes (issue #1350): `secrets_guard.configured` reads null, with the new
  `secrets_guard.configured_reason` `ci_includes_unresolved`, where it read false: no source
  configures a guard and a GitLab include that could hold a scan was not read. This reverses
  #1173's level 1 reading. `coverage_gate.enforced_meets_minimum` reads null, with
  `enforced_basis` `ci_includes_unresolved`, where it read false with `no_gate`: no gate in the
  checkout (or a go.mod or Cargo.toml with no gate, which read `threshold_not_read`) and a GitLab
  local, project, remote or component include, resolved or not, since the coverage scan reads no
  included file. `MEANING_CHANGES` paths: `secrets_guard.configured`,
  `coverage_gate.enforced_meets_minimum`.
- `ci_checks.includes` records gain `rename` (issue #1357): for a `project` or `component`
  include with no clone at its written path, `followed` (read from the clone at the path
  GitLab's API answered under, `--platform` only), `checked` (looked up, no clone at a new path)
  or `not_checked` (offline, or not answered); null for every other include. A token, kept in
  counts-only output.
- `backlog_ready` (issue #1406): a new count, `issue_templates`; the reason codes
  `gitlab_templates` and `gitlab_ci_not_read` give way to `gitlab_ci_unreadable` and
  `gitlab_ci_unsettled`. No path, label or file text leaves the run.
- `agent_consistency.conflicts_reason` and `agent_consistency.unlinked_reason`
  (`fewer_than_two_systems`), and `guardrails.stated_pct_reason` (`no_configured_gates`), beside
  the null signal they explain (issue #1407); kept as tokens in counts-only output.
- `backlog_ready.required_form_field_reason` gains the code `gitlab_template_unreadable`
  (issue #1587), split from `form_unreadable` for a GitLab issue template that could not be read.
- `backlog_ready.close_open_ratio` and `close_open_ratio_reason` were added by #1323 (PR #1588) as
  `close_open_ratio_90d` and `close_open_ratio_90d_reason` and renamed before release (#1591): the
  window is `window_days`, which a team can set, so the name no longer says 90. A run at the
  version before reads `backlog_ready.close_open_ratio` as absent.
- `backlog_ready.first_response_met` reads an unanswered issue younger than
  `first_response_max_days` as waiting at least its age, not 0, so it reads false where it read null
  before; `first_response_median_days` reads `window_truncated`, not `empty_window`, when the capped
  window list dropped issues and none read was answered; `outcomes.truncated` is true on a GitHub
  timeline past its item cap or a full GitLab notes page; a GitHub event with no actor counts as a
  person's response, unless the issue's author is gone too, when the response reads unread (#1591).
- the headless `agent_ops` block gains `agent_instruction_rewrite_unread_files` (issue
  #1608). In counts-only output the files are kept as paths (hashed under `--hash-paths`).
  Adds a field; no existing signal changes meaning.
- `ai_governance.enforced_reason` gains the code `ruby_unread` (issue #1609): no step enforces
  AI disclosure, but a step on a pull request workflow runs Ruby that names an AI marker, and no
  reader reads Ruby, so `enforced` is null. Counts-only output keeps it as a token.
- meaning changes (issue #1618): `agent_ops.settings.allow_count` no longer counts a broad
  entry, the ones `agent_harness` reports as `broad_allow` (a Claude Code `Bash`, `Bash(*)`,
  `Bash(:*)`, `Bash(**)` or `Bash(*:*)` allow) or `broad_auto_approve` (a VS Code auto-approve
  key of `*` or a match-all regex, or `chat.tools.terminal.autoApprove: true`), so
  `agent_ops.summary.permissions_encoded` reads false for a file whose only entry allows
  everything. `MEANING_CHANGES` paths: `agent_ops.settings.allow_count`,
  `agent_ops.summary.permissions_encoded`.
- meaning changes (issue #1621): `agent_ops.managed.sources[].allow_count` no longer counts a
  broad allow (a Claude Code `Bash`, `Bash(*)`, `Bash(:*)`, `Bash(**)` or `Bash(*:*)` rule,
  matched by `harness_settings.is_broad_allow`), as `agent_ops.settings.allow_count` already
  does after issue #1618, so `agent_ops.summary.permissions_encoded` reads false when a managed
  source's only entry allows every shell command. `MEANING_CHANGES` paths: `agent_ops.managed`
  (the sources are a list, which a meaning path cannot step into),
  `agent_ops.summary.permissions_encoded`.
- `review_reality` gains seven approval-integrity counts under `--platform` (issue #1664):
  `independent_approval_count`, `no_independent_approval_count`, `bot_only_approval_count`,
  `stale_approval_count` (null on GitLab), `approved_after_merge_count`,
  `self_merged_unapproved_count` and `bot_authored_count`, each a number of sampled changes or
  null when an account of unknown bot status decides it. Described in signals.schema.json and
  kept as counts in counts-only output. `approved_share` and every other field keep their
  meaning (an empty `MEANING_CHANGES` entry at the bump). Additive.
- The headless signals document gains the change_controls block (issue #1665), described in
  signals.schema.json and repos.schema.json: per branch (the default branch and those named in
  [change_controls] branches), whether a change needs a reviewed pull or merge request, the
  approvals required, last-push approval, stale-approval dismissal, the required status
  checks, force-push and deletion blocks, admin enforcement and bypass actors, read through gh
  or glab on the platform pass. A refused read is null with a reason; GitLab Free approval
  fields read tier_not_enforceable. Adds a block; no existing signal changes meaning.
- The headless signals document gains the deploy_controls block (issue #1666), described in
  signals.schema.json and repos.schema.json: production deployment environments, how many
  need no reviewer and how many let the person who started a deployment approve it, read
  through gh or glab on the platform pass. Adds a block; no existing signal changes meaning.
- The headless signals document gains the change_census block (issue #1668) under
  `--platform --period YYYY-MM-DD..YYYY-MM-DD`, described in signals.schema.json and
  repos.schema.json: every change merged in the absolute period, whether the read was
  complete, how many changes closed no issue, and the approval-integrity counts over that
  population. Without `--period` the block is absent. Adds a block; no existing signal
  changes meaning.
- The headless `change_census` block (issue #1670, under `--platform --period`) gains the
  commit reconciliation, described in signals.schema.json and repos.schema.json:
  `reconciliation_complete`, `reconciliation_incomplete_reason`, `commit_count`,
  `linked_commit_count`, `unlinked_commit_count`, `bot_identity_unlinked_count`,
  `commit_lookups` and `commit_lookup_ceiling`. Each first-parent default-branch commit in the
  period is matched to a merged change into the default branch by its merge commit, else by
  one REST lookup. A commit by an `[identities] bots` account is looked up too, and one no
  change carried stays unlinked, counted again in `bot_identity_unlinked_count`, since anyone
  can set an author address. Past the lookup ceiling, or on an incomplete census or a refused
  read, the linked and unlinked counts read null with a reason.
  Counts-only output keeps the counts and the reason as a token; no SHA is published. Adds
  fields; no existing signal changes meaning.
- meaning changes (issue #1684): a sampled change with no author or no merger login (a
  deleted account, a merge the platform does not attribute) reads unknown for self-merge,
  never "not self-merged". `review_reality.self_merged_share` (and its copy
  `delivery.self_merged_share`) reads null when any sampled change is unknown, and
  `review_reality.self_merged_unapproved_count` reads null when an unknown change has no
  approval by a person. `MEANING_CHANGES` paths: `review_reality.self_merged_share`,
  `review_reality.self_merged_unapproved_count`, `delivery.self_merged_share`.
- `instruction_claims` gains `unchecked` (issue #1695): the claims found that the repository
  could not settle (an enforcement claim with no CI configuration, a count whose directory
  does not exist) plus each instruction file that exists but could not be read. Kept as a
  count in counts-only output. `instruction_claims.failed` changes meaning as the maturity
  model reads it: with `total` 0 and `unchecked` 0 it is a measured 0, where a run at the
  earlier version read it not measured. `MEANING_CHANGES` paths: `instruction_claims.failed`.
- The headless signals document gains the tracker_evidence block (issue #1710), described in
  signals.schema.json and repos.schema.json: the outside issue trackers (jira, linear) the
  repository shows evidence of, each with its evidence kinds (sdk, config, ci, mcp), and how
  many merged changes carry a project key such as ABC-123, from first-parent commit subjects
  and merge branches offline and from the merged sample's titles and head branches on the
  platform pass. Unread counts are null with a reason code; counts-only output drops the key
  families. Adds a block; no existing signal changes meaning.
- meaning changes (issue #1751): `guardrails` no longer counts a `pre_commit` gate whose every
  hook discards its own failure, and `secrets_guard` no longer counts a masked secrets hook.
  New field `guardrails.masked_hooks`. `MEANING_CHANGES` paths: `guardrails.enforced`,
  `guardrails.stated_pct`, `secrets_guard.pre_commit.present`, `secrets_guard.configured`.
- `ci_checks` gains `enforced_test_runs` and `test_basis` (issue #1775). The
  `layer-5-ci.1` condition moves to the new path. `api_compat.present` changes meaning: a
  pinning test counts only when CI runs tests.
  `MEANING_CHANGES` paths: `api_compat.present`. No `ci_checks` path is listed: the two
  new ones are absent from an earlier scan, and the existing ones read as before.

4 (4.0.0 release): one change, without a bump.
- a new network block, `github_secret_scanning` (platform pass only), three booleans.

4 (4.0.0 release): one change, without a bump.
- a new headless block, `ci_model_jobs` (issue #1242): paths dropped in counts-only output or
  hashed under `--hash-paths`, job names dropped, signs, triggers, gates and states kept as
  tokens.

4 (4.0.0 release): 12 changes since 3.
- observability.rung can read differently on unchanged code (issue #823): standard-library
  loggers in production source and the Rust `tracing` / `log` crates now count as
  instrumented, manifest names match whole, and test and fixture paths no longer credit
  instrumentation or a runbook. scans.observability.instrumented gains `kinds`.
- the stamp gains ``scope`` (#866): the folder ``--scope`` measured, repository-relative, null
  for the whole checkout; counts-only output writes ``set`` in its place, or its salted hash
  under ``--hash-paths``, so null always means the whole checkout. ``--units`` adds the ``units`` and ``unit_readings`` blocks (each unit's
  own readings); a unit's folder is dropped in counts-only output, hashed under
  ``--hash-paths`` (privacy class ``hashed_path``). A run without the new flags reads as before.
- the headless `instruction_placement` block gains `est_tokens` on each file record and
  `thresholds.loaded_in_full_min_tokens` (issue #1045), and `loaded_in_full` takes a file
  over 5000 estimated tokens as well as one over 200 lines, most tokens first. Additive.
- a new headless block, `skill_disclosure` (issue #1045), with paths dropped in counts-only
  output or hashed under `--hash-paths`, and rule names kept as tokens.
- new headless blocks `contributor_files` (issue #1045), run after the headless
  `archetype`, and `org_security_policy`, a `--platform` network read (`network` without it);
  paths dropped in counts-only output or hashed under `--hash-paths`.
- a new headless block, `skill_script_tests` (issue #1045), with paths dropped in
  counts-only output or hashed under `--hash-paths`.
- a new headless block, `skill_personal_data` (issue #1045): paths dropped in counts-only
  output or hashed under `--hash-paths`, kinds kept as tokens, no matched text.
- Under `--units`, each `units.units[]` entry gains `kind` (`package`, `skill`, `agents`,
  `commands`; issue #1098), kept as a token in counts-only output. Additive.
- Under `--units`, each `unit_readings.units[]` entry gains `kind` (issue #1098), the unit's
  kind token, kept in counts-only output. Additive.
- scans.ci_checks.includes[].status gains `toolkit_gate` (issue #1152): the toolkit's own
  regression gate template, known to run no project tests; it counts in `resolved_includes`.
- The stamp gains `managed_settings` (issue #1153): whether `--managed-settings` read the
  machine's Claude Code managed settings. The `agent_ops` block gains `managed`,
  `settings[].default_mode`, `summary.permissions_source` and
  `summary.permissions_encoded_reason`, kept as tokens and counts in counts-only output;
  `summary.permissions_encoded` may be null under the option.
- a new headless block, `secrets_guard` (issue #1173): file paths dropped in counts-only
  output or hashed under `--hash-paths`, tool and source tokens kept.

3 (3.0.0 release): one change since 2.
- layer_grades.instruction_file_present reads true, and instructions_grade a letter,
  for a repository whose only instruction files are nested (instruction_presence
  nested_only, issue #821). instruction_file_present, documented as never null before,
  now reads null (with instruction_presence) when there is no root file and the
  nested_instructions scan did not run.
