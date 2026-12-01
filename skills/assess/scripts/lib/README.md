# skills/assess/scripts/lib

Deterministic library modules for the `/assess` engine. No LLM calls anywhere in this
package - every function is a pure transform of filesystem, git, or pre-computed signal
data, with three bounded exceptions. Live platform reads are confined to `gh_cli.py`
(GitHub) and `gitlab_cli.py` (GitLab), which run their CLI through `platform_cli.py`;
the headless runner makes them only under `--platform`. They are optional (they need a github.com or
GitLab remote and an authenticated `gh` or `glab`) and degrade to `available: False`
with a reason, never to a clean result. The opt-in mutation pass's uv
runner (`test_pressure/mutmut3.py`) may fetch mutmut, pytest and the assessed package's
dependencies from the package index on first use, into a scratch environment; it runs
only on explicit consent and degrades to a named `reason`. The `/assess --fix` delivery
(`starter_delivery.py`, #1154) is the one network write: only with the opt-in `--pr`, a clean
tree, an authenticated `gh` or `glab` and a run from the default branch's tip, it pushes a branch and opens a pull (merge) request;
any failed precondition leaves the commit on the local branch, with a named `reason`. The LLM reads
`run-context.json` after the core finishes; it does not call into these modules.

## The assess_core.py -> lib seam

`assess_core.py` is the orchestrator. It imports from almost every module here, calls
each one in sequence, and assembles the results into `run-context.json`. When the
orchestrator grows a new signal, reorganizes the context schema, or changes what data
blocks it needs, the lib modules that supply that data move in the same commit. This
is cohesion by design: the lib modules exist to serve the orchestrator's data contract,
so their shape is coupled to it by construction.

Two modules are the identified co-change hotspots in the git history:

- **`doc_graph.py`** - the foundation for Layer 0 navigability. Both `doc_staleness.py`
  and the understanding analysis in `keyhole_signals.py` depend on its doc->code
  association edges. When the core adds a navigability signal or changes how it
  represents doc reachability, `doc_graph.py` is the first file that moves.

- **`keyhole_signals.py`** - the integration barrier between the individual signal
  modules and the orchestrator. It assembles all five run-context blocks
  (`behaviour`, `documentation`, `understanding`, `runtime`, `structure`) and emits
  the six named derived findings. Because it touches every upstream signal, it
  co-changes with the core on almost every schema or signal-set change.

The seam is narrowing. Every run-context block is declared once in `run/scan_registry.py`
(`SCANS`) and run by one loop, so adding a scan edits its own module, its test, that
table and this file - not `assess_core.py`. The setup steps (scope, artifact directory,
run id, stats and diff, instruction grading, first-flagged map) are entries too; their
adapters live in `run/run_setup.py`, the read-side adapters in `run/core_scans.py`. The
doc-staleness keys and the doc x complexity join joined the table last (#558), so the
core assigns no key by hand. The table only reads: `run/run_publish.py` writes the wiki,
badge and `run-context.json` after the scans (#557), so `build_run_context` has no
file-system side effects and `build_and_publish_run` adds the publish step (#660).

Seeing these two files in the same commit as `assess_core.py` is expected, not a
defect.

The core keeps only the orchestration: `build_run_context` (one `run_scans` call,
writing nothing), `build_and_publish_run` (the same, then the publish call, which
`main` uses), `run_opt_in_mutation` and `main`.
Its helpers live in seven modules, one per seam: `instruction_files.py`
(instruction-file grading), `diff_reliability.py` (cross-run diff trust),
`wiki_state.py` (first-flagged dates and run supersession), `run_wiki.py` (the wiki
pages, index and log for one run), `run/context_blocks.py` (scan results serialised into
run-context blocks), `mutation_cap.py` (the `test_pressure` shape and the Layer 6 cap)
and `run/run_scope.py` (`--scope` and the artifact directory), plus the
`artifact_schema.py` and `assess_method.py` constants. A change to one of these concerns edits its module and
its test; `assess_core.py` moves only when the order of the pipeline or the
run-context key order changes.

## The wider co-change seams (cohesion, not entanglement)

`/assess`'s own hotspot scan flags several directories as historically co-changing:
`skills/assess/scripts`, `skills/assess/scripts/lib`, `skills/assess/tests`,
`skills/assess/tests/fixtures`, and `scripts` (+ `scripts/tests`). That is the static
import map saying "separate directories" while git says "they move together." Here the
coupling is genuine subsystem cohesion, and naming it is the point - so a reader (or an
agent) trusts the boundary deliberately rather than being surprised by the seam:

- **`scripts/lib` modules <-> `skills/assess/tests`.** Each deterministic module is
  pinned by a test in `skills/assess/tests/`, and the contract in `CLAUDE.md` is explicit
  ("Add a test alongside any change to a deterministic module"). So a module and its test
  are *meant* to move in the same commit - the test is the module's behavioural contract,
  not a separable concern. A reviewer seeing `doc_graph.py` and `test_doc_graph.py` in one
  diff is seeing the intended unit of change.
- **`scripts/` (standalone build) <-> `skills/`.** The standalone-skill build under
  `scripts/` vendors and transforms the very skills it packages, so a change to a skill's
  shape and the build that ships it co-change by construction. That seam is documented in
  `docs/contributing/standalone-skills.md`; it is cohesion between a packager and
  the thing it packages, not a leak.
- **The `actions/checkout` pin across `.github/workflows/*`,
  `skills/assess/templates/assess-gate.yml.template` and `README.md`.** The gate the
  skill generates, the repo's own workflows and the README's copy-paste snippet pin the
  same release by commit SHA. Dependabot bumps only the workflow pins, so the template
  and README follow by hand in the same PR. `skills/assess/tests/test_ci_workflow.py`
  fails the build when the template's pin drifts from `.github/workflows/assess-gate.yml`
  or the README.
- **`fleet/fleet_method.py` <-> `checks/core.toml` and `levels.py`.** The fleet stamp's
  `rules_sha256` hashes the loaded `MaturityModel` with a denylist of naming keys
  (`UNHASHED_KEYS`), so a new model key is hashed by default; `collectors` lists each core
  collector's `revision`. A collector whose output in the fleet golden changes must bump its
  `revision`: `tests/test_collector_fingerprints.py` compares the golden against
  `tests/fixtures/fleet_golden/collector_fingerprints.json`, and `make regen` refuses to record
  a changed output under an unchanged revision (#952).
- **`templates/assess-gate.yml` <-> four collectors' `revision`.** `ci_includes.is_toolkit_gate_text`
  compares a GitLab `component:` file with the template's lines below its `---` (#1179), so a
  change to the job body changes what `ci_checks`, `secrets_guard`, `review_automation` and
  `ci_model_jobs` report for a mirror of the gate. The fleet golden has no such mirror, so
  `tests/test_collector_fingerprints.py` does not catch it; instead
  `tests/test_ci_gate_include.py` pins a digest of the body and fails on an edit until the
  four revisions are bumped and the digest re-recorded. Edits to the `spec:` header and its
  input defaults do not trip it.
- **`fleet/fleet_rescore.py` <-> `fleet/fleet_data.py`.** `rescore` rebuilds a stored run's cells and
  roll-ups with `fleet_data`'s own `repo_cells`, `row_roll_up` and `step_fields` (with
  `fleet_data_steps.step_roll_up`), so a
  change to how `build_fleet_data` computes a cell or a unit roll-up moves both.
  `tests/test_fleet_rescore.py::test_rescore_recomputes_the_unit_roll_ups`
  fails when a re-scored run differs from a fresh `build_fleet_data` over the same rows.
- **`history/account_discovery.py` <-> `agent_identity.py`.** The `dependency_bot_hint` evidence
  token reads `agent_identity.is_dependency_bot`, the same test `AuthorMatcher` buckets a
  `dependency_bot` with, so widening `DEPENDENCY_BOT_RULES` moves both the `ai_usage`
  counts and the identities awaiting confirmation. `account_discovery` imports only
  public names from `agent_identity` (#1031).

- **`tracker_evidence.py` <-> `agents/agent_building_vocab.py` and `hosting/merged_sample.py`.**
  The outside-tracker scan (#1710) takes its tracker slugs from the vocabulary's `tracker` kind
  and its client evidence from the `agent_building` block, so a tracker added to `PACKAGES`
  becomes a tracker kind here too; its platform counts read the sample's `title` and
  `headRefName` (`PR_FIELDS`) or GitLab's `title` and `source_branch`, so dropping either from
  the sample's read misses the keys only that field carries and lowers those counts. It types the sample structurally and never
  imports the platform clients, which keeps it an offline scan.

None of these is a refactor task. They are recorded here so the seam is owned: if any is
ever cut, this note is where the intended boundary is written down.

---

## Check manifest whys (#939)

Every check manifest entry says why it matters to an agent. The loader is
`check_manifest.load_manifest` (`manifest/check_manifest.py`); the why rules and accessors are in `manifest/manifest_whys.py`.

| Entry | Where its why lives | Accessor |
|---|---|---|
| condition | `why` (and optional `why_source`) on the condition entry in its fragment, `checks/core/<scan key>.toml` | `manifest_whys.why_of`, `condition_whys` |
| finding | `why` (and optional `why_source`) on the finding entry in its fragment | `manifest_whys.why_of` |
| scan | the `whys` table of the collector that publishes it, keyed by scan name (the keys of its `headless` table); sources in `why_sources` | `manifest_whys.scan_why`, `scan_whys` |
| truth tag | `[tags.<id>] why` in the root manifest, `checks/core.toml` (not a fragment) | `manifest_whys.tag_why` |
| signal | none: a signal entry with `why` is rejected, and the catalog shows the why of each condition it feeds | - |

**Version rule.** `manifest_version = 1` loads with no whys (every accessor returns `""`), and a
version 1 manifest carrying any why, source or `tags` table is rejected. `manifest_version = 2`
(the core) requires every why above, whatever the manifest's `owner`; a missing one is a named
error such as `core/ci_checks.toml entries[4] (core.cond.layer-5-ci.1.enforced_test_runs).why:
required`. A why is 1 to 300 characters and passes `lib.vocabulary` (no banned word, no layer
number). A scan's why may be exactly `exempt: plumbing` only when no row or finding reads the
scan, directly or through another collector's `reads` (a collector's read of its own block does
not count); the catalog renders it "Run plumbing". A custom manifest that moves to version 2
declares the eight truth-tag whys too, under its own root `tags` table; one that stays at
version 1 needs none.

**Where whys are written.** `measures.json` carries `why` and `why_source` on criteria, scans,
findings and tags, and `docs/what-we-measure.md` renders them (`catalog_md`). In the run context,
each `level.conditions[]` entry carries `why`: its criteria's whys in criterion order, each once,
joined by one space (`level_tally.condition_why`), absent for a criterion with no manifest entry;
`/fleet` writes the same in `level.json`. `headline.next_why` holds, for each blocking gate, the
`why` of every condition of the gate's row up to its level that is not met, joined the same way
(`""` with no gate blocker). Each `gap_actions` entry carries the `why` of the scan its `signal`
names, and each `blocker_actions` entry its condition's `why`, with the manifest `fix` of the
condition's criteria as its `action` (#1646), or `Make the <gate> gate hold.` for a condition
whose criteria the manifest does not list. All are static text; counts-only output drops them, since a reader rejoins
them from `measures.json` by id.

---

## Modules by subpackage

Issue #917 moved `lib/` modules into subpackages, one group per pull request. A package
`__init__.py` holds only its docstring, so importing a package imports none of its modules;
`tests/test_self_architecture.py` enforces it. One exception: `test_pressure/__init__.py`,
which predates the rule, is a facade that re-exports its package's names. The shared core
(`run_context_types`, `assess_config`, `artifact_schema`, `assess_method`, `tool_lookup`,
`vocabulary`, `agent_identity` and `fleet_config`) and the modules no group claimed stay at
the root of `lib/`. A moved module keeps its filename.

5.0.0 removed the old-path shims #917 left at `lib/<stem>.py`, and the lazy forwards in
`fleet/__init__.py` and `counts_only/__init__.py` (#1399). Import a module by its package
path (`lib.ci.ci_includes`, `lib.fleet.runner`, `lib.counts_only.content_free`) and run a
script by its file in the package (`python scripts/lib/<pkg>/<stem>.py`).
`tests/test_self_architecture.py` fails if a shim, or an import or patch string that names a
lib path that is not a module, comes back.

- **`agents/`**: what a repository builds with agents and how an agent runs in it, the
  Layer 8 inputs. `agent_identity` is shared core and stays at the root; `agent_consistency`,
  `agent_systems` and `agent_instructions_grader` moved with the `instructions` group. Files: `__init__.py`, `agent_building.py`, `agent_building_vocab.py`, `agent_environment.py`, `agent_harness.py`, `agent_instruction_rewrite.py`, `agent_job_guard.py`, `agent_job_scope.py`, `agent_manifests.py`, `agent_ops.py`, `gh_aw_imports.py`, `harness_settings.py`, `managed_settings.py`.
- **`ci/`**: CI configuration read offline, the `ci` group (#1392, #1393): the committed CI
  files read line by line (continuations, matrices, expressions, triggers), GitLab `include:`
  items resolved offline and the merged line view, and the blocks built from them: CI checks
  and their state, lint gates and lint inputs, model-backed jobs, review automation, merge and review rules kept as code (#856, with
  the strict YAML reader `yaml_tree`) and shared tooling. The step-following modules read what one step runs: the shared CI-step
  follower (`ci_step_follower`, with its path and safe-read half `ci_step_paths` and its make,
  Gradle and Maven readers `ci_build_follower`, #845) that the older followers go through, action inputs,
  composite actions, compound and shell statements, masking and its exemptions, scripts a
  step calls, unsure lines, and the check, lint and type-check command classifier with its
  lint vocabulary, and the test command classifier with its make and just recipe readers
  (`ci_target_tests`, `ci_recipe_files`, #1819) and the step working directory they read from (`ci_workdirs`, #1834). `ci_workflow` emits the gate workflow and moved with the `report` group.
  Files: `__init__.py`, `agent_evals.py`, `api_compat.py`, `apidiff_reraise.py`, `check_command.py`, `ci_action_inputs.py`, `ci_build_follower.py`, `ci_check_state.py`, `ci_checks.py`, `ci_composite.py`, `ci_compound.py`, `ci_continuations.py`, `ci_exempt.py`, `ci_expressions.py`, `ci_hazards.py`, `ci_include_inputs.py`, `ci_include_items.py`, `ci_includes.py`, `ci_job_commands.py`, `ci_kept_types.py`, `ci_lines.py`, `ci_lint_gates.py`, `ci_lint_inputs.py`, `ci_masking.py`, `ci_matrix.py`, `ci_merged_view.py`, `ci_model_jobs.py`, `ci_path_filters.py`, `ci_recipe_files.py`, `ci_scripts.py`, `ci_shell_text.py`, `ci_statements.py`, `ci_step_follower.py`, `ci_step_paths.py`, `ci_target_tests.py`, `ci_test_command.py`, `ci_triggers.py`, `ci_unsure.py`, `ci_workdirs.py`, `disclosure_reader.py`, `disclosure_script.py`, `disclosure_shell.py`, `disclosure_terms.py`, `docs_kept_true.py`, `lint_vocabulary.py`, `merged_ci.py`, `repo_guards.py`, `review_automation.py`, `review_rules.py`, `shared_tooling.py`, `yaml_tree.py`.
- **`complexity/`**: the complexity treemap renderer, `scc` coverage, the Dart scanner and
  the stats sidecar (its rows, cross-run diff and diff reliability), plus the generated- and
  raw-source exclusions they apply. Files: `__init__.py`, `dart_complexity.py`, `diff_reliability.py`, `generated_files.py`, `raw_source.py`, `scc_coverage.py`, `scc_scan.py`, `stats_diff.py`, `stats_rows.py`, `treemap_render.py`.
- **`counts_only/`**: the content-free copy of a run-context and its allow-list: the engine,
  the field rules and their schema, the reason codes it keeps and the typed block shapes a
  default criterion reads. `lib/counts_only.py` became `counts_only/content_free.py`, because
  the package now holds that name. Files: `__init__.py`, `block_shapes.py`, `content_free.py`, `counts_only_rules.py`, `counts_only_schema.py`, `reason_codes.py`.
- **`docs/`** ([README](docs/README.md)): the doc graph and the Layer 0 doc signals: links, claims, ownership,
  provenance, staleness and its generator directives, the doc-to-complexity join and the
  vault queries. `doc_graph` imports `ownership_parser` inside a function, because
  `ownership_parser` imports `doc_graph`. The folder holds two kinds of file: the doc-scan
  modules (`.py`) and every group's long module references (`.md`, one per module, #981).
  Files: `__init__.py`, `doc_adoc.py`, `doc_claims.py`, `doc_complexity_join.py`, `doc_conventions.py`, `doc_directives.py`, `doc_graph.py`, `doc_graph_layout.py`, `doc_graph_rows.py`, `doc_links.py`, `doc_mintlify.py`, `doc_modularity.py`, `doc_ownership.py`, `doc_provenance.py`, `doc_rst.py`, `doc_staleness.py`, `doc_staleness_scale.py`, `doc_versions.py`, `ownership_parser.py`, `parallel_docs.py`, `vault_queries.py`.
- **`fleet/`** ([README](fleet/README.md)): the `/fleet` runner, roll-ups, run history, published fleet schemas and
  diagrams. `lib/fleet.py` became `fleet/runner.py`, because the package now holds that
  name. `fleet_config` and
  `fleet_activity` keep their prefix but are not fleet modules: `fleet_config` is shared core,
  and `fleet_activity` moved with the `history` group. Files: `__init__.py`, `calibration_corpus.py`, `condition_demotion.py`, `condition_effect.py`, `fleet_achievements.py`, `fleet_achievements_runs.py`, `fleet_achievements_schema.py`, `fleet_agent_building.py`, `fleet_cleanup.py`, `fleet_cli_args.py`, `fleet_compare.py`, `fleet_coverage.py`, `fleet_credit.py`, `fleet_data.py`, `fleet_data_schema.py`, `fleet_data_steps.py`, `fleet_data_tags.py`, `fleet_data_units.py`, `fleet_diagrams.py`, `fleet_doc_freshness.py`, `fleet_front.py`, `fleet_group_schema.py`, `fleet_groups.py`, `fleet_hashed.py`, `fleet_heatmap.py`, `fleet_history.py`, `fleet_include_list.py`, `fleet_includes.py`, `fleet_labels.py`, `fleet_learn_from.py`, `fleet_legacy.py`, `fleet_level.py`, `fleet_level_schema.py`, `fleet_maturity.py`, `fleet_method.py`, `fleet_not_measured.py`, `fleet_next_steps.py`, `fleet_opportunities.py`, `fleet_opportunities_section.py`, `fleet_packs.py`, `fleet_page.py`, `fleet_page_assets.py`, `fleet_page_data.py`, `fleet_page_live.py`, `fleet_platform.py`, `fleet_publish.py`, `fleet_publish_session.py`, `fleet_publish_shards.py`, `fleet_radar.py`, `fleet_repo_facts.py`, `fleet_rescore.py`, `fleet_scanner_diff.py`, `fleet_shard.py`, `fleet_shard_index.py`, `fleet_schema.py`, `fleet_slope.py`, `fleet_stamp.py`, `fleet_step_funnel.py`, `fleet_step_lifts.py`, `fleet_step_movement.py`, `fleet_step_targets.py`, `fleet_svg.py`, `fleet_tag_heatmap.py`, `fleet_tag_profile.py`, `fleet_targets.py`, `fleet_targets_import.py`, `fleet_tooling_map.py`, `fleet_trends.py`, `fleet_units.py`, `fleet_view.py`, `fleet_why.py`, `runner.py`.
- **`graph/`**: language import graphs and the static dependency structure built from
  them. The builder registry, `import_graph_builders`, stays at the root: `import_graph`
  imports it inside a function, because each builder imports `import_graph`.
  Files: `__init__.py`, `import_graph.py`, `import_graph_go.py`, `import_graph_python.py`, `import_graph_typescript.py`, `structure_graph.py`.
- **`history/`**: git history primitives and the windows over them, the `history` group
  (#1397): file churn and its rename following, change coupling, the one history-window
  grammar and the anchored window start, the commit anchor, the content paths a commit
  touched, the fleet activity window, AI usage, the merge touch share (concurrency) and the bot and agent account discovery.
  `fleet_activity` keeps its prefix but is not a fleet module (decision 7 on #917).
  Files: `__init__.py`, `account_discovery.py`, `ai_usage.py`, `change_coupling.py`, `commit_anchor.py`, `concurrency.py`, `content_paths.py`, `fleet_activity.py`, `git_churn.py`, `history_window.py`.
- **`hosting/`** ([README](hosting/README.md)): the `gh` and `glab` reads and the platform blocks built from them: the
  shared merged sample, delivery, review reality, GitLab notes and CI lint, and config drift.
  Named `hosting`, not `platform`, because a `lib/platform/` package would shadow the standard
  library's `platform` module for any script run by path from `lib/` (decision 9 on #917).
  `external_ci`, `external_ci_rules`, `gitlab_rules` and `unread_ci` (#884, #928) postdate the
  #917 module map and stay at the root. Files: `__init__.py`, `approval_integrity.py`, `change_controls.py`, `commit_reconcile.py`, `config_drift.py`, `config_snapshots.py`, `delivery.py`, `deploy_controls.py`, `evidence_export.py`, `gh_cli.py`, `github_secret_scanning.py`, `gitlab_ci_lint.py`, `gitlab_cli.py`, `gitlab_include_renames.py`, `gitlab_notes.py`, `issue_outcomes.py`, `issue_outcomes_gitlab.py`, `merged_census.py`, `merged_sample.py`, `org_security_policy.py`, `platform_cli.py`, `review_reality.py`.
- **`instructions/`**: agent instruction files read offline, the `instructions` group (#1394):
  discovery of root, nested and path-scoped files and their scope globs, section placement,
  content and claim checks, the always-loaded budget, the grader and the per-file records it
  scores, the agent systems a repository configures and the consistency between their files,
  the Claude Code configuration and its documented field sets, the guardrails the files
  declare, and the commands they name with the per-repo index those commands resolve against, an offline token count that names its counter, the instruction complexity ratios, and the rules that load together and state opposite things on one subject.
  Files: `__init__.py`, `agent_consistency.py`, `agent_instructions_grader.py`, `agent_systems.py`, `claude_config.py`, `claude_config_fields.py`, `command_index.py`, `command_resolver.py`, `guardrails.py`, `instruction_budget.py`, `instruction_claims.py`, `instruction_complexity.py`, `instruction_contradictions.py`, `instruction_content.py`, `instruction_discovery.py`, `instruction_files.py`, `instruction_globs.py`, `instruction_map.py`, `instruction_map_view.py`, `instruction_placement.py`, `token_counter.py`.
- **`keyhole/`** ([README](keyhole/README.md)): the keyhole-readiness signals and findings, and the Layer 1 liveness
  inputs: accretion, promissory markers, structure drift, hidden coupling, understanding,
  archetype and the Dart and JVM capability entries. `promissory_markers` and
  `accretion_ratchet` also run as scripts: run the moved file,
  `python scripts/lib/keyhole/<stem>.py`. Files: `__init__.py`, `accretion_ratchet.py`, `archetype.py`, `coupling_analysis.py`, `coupling_nesting.py`, `dart_capabilities.py`, `instrumentation_scan.py`, `jvm_capabilities.py`, `keyhole_signals.py`, `liveness_scan.py`, `promissory_markers.py`, `python_regions.py`, `structure_drift.py`, `structure_drift_refs.py`, `understanding_analysis.py`.
- **`manifest/`**: the check manifest loader (`checks/core.toml` and its fragments), its
  structured validation errors, and the `why` rules the loader applies to every entry
  (#939). Files: `__init__.py`, `check_manifest.py`, `check_validation.py`, `manifest_whys.py`.
- **`report/`**: the artefacts a run writes, the `report` group (#1396): the `.assess/` wiki
  pages, their first-flagged state and the per-run wiki update, the badge, the committed
  findings snapshot and the reviews that clear a finding, the evidence check, the gap
  actions, the anomaly flags, the "How this was measured" appendix, the gate workflow and its
  Actions cost estimate, and the measures catalog with its Markdown, HTML, configure and
  truth-tag views. `wiki_writer` and `ci_workflow` locate `templates/` from their own path
  (`parents[3]`). `evidence_check` also runs as a script: run the moved file,
  `python scripts/lib/report/evidence_check.py`. Files: `__init__.py`, `action_identity.py`, `action_scope.py`, `anomaly_detector.py`, `backlog_items.py`, `backlog_reconcile.py`, `backlog_schedule.py`, `backlog_wip.py`, `badge.py`, `blocker_actions.py`, `capability_section.py`, `catalog.py`, `catalog_configure.py`, `catalog_html.py`, `catalog_md.py`, `catalog_tags.py`, `change_controls_report.py`, `ci_workflow.py`, `contradictions_report.py`, `evidence_check.py`, `evidence_header.py`, `findings_snapshot.py`, `gap_actions.py`, `gate_cost.py`, `hotspot_pages.py`, `lead_opening.py`, `measured_appendix.py`, `reviewed_findings.py`, `run_wiki.py`, `structure_drift_report.py`, `wiki_state.py`, `wiki_writer.py`.
- **`run/`**: the scan table and the run around it, the `run` group (#1398): the declared
  scan registry, the scan plan a `--profile` or `--levels` run executes, the bounded scan
  pool and the per-scan timings, the setup and read-side adapters and the publish step, the
  run scope, the blocks serialised into the run context, the degrade helper, the consent
  offers and decline markers, and the headless signals runner with its layer and static
  entries, its published schema and the described scan blocks. `scan_plan`, `scan_pool` and
  `scan_timings` postdate the #917 module map and moved with `scan_registry`, which they
  serve; `unit_pass` (#1382) is one monorepo unit's pass as a function a worker process can
  run. `scan_spec` (#848) is the spec machinery split out of `scan_registry`: `ScanSpec`, `validate`
  and `spec_from_manifest`, re-exported there. `run_setup` and `signals` locate the repository root from their own path
  (`parents[5]`). `signals_schema` also runs as a script: run the moved file,
  `python scripts/lib/run/signals_schema.py`. The `run_context_types*` modules are shared
  core and stay at the root. Files: `__init__.py`, `context_blocks.py`, `core_scans.py`, `decline_markers.py`, `degrade.py`, `headless_layers.py`, `headless_static.py`, `interactivity.py`, `offline.py`, `run_publish.py`, `run_scope.py`, `run_setup.py`, `scan_binding.py`, `scan_block_schemas.py`, `scan_block_schemas_ci_tests.py`, `scan_block_schemas_controls.py`, `scan_block_schemas_tracker.py`, `scan_plan.py`, `scan_pool.py`, `scan_registry.py`, `scan_spec.py`, `scan_timings.py`, `signals.py`, `signals_schema.py`, `unit_pass.py`.
- **`scoring/`**: maturity models and how a run is scored against them, the `scoring` group
  (#1395): the model loader with its condition fields, unknown-path hints and starter copy,
  the input class and grade of each signal a condition reads, the verified tally with its
  per-tag rows and result types, the layer and signal grades, the headline, the action
  conditions and the next-step guidance. `signal_grades` locates `levels/default.toml` from
  its own path (`parents[3]`). Files: `__init__.py`, `action_conditions.py`, `condition_evidence.py`, `decision_lines.py`, `evidence_classes.py`, `gate_words.py`, `hazard_sources.py`, `headline.py`, `instruction_gaps.py`, `layer_grades.py`, `lead_decisions.py`, `level_result_types.py`, `level_signals.py`, `level_tags.py`, `level_tally.py`, `levels.py`, `levels_fields.py`, `levels_hints.py`, `levels_starter.py`, `next_step_guidance.py`, `next_step_guidance_backlog.py`, `next_step_guidance_contracts.py`, `next_step_guidance_guards.py`, `next_step_guidance_hooks.py`, `next_step_guidance_includes.py`, `next_step_guidance_measure.py`, `next_step_guidance_outside.py`, `signal_grades.py`, `step_reading.py`.
- **`test_pressure/`** (predates #917): write-side truth pressure, with a facade
  `__init__.py` that re-exports the package's names. Files: `__init__.py`, `aggregate.py`, `budget.py`, `common.py`, `failure_reason.py`, `heuristics.py`, `importing_suite.py`, `interpreter_fallback.py`, `mutation.py`, `mutmut3.py`, `reason_paths.py`.
- **`testing/`** ([README](testing/README.md)): the Layer 6 test signals outside `test_pressure/`: the coverage gate and
  the readings it combines (coverage activation, CI coverage runs, the root coverage.py
  config), the coverage report, test focus, sibling tests, import credit, the mutation cap
  and refresh, untrusted hotspots, and the evidence-only behaviour-pinning test practices
  (#855). Files: `__init__.py`, `behaviour_pins.py`, `behaviour_pins_manifests.py`, `ci_workdir.py`, `coverage_activation.py`, `coverage_ci.py`, `coverage_codecov.py`, `coverage_gate.py`, `coverage_includes.py`, `coverage_report.py`, `coverage_root_config.py`, `import_credit.py`, `mutation_cap.py`, `mutation_refresh.py`, `sibling_tests.py`, `test_focus.py`, `untrusted_hotspot.py`.

## Module reference

There is no per-module index here: each module documents itself in its own module docstring,
a one-line summary followed by the details (`tests/test_self_architecture.py` enforces it).
A module too long to hold its whole reference within its file-size limit keeps a summary
and points at its own `docs/<module>.md`.

These modules have a long reference. Read the docstring first, then the reference when you
need the detail. A new reference gets a row here: `tests/test_self_architecture.py` fails
on one that is not linked.

| Module | Reference | What it covers |
|---|---|---|
| `lib.ci.api_compat` | [api_compat.md](docs/api_compat.md) | API compatibility tools CI runs, export-pinning tests, the declared-only list and the known limits |
| `lib.ci.check_command` | [check_command.md](docs/check_command.md) | Whether a command line runs tests, lint or a type check |
| `lib.ci.ci_includes` | [ci_includes.md](docs/ci_includes.md) | GitLab CI `include:` items, `extends:` parents and the merged configuration view |
| `lib.ci.ci_model_jobs` | [ci_model_jobs.md](docs/ci_model_jobs.md) | CI jobs that call a model, and the block they produce |
| `lib.ci.docs_kept_true` | [docs_kept_true.md](docs/docs_kept_true.md) | CI checks that keep docs and generated files true, and their limits |
| `lib.ci.repo_guards` | [repo_guards.md](docs/repo_guards.md) | Ratchets and repo-owned guards CI runs, their tests, and their limits |
| `lib.docs.doc_graph` | [doc_graph.md](docs/doc_graph.md) | The doc link graph: orphans, reachability, entry points and link parents |
| `lib.docs.doc_staleness` | [doc_staleness.md](docs/doc_staleness.md) | Doc ownership and churn, provenance, bulk commits, shallow clones and the summary counts |
| `lib.keyhole.keyhole_signals` | [keyhole_signals.md](docs/keyhole_signals.md) | How the signal modules become the five run-context blocks and the named findings |
| `lib.keyhole.liveness_scan` | [liveness_scan.md](docs/liveness_scan.md) | The dead-code, test and runtime inputs to liveness |
| `lib.keyhole.promissory_markers` | [promissory_markers.md](docs/promissory_markers.md) | TODO, deprecation, lint-suppression and disabled-test markers |
| `lib.scoring.levels` | [levels.md](docs/levels.md) | Loading a maturity model and evaluating it from signals |
| `lib.manifest.check_manifest` | [check_manifest.md](docs/check_manifest.md) | The check manifest loader and its schema |
| `lib.testing.coverage_gate` | [coverage_gate.md](docs/coverage_gate.md) | Whether a line-coverage threshold is configured |
| `lib.report.wiki_writer` | [wiki_writer.md](docs/wiki_writer.md) | Writing the `.assess/` wiki pages |

Windows portability (#712, #752): every text-mode `subprocess.run` names
`encoding="utf-8"` (with `errors="replace"`, or `surrogateescape` on every `git ls-files -z` listing, whose paths must
round-trip), and a repo-relative path is rendered with `.as_posix()`, never `str()`.
`tests/test_windows_portability.py` guards all three across every runtime Python tree: each
`skills/*/scripts/` and the repo-level `scripts/`, leaving out `tests/`, `fixtures/` and dot directories.
The fleet run files (`repos.jsonl`, `groups.jsonl`, `run.json`, `compare.json`, `labels.jsonl`,
`doc_freshness.jsonl`, `agent_clusters.json`, `achievements.json`, `condition_effect.json`, `demotions.json`, `fleet-data.json`, the
generated fleet schemas and the next-steps pages) are written with `newline="\n"`, so Windows and
Linux produce the same bytes; the same test checks that every writer in `lib/fleet/`, the `lib/fleet_*.py` modules and
`skills/fleet/scripts/` names `newline`. `promissory_markers` asks `rg` for `--path-separator /`
so its paths are POSIX on Windows too, and `change_coupling` keys and sorts co-change pairs
as POSIX strings, so pair order is the same on every OS (#713). That is the canonical order
`structure_drift` already used, and it changed Linux pair order too: `file_a`/`file_b` now
follow POSIX string order, so `src/foo.py` sorts before `src/foo/bar.py` (`.` < `/`), where
the earlier `Path` ordering compared path parts and put `src/foo/bar.py` first. The windows-latest job
(`.github/workflows/windows.yml`) checks both through `tests/test_fleet_golden.py`.
