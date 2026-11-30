# Deterministic Assessment Snapshot: parity-fixture

_Generated <<normalized>>._

**[Step](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#step) 1 of 4: assisted.**

Holding: 0 of 1 Step 2 gates held · 0 of 10 [measured catalogue conditions](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#catalogue-coverage) met, 0 [verified](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#evidence-grade).

Blocks Step 2: the instruction files name 0 check commands.

Since last run: gate changes [not known](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#not-measured); closed actions not known (no baseline is committed yet, and this run's result cannot be recorded as one).

Start here: [Name the command that checks a change, such as `make check`, in an instruction file (0 named)](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/what-we-measure.md#step-gates)

Done when: the next `/assess` run reads that instructions name a check in 200 lines, no claim untrue.

_New to these words? The [glossary](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md) explains [Step](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#step), [gate](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#gate), [practice](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#practice), [level](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#level), [evidence grade](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#evidence-grade) and [truth tag](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/glossary.md#truth-tag) in a sentence or two each._

## Capability by Step and practice

Each Step and practice opens with the decision it supports, then the evidence class and what this run read, then what that evidence cannot show. Practices in place come first.

### Steps

**Step 1 · Assisted**: held.

- Decides: A person writes each change, with help from an agent in the editor. Every repository starts here.
- Evidence: no gates.
- Limits: Step 1 has no gates, so it rests on no evidence. Static evidence of a checked instruction file would show Step 2.

**Step 2 · Supervised agent changes**: the next Step.

- Decides: An agent can make a change while a person watches each step. The instruction file names a check, and its claims hold.
- Evidence (static): 0 of 1 gate held; 1 not held. Gates: `instructions` not held.
- Limits: Static evidence shows the instructions, not that an agent follows them. Practice evidence from reviewed agent changes would show that.

**Step 3 · Unattended agent changes**: not held.

- Decides: An agent can open a change for review with no person watching. CI runs the tests, merged changes show review, a linter runs and secrets are guarded.
- Evidence (static): 0 of 5 gates held; 4 not held, 1 not measured. Gates: `instructions` not held; `ci_runs_tests` not held; `review` not measured; `linters` not held; `secrets_guard` not held.
- Limits: The scan reads whether CI runs a test command, not whether the tests catch a change that stops the code working; runtime evidence from CI outcomes would show that. A configuration-only or test-only repository can reach this Step with little review evidence, so read this Step as a check on files, not earned autonomy.

**Step 4 · Autonomous loops**: not held.

- Decides: Agents can run in loops that start work and carry it to merge. Coverage is gated, most changes are reviewed and approved, agent permissions are committed and boundaries are stated.
- Evidence (static, practice): 0 of 9 gates held; 6 not held, 3 not measured. Gates: `instructions` not held; `ci_runs_tests` not held; `review` not measured; `linters` not held; `secrets_guard` not held; `coverage_gate` not held; `wide_review` not measured; `agent_permissions` not held; `boundaries` not measured.
- Limits: Static evidence can show most of these gates, and practice evidence the review gates. Neither shows how agent loops behave over time; runtime evidence from CI outcomes on agent changes would show that.

### Practices

**Agent instructions**: level 0 of 2.

- Decides: Whether an agent can start work from the repository's own instruction file and check its work with a named command.
- Evidence (static): 2 conditions, met but listed, not counted 1, not held 1.
- Limits: The scan reads the file, not whether agents follow it. Practice evidence from reviewed agent changes would show that.

**Runtime legibility**: level 0 of 2.

- Decides: Whether an agent can see what the running system does, through logs, metrics or traces it can read.
- Evidence (static): 2 conditions, not held 2.
- Limits: The scan finds the wiring in the code, not output from a running service. Runtime evidence would show the signals arrive.

**Code design (module structure)**: level 1 not measured, of 2.

- Decides: Whether the code splits into modules an agent can change one at a time.
- Evidence (static): 2 conditions, not measured 2.
- Limits: The import graph is static evidence. It cannot show coupling through shared data while the code runs, which runtime evidence would show.

**Linters run in CI, suppression cap**: level 0 of 2.

- Decides: Whether CI runs a linter and keeps suppressions few, so style slips stop before review.
- Evidence (static): 2 conditions, not held 1, not measured 1.
- Limits: The scan sees the lint step in the CI file, not its results. Runtime evidence from CI runs would show it stops a change.

**Architecture boundaries and size**: level 1 not measured, of 2.

- Decides: Whether the repository states its module boundaries and keeps source files small enough to read whole.
- Evidence (static): 2 conditions, not measured 2.
- Limits: A stated boundary is static evidence that cannot show changes respect it. Runtime evidence from a boundary check in CI would show that.

**CI and the agent's local check**: level 0 of 2.

- Decides: Whether CI runs tests that can stop the job, with the agent's tools pinned so its local check matches CI.
- Evidence (static): 2 conditions, not held 1, not measured 1.
- Limits: The scan reads whether CI runs a test command, not whether the tests catch a change that stops the code working. Runtime evidence from CI outcomes would show that.

**Coverage gates and truth pressure**: level 0 of 2.

- Decides: Whether a coverage gate is enforced, and whether a mutation run tests that the tests catch changes.
- Evidence (static, runtime): 2 conditions, not held 1, not measured 1.
- Limits: Coverage shows the lines that ran, and the mutation signal shows that a run happened, not its kill rate. Runtime evidence from the mutation results would show that.

**Review on merged pull requests**: level 1 not measured, of 2.

- Decides: Whether merged changes show review, and at level 2 whether most were reviewed and approved.
- Evidence (static, practice): 2 conditions, not measured 2.
- Limits: Static and practice evidence show that a review happened, not how closely the reviewer read. No evidence class reads review depth.

**AI project management**: level 0 of 2.

- Decides: Whether agent permissions are committed, and agent work runs with hooks and routines the repository owns.
- Evidence (static): 2 conditions, not held 2.
- Limits: Static evidence shows the settings files, not what agents did under them. Runtime evidence from agent session logs would show that.

**Documentation freshness**: level 1 not measured, of 2.

- Decides: Whether the docs were updated close in time to the code they describe.
- Evidence (static): 2 conditions, not measured 2.
- Limits: Commit dates are static evidence, and a recently edited doc can still be wrong. Runtime evidence from a doc check in CI would show it agrees with the code.

**Docs and generated files kept true by CI**: level 0 of 1.

- Decides: Whether CI checks that docs and generated files still match their source.
- Evidence (static): 1 condition, not held 1.
- Limits: The scan finds the check in the CI file, not its results. Runtime evidence from CI runs would show it stops a file that drifted.

**API compatibility checked by CI**: level 0 of 1.

- Decides: Whether CI compares each change with the published API before it merges.
- Evidence (static): 1 condition, not held 1.
- Limits: The scan finds the check, not the callers it protects. Runtime evidence from CI runs would show it stops an incompatible change.

**Guardrails stated**: level 1 set aside, of 2.

- Decides: Whether the instruction files state what an agent must not do, for the guardrails the scan looks for.
- Evidence (static): 2 conditions, set aside 2.
- Limits: A stated guardrail is static evidence that cannot show agents keep to it. Practice evidence from reviewed agent changes would show that.

**Cross-agent instruction consistency**: level 1 set aside, of 2.

- Decides: Whether the instruction files for different agents agree and link to one another.
- Evidence (static): 2 conditions, set aside 2.
- Limits: The scan compares the text of the files, not how each agent reads it. Runtime evidence from agent sessions would show they act alike.

**Skill disclosure**: level 1 not measured, of 1.

- Decides: Whether each skill file keeps its detail in separate parts, so an agent reads only what a task needs.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the file layout, not which parts agents load. Runtime evidence from agent sessions would show that.

**Skill script tests**: level 1 not measured, of 1.

- Decides: Whether every skill that ships a script also ships a test for it.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan finds the test files, not whether they pass. Runtime evidence from CI runs would show that.

**Secrets guard**: level 0 of 2.

- Decides: Whether a secrets guard is configured, and at level 2 enforced in CI or by push protection.
- Evidence (static): 2 conditions, not held 2.
- Limits: Static evidence shows the configuration of the guard, not what it caught. Practice evidence from the secret alerts of the platform would show that.

**Personal data in skill text**: level 1 not measured, of 1.

- Decides: Whether skill text is free of personal data such as names and email addresses.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan matches patterns in static evidence and can miss personal data in other forms. Practice evidence from a review of the skill text would show the rest.

**Model-backed CI jobs are gated**: level 1 not measured, of 1.

- Decides: Whether every CI job that calls a model is gated, so an outside pull request cannot start it.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan reads the workflow conditions, not who ran the jobs. Practice evidence from the run history of the platform would show that.

**Agent eval suites run in CI with a baseline**: level 0 of 1.

- Decides: Whether CI runs agent eval suites against a stored baseline.
- Evidence (static): 1 condition, not held 1.
- Limits: The scan finds the eval job, not its scores. Runtime evidence from eval results would show whether agent quality holds.

**Agent jobs run with least privilege**: level 1 not measured, of 1.

- Decides: Whether agent jobs in CI ask only for the permissions they need.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the declared permissions, not what the job used. Runtime evidence from job logs would show that.

**Agent job write access**: hazard not measured.

- Decides: Whether an agent job in CI can write to the repository, a risk to remove or to guard.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the write permission, not whether the agent used it. Runtime evidence from job logs would show that.

**An agent job can rewrite its own instructions**: hazard not measured.

- Decides: Whether an agent job can rewrite its own instructions; while it can, the CI test gate does not hold.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the job could write the files, not that it did. Runtime evidence from job logs would show that.

**A label skips every CI check**: hazard not measured.

- Decides: Whether one label lets a pull request skip every CI check; while it can, the CI test gate does not hold.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan reads the workflow conditions, not how often the label is used. Practice evidence from labelled pull requests would show that.

**CI ignores test failures**: hazard not measured.

- Decides: Whether CI lets a test step end red while the change goes on. While it does, the CI test gate does not hold.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the setting that ignores a red step, not how often it hid one. Runtime evidence from CI runs would show that.

**Pull request checks skip the instruction files**: hazard not measured.

- Decides: Whether pull request checks skip changes to the instruction files; while they do, the instructions gate does not hold.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan reads the CI path filters, not which pull requests changed instructions. Practice evidence from merged pull requests would show that.

**Contributor files**: level 0 of 1.

- Decides: Whether the repository has a contributor guide and a policy file that a new contributor reads first.
- Evidence (static): 1 condition, not held 1.
- Limits: Static evidence shows the files exist, not that they are current or followed. Practice evidence from reviewed changes would show that.

**AI policy enforced on pull requests**: level 1 not measured, of 1.

- Decides: Whether pull requests are checked against the AI use policy of the repository.
- Evidence (static): 1 condition, not measured 1.
- Limits: The scan finds the check, not its results. Runtime evidence from CI runs would show it acts on a pull request.

**AI policy declared**: level 0 of 1.

- Decides: Whether the repository states a policy on AI use for contributors.
- Evidence (static): 1 condition, not held 1.
- Limits: A declared policy is static evidence that cannot show contributors follow it. Practice evidence from merged pull requests would show that.

**Skill library**: level 1 not measured, of 1.

- Decides: Whether the repository keeps a skill library that agents can load for common tasks.
- Evidence (static): 1 condition, not measured 1.
- Limits: Static evidence shows the skills exist, not that agents use them. Runtime evidence from agent sessions would show that.

**Ratchets and repo-owned guards run in CI**: level 0 of 1.

- Decides: Whether CI runs the ratchets and guards the repository owns, such as a limit on file size.
- Evidence (static): 1 condition, not held 1.
- Limits: The scan finds the guard in CI, not what it stopped. Runtime evidence from CI runs would show that.

**Repo-owned guard is itself tested**: level 0 of 1.

- Decides: Whether a guard the repository owns has its own test, so a change to the guard cannot quietly turn it off.
- Evidence (static): 1 condition, not held 1.
- Limits: The scan finds the test of the guard, not whether it passes. Runtime evidence from CI runs would show that.

**Backlog kept agent-ready**: level 0 of 2.

- Decides: Whether the issue backlog is kept ready for agents, with issue forms, triage on open and a documented ready label.
- Evidence (static, practice): 2 conditions, not held 1, not measured 1.
- Limits: Static evidence shows the forms and labels, and practice evidence the response times. Neither shows that a ready issue is clear enough to build.

## Catalogue Coverage

Catalogue coverage: 24 not measured (needs a full run: 1, no agent jobs: 3, no CI file or root pom: 1, no manifests read: 1, no model jobs: 1, no ownership map: 1, no CI check on pull requests: 2, no workflow on pull requests: 1, no remote: 2, no skill files: 2, no skill scripts: 1, no source files: 2, no value read: 2, not a git repository: 1, waits on layer-4-architecture.1: 1, unavailable: 1, the remote's host is not GitHub or a reachable GitLab: 1) · 4 not applicable here (fewer than two agent systems: 2, no configured gate: 2) · model <<normalized>>

By tag: behaviour 0 of 3 (NOT MEASURED: 4) · contracts 0 of 2 · docs 0 of 2 (NOT MEASURED: 2) · structure 0 of 4 (NOT MEASURED: 5) · agent_context 0 of 0 (NOT MEASURED: 5) · agent_runtime 0 of 1 (NOT MEASURED: 4) · governance 0 of 1 (NOT MEASURED: 9) · supply_chain 0 of 0 (NOT MEASURED: 1)

## Where you are on the Steps

In place: Step 1 of 4, Assisted. A person writes each change, with help from an agent in the editor.

[![Where you are on the Steps](./step-ladder.svg)](./step-ladder.svg)

Step 2, Supervised agent changes, opens when instructions name a check in 200 lines, no claim untrue.

## Evidence behind the Step

In place: 0 counted conditions met (0 verified, 0 measured) and 1 listed from config or a declaration.

[![Evidence behind the Step](./evidence-waffle.svg)](./evidence-waffle.svg)

Verified and measured squares count toward catalogue coverage, listed ones are shown but never counted, and hatched ones were not measured, never read as zero. Still blocking Step 2: Agent instructions level 2.

## Practices in place by truth tag

In place: 6 of the 8 truth tags have a measured condition, each shown with the share of its measured conditions met.

[![Practices in place by truth tag](./tag-profile.svg)](./tag-profile.svg)

Each dot is the share of that tag's measured conditions that are met. A condition with several tags counts on each of its rows and once in the tally, and a dashed row was not measured, never read as zero. No earlier run is recorded here, so no earlier dots are drawn.

## Packages and their imports

In place: this run's scans, gathered with no model call.

Not drawn: not measured here: no source files.

## Docs behind their code

In place: this run's scans, gathered with no model call.

Not drawn: no doc maps to code of its own; 1 doc measured against the whole repository is counted, not drawn.

## Review on recent merges

In place: this run's scans, gathered with no model call.

Not drawn: not measured here: no remote.

## Metrics Dashboard

- **Files scored:** 3
- **Total LOC:** 600
- **Complexity profile:** p95 LOC 200 (max 500), p95 CCN 8 (max 20)
- **Churn window:** unavailable

### Top Hotspots

| Path | LOC | CCN | Commits |
|------|-----|-----|---------|
| `src/a.py` | 500 | 20 | 5 |
| `src/b.py` | 80 | 6 | 2 |

## Keyhole Readiness

No structural notes, 0 safe zones.

## Cross-Practice Findings (Keyhole Readiness)

_No cross-practice findings surfaced - no path crossed an axis boundary._

**Opposite rules in instruction files:** none among 0 rules with a code span in 1 file that load together. Rules that disagree in other words, rules with no code span, and documents that disagree with the code need `/doc-contradictions`.

## Changes Since Last Run

_No prior run to compare against - this is the first recorded snapshot._

---

_Deterministic portion of the assessment: headline, metrics, hotspots, and cross-practice findings. The per-practice assessments and prose, and the Top 3 Actions priority narrative require LLM judgement and are written separately._

## How this was measured

In place: over 1 repository, 44 scans were measured everywhere, 25 ran but were not measured everywhere, and 0 were skipped. Every check is described in [docs/what-we-measure.md](https://github.com/bjcoombs/ai-native-toolkit/blob/main/docs/what-we-measure.md). A scan that was skipped, or could not read its input, earns nothing and costs nothing.

### Ran (69)

- `agent_ops`
- `config_drift`
- `review_rules`: not measured in 1 of 1 (git_tracking_unknown)
- `review_reality`: not measured in 1 of 1 (no_remote)
- `delivery`: not measured in 1 of 1 (no_remote)
- `gate_cost_estimate`: not measured in 1 of 1 (no_remote)
- `coverage_gate`
- `units`
- `instruction_claims`
- `claude_config`: not measured in 1 of 1 (unavailable)
- `nested_instructions`
- `agent_harness`
- `agent_environment`
- `shared_tooling`: not measured in 1 of 1 (unavailable)
- `review_automation`: not measured in 1 of 1 (git_tracking_unknown)
- `review_evidence`: not measured in 1 of 1 (no_remote)
- `ci_checks`
- `agent_building`: not measured in 1 of 1 (unavailable)
- `layer_grades`
- `instruction_placement`
- `skill_disclosure`
- `instruction_map`
- `skill_script_tests`
- `skill_personal_data`
- `skill_library`: not measured in 1 of 1 (not_a_git_repository)
- `instruction_contradictions`
- `ci_model_jobs`
- `ci_hazards`
- `repo_guards`
- `behaviour_pins`
- `ai_governance`
- `api_compat`
- `org_security_policy`: not measured in 1 of 1 (no_remote)
- `github_secret_scanning`: not measured in 1 of 1 (no_remote)
- `deploy_controls`: not measured in 1 of 1 (no_remote)
- `change_controls`: not measured in 1 of 1 (no_remote)
- `secrets_guard`
- `backlog_ready`
- `tracker_evidence`: not measured in 1 of 1 (not_a_repo)
- `agent_consistency`
- `ai_usage`: not measured in 1 of 1 (unavailable)
- `agent_outcome`: not measured in 1 of 1 (not_a_repo)
- `concurrency`: not measured in 1 of 1 (not_a_repo)
- `doc_claims`
- `guardrails`
- `structure`: not measured in 1 of 1 (no_source_files)
- `stats_summary`
- `promissory_markers`: not measured in 1 of 1 (unavailable)
- `structure_drift`: not measured in 1 of 1 (no_ownership_map)
- `observability`
- `doc_graph`
- `doc_staleness`
- `archetype`
- `owner_exclusions`
- `contributor_files`
- `unit_readings`
- `diff`
- `dead_code`: not measured in 1 of 1 (unavailable)
- `ancestor_instruction_files`
- `behaviour`: not measured in 1 of 1 (unavailable)
- `documentation`
- `understanding`
- `runtime`
- `derived_findings`
- `coverage_report`: not measured in 1 of 1 (unavailable)
- `test_pressure`
- `test_focus`
- `accretion_ratchet`: not measured in 1 of 1 (unavailable)
- `gap_actions`

### Skipped (0)

- none
