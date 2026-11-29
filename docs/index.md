# Map of Content

The navigation index for `ai-native-toolkit`. Every shipped doc in this repo is reachable from here by following links - no directory-walking required. The public landing page is the [GitHub Pages site](https://bjcoombs.github.io/ai-native-toolkit/), served as-is from `docs/index.html`. Start at the [README](../README.md) for the project overview, the [CLAUDE.md](../CLAUDE.md) contract for the rules that govern edits, then use the trails below to reach any agent or skill.

## Subtrees at a glance

| Subtree | Entry doc | What lives there |
|---------|-----------|------------------|
| Skills | [`skills/`](../skills/README.md) | The plugin's skills - the headline `/assess`, `/huddle`, `/deslop`, `/skill-forge`, `/semantic-compress`, plus `/reposync`, `/repostate`, `/fleet`, `/doc-contradictions`, the user-invoked workflows (`/issues`, `/fix-pr`, ...) and the team-orchestration library skills |
| Agents | [Agents](#agents) below | The Six Thinking Hats team that `/huddle` and `/6hats` orchestrate, plus `/assess`'s practice scorer and `/doc-contradictions`'s comparer |
| Docs | this file | Design history, runbooks, and the rendered example SVGs |

## Skills

The auto-discovered skills, each with its own `SKILL.md` base doc. See [`skills/README.md`](../skills/README.md) for the full catalog.

Portable (work in any Claude Code session, also shipped as standalone ZIPs):

- [`/assess`](../skills/assess/SKILL.md) - measure a codebase's readiness for AI agent contributors: a headline Step held by named gates, the gate that blocks the next one, and "Catalogue coverage: N of M measured, V verified" over the maturity model's conditions, with a complexity hotspot SVG, a doc-navigability graph SVG, an evidence waffle, a package map, a doc-drift map and a review strip.
- [`/huddle`](../skills/huddle/SKILL.md) - structured multi-perspective deliberation using Six Thinking Hats with Fibonacci team sizing.
- [`/deslop`](../skills/deslop/SKILL.md) - detect and remove the telltale signs of AI writing. Ships an exhaustive [reference checklist](../skills/deslop/references/full-checklist.md), and the [plain-language rules](../skills/deslop/references/plain-language-rules.yaml) that `/deslop --plain` applies.
- [`/skill-forge`](../skills/skill-forge/SKILL.md) - harden a skill through judge-panel refinement rounds to a 3-tier promotion gate; refined through its own process. Composes the `ab-equivalence` runner for its behavioural equivalence gate.
- [`/semantic-compress`](../skills/semantic-compress/SKILL.md) - optimize LLM-directed instructions while preserving behaviour. Two transforms in one family: **compress** (a local span-level core->pointer pass + an A/B-validated distill loop that produces the smallest behaviourally-equivalent version of a whole document or skill) and **directive-clarity** (rewrites latent-action instructions - bare negations, facts-not-actions, vague pointers - into directives that name the action, validated by a measured directness gain at zero regression). Both transforms compose `ab-equivalence` for the behavioural test. Directive-clarity design docs: [cognitive-ergonomics frame](../skills/semantic-compress/references/cognitive-ergonomics.md), [detection patterns](../skills/semantic-compress/references/directive-clarity-patterns.md), [battle-scar classifier](../skills/semantic-compress/references/battle-scar-classifier.md), [rewrite rules](../skills/semantic-compress/references/directive-clarity-rewrites.md).

Plugin-only (Claude Code, no standalone ZIP):

- [`/reposync`](../skills/reposync/SKILL.md) - bulk-clone and fast-forward sync every GitHub repo you can access across an org, or every GitLab project across your groups, subgroups and shared projects, skipping archived and empty ones. Partial and shallow clones for analysis-only mirrors, `--active-since` to skip dormant repositories, `--porcelain-json` for per-repository metadata.
- [`/repostate`](../skills/repostate/SKILL.md) - read-only org repo state report: open PRs, default-branch CI, security alerts and branch protection per GitHub repo, or open merge requests, the default-branch pipeline, vulnerabilities and protection per GitLab project, reusing `/reposync`'s repo discovery, plus a section of org or group settings (two-factor, push rules, default-branch protection, rulesets).
- [`/fleet`](../skills/fleet/SKILL.md) - run the headless `/assess` signals across every repository under a `/reposync` root or in a list file, writing one counts-only JSON line per repository ([row schema](../skills/fleet/references/repos.schema.json)), then one line per group with each maturity model row's level and the joined `repostate` group settings ([group schema](../skills/fleet/references/groups.schema.json)), a leadership heat map SVG of group levels per maturity model row with `unknown` hatched apart from level 0, and per-team next-steps pages naming each row's unmet criteria and the repositories holding the group back. Each counts-only run is kept in a dated history that `--compare` reads, and `--delete-after` removes each clone once scanned. Deterministic, read-only, a failed repository is a row, not a stopped run. Optional `--label` writes model labels to a separate `labels.jsonl` ([schema](../skills/fleet/references/labels.schema.json)) for display and filtering only.
- [`/doc-contradictions`](../skills/doc-contradictions/SKILL.md) - find documents that contradict each other or the code they describe: clusters the doc set, fans out one read-only Haiku comparer per cluster plus a hub pass, and reports each contradiction with both sides cited as `path:line`. Its [evals](../evals/doc-contradictions/README.md) record the per-case Haiku results.

Team-orchestration library skills (invoked by the workflow skills, not standalone):

- [`marathon`](../skills/marathon/SKILL.md) - parallel agent marathon orchestration: DAG analysis, waves, crash recovery, retrospective. Its [forge report](../skills/marathon/forge/forge-report.md) is a real `/skill-forge` run output, kept as a worked example. Its [flow control](../skills/marathon/references/flow-control.md) rules size the team by merge throughput, and its [flow metrics](../skills/marathon/references/flow-metrics.md) measure whether they worked.
- [`pr-review-merge`](../skills/pr-review-merge/SKILL.md) - the PR review-to-green loop plus smart merge.
- [`ab-equivalence`](../skills/ab-equivalence/SKILL.md) - A/B behavioural equivalence testing: given two document versions and a transfer set, judges per-case equivalence. Composed by `skill-forge` and `semantic-compress`.

`/assess` is itself split into three skills - the orchestrator plus two render-time helpers:

- [`assess`](../skills/assess/SKILL.md) - the orchestrator and practice scorer.
- [`assess-findings`](../skills/assess-findings/SKILL.md) - renders the report from the deterministic `run-context.json` and the practice scorecard.
- [`assess-followup`](../skills/assess-followup/SKILL.md) - the end-of-run offers (open a PR, track the Top 3 Actions, freeze a CI gate), including the [uninstall steps](../skills/assess/references/uninstall.md) that remove what a run wrote.

The deterministic core's command-line entry points are listed in [`skills/assess/scripts/README.md`](../skills/assess/scripts/README.md). Its per-module reference is each module's docstring under `skills/assess/scripts/lib/`, and its seam map, with a link to every long module reference, is [`skills/assess/scripts/lib/README.md`](../skills/assess/scripts/lib/README.md); its test suites are mapped to the modules they pin in [`skills/assess/tests/README.md`](../skills/assess/tests/README.md).

The [glossary](glossary.md) gives the report's words (Step, gate, practice, level, evidence grade and more) in plain English, a sentence or two each.

The [scoring model](../skills/assess/references/scoring-model.md) is the current, decided state of how `/assess` and `/fleet` score a repository, marking what has shipped and what is decided but pending: truth tags, Steps by gates only, and the headline with its catalogue coverage line. It is the page to read before changing the maturity model.

The hotspot score's formula, and why a co-change breadth term was tested and left out, is recorded in the [co-change experiment note](../skills/assess/references/hotspot-cochange-experiment.md).

## User-invoked skills

Slash-command-only skills (`disable-model-invocation: true`): Claude never loads them on its own, only when you type the command. Indexed in [`skills/README.md`](../skills/README.md#user-invoked).

Portable:

- [`/6hats`](../skills/6hats/SKILL.md) - solo Six Hats analysis, an alias for `/huddle` at team size 1.
- [`/understand`](../skills/understand/SKILL.md) - deep understanding mode (nemawashi): exhaustive context-gathering before action.

Personal workflows (opt-in - see [Adapting for your workflow](../README.md#adapting-for-your-workflow)):

- [`/issues`](../skills/issues/SKILL.md) - GitHub-issue marathon: triage open issues, then run agent-ready ones to merge with Agent Teams.
- [`/refine`](../skills/refine/SKILL.md) - backlog refinement on demand: check issues against the definition of ready, then apply only the writes you confirm. Adopting the refiner workflows in another repository: [Backlog refinement](./refine.md).
- [`/fix-pr`](../skills/fix-pr/SKILL.md) - autonomous PR fixing loop: iterates on CI failures and review comments until green.
- [`/fix-develop`](../skills/fix-develop/SKILL.md) - autonomous fix loop for failing CI on the default branch.
- [`/marathon-config-example`](../skills/marathon-config-example/SKILL.md) - reference configuration block for marathon-mode `/issues`.

## Agents

Subagent definitions under `agents/`, invoked by the skills or directly via `Agent(subagent_type=...)`. Claude Code loads every `.md` in `agents/` as an agent, so this list is the catalog and `agents/` holds agent files only. Each carries the frontmatter contract (`name`, `description`, `model`, `color`) documented in [`CLAUDE.md`](../CLAUDE.md).

The Six Thinking Hats team, orchestrated by [`/huddle`](../skills/huddle/SKILL.md) and [`/6hats`](../skills/6hats/SKILL.md), `/assess`'s scorer, and `/doc-contradictions`'s comparer:

- [`white-hat`](../agents/white-hat.md) - facts and evidence.
- [`red-hat`](../agents/red-hat.md) - gut feelings and emotional drivers.
- [`black-hat`](../agents/black-hat.md) - risks and critical analysis.
- [`yellow-hat`](../agents/yellow-hat.md) - benefits and opportunities.
- [`green-hat`](../agents/green-hat.md) - creative alternatives.
- [`blue-hat`](../agents/blue-hat.md) - synthesis and recommendation.
- [`scribe`](../agents/scribe.md) - structures hat output into actionable documentation.
- [`assess-layer-scorer`](../agents/assess-layer-scorer.md) - scores a codebase against the `/assess` practices, one verdict per practice.
- [`doc-contradictions-comparer`](../agents/doc-contradictions-comparer.md) - `/doc-contradictions`'s read-only Haiku comparer: reads one doc cluster and its code, returns contradictions as cited JSON.

## Acceptance-contract workflow

- [`FLOOR.md`](../FLOOR.md) - the constitutional floor: four clauses no automated step may rewrite, enforced by the required `floor enforcement` and `floor self-anchor` checks. Floor changes need the maintainer's out-of-band `floor-signoff` approval.
- [External-anchor proof](./floor-anchor-proof.md) - why the floor checks cannot be silently disarmed.
- [Acceptance contract verification](../skills/README.md#acceptance-contract-verification) - the map of the gates, from start gate to complete gate.
- [`scripts/`](../scripts/README.md) - the repository tooling: the floor-core scripts (what not to touch without sign-off), the acceptance-contract gates and the standalone build. Its tests are mapped in [`scripts/tests/README.md`](../scripts/tests/README.md).
- [Readiness check prompt](../scripts/contract/readiness_check_prompt.md) - the fixed prompt for the one-pass, document-only readiness check.
- [Canary fixtures](../tests/canaries/README.md) - the contract-file format and the ground-truth fixtures the canary harness runs: `known-good` ([spec](../tests/canaries/known-good/spec.md), [contract](../tests/canaries/known-good/contract.md), [expected result](../tests/canaries/known-good/expected_result.md)), `known-good-interactive` ([spec](../tests/canaries/known-good-interactive/spec.md), [contract](../tests/canaries/known-good-interactive/contract.md), [expected result](../tests/canaries/known-good-interactive/expected_result.md)), `vacuous-contract` ([spec](../tests/canaries/vacuous-contract/spec.md), [contract](../tests/canaries/vacuous-contract/contract.md), [expected result](../tests/canaries/vacuous-contract/expected_result.md)) and `jet-fighters` ([PRD](../tests/canaries/jet-fighters/prd.md), [contract](../tests/canaries/jet-fighters/contract.md), [expected result](../tests/canaries/jet-fighters/expected_result.md)).

## Docs

- [What /assess measures](./what-we-measure.md) - every check `/assess` and `/fleet` run: what each reads, whether it needs the network, its counts-only class, the maturity-model conditions organised by truth tag (with the conditions tags share, the Step gates and the requires, guard and equality links), the findings that use it, and how its evidence is graded. Generated by `make catalog`; the machine-readable twin is `skills/assess/references/measures.json`.
- [Check reference page](./checks.html) - the same conditions as browsable cards (rule, why, fix, signal, scan, grade and tags) with a filter, the Steps, grades, findings and scans, and a "Configure the checks" section: owner exclusions, profiles, a custom `--levels` model, `--managed-settings` and the CI regression gate. Generated by `make catalog`; published on [GitHub Pages](https://bjcoombs.github.io/ai-native-toolkit/checks.html).
- [The PDLC toy](./pdlc.html) - an illustration, not a measurement, of gates taking checks off one person's desk in the product development life cycle; published on [GitHub Pages](https://bjcoombs.github.io/ai-native-toolkit/pdlc.html).
- [Build your own practice](./build-your-own-practice.md) - make it yours: copy a maturity model with `levels_new.py`, add one practice (a coverage gate of at least 80), find its signal, run it with `--levels`, read the result, what the format cannot say, and add a check the core does not measure with a practice pack (`--pack`). A test runs its worked example.
- [Contributing: goal](./contributing/goal.md) - the goal every skill and report serves, the three contributor tendencies the guardrails trace to, and the feature test for any change.
- [Contributing: CI and merge gates](./contributing/ci.md) - workflows, branch protection, the type gate, the file-size ratchet, the floor, mutation testing, CodeQL and the coverage floor.
- [Contributing: marathon notes](./contributing/marathon.md) - the reasoning behind the `## Marathon Configuration` values in `CLAUDE.md`: bot reviewers, the claude-review four-state rule, non-blocking checks, the version hot file.
- [Contributing: definition of ready](./contributing/definition-of-ready.md) - when an issue is ready for an agent: the six required sections, the checklist the refinement script (#1320) will parse, and the `needs-triage` and `agent-ready` labels.
- [Contributing: releasing](./contributing/release.md) - cutting the per-marathon release and refreshing the Marketplace listing.
- [Release note: 5.0.0](./release-notes/5.0.0.md) - what a user has to change when moving to 5.0.0.
- [Contributing: standalone skill pipeline](./contributing/standalone-skills.md) - how the standalone ZIPs are built, vendored and marker-transformed.
- [Contributing: /assess architecture](./contributing/assess-architecture.md) - the deterministic core, the inward-only layering, the `.assess/` wiki and the LLM write-back.
- [Windows setup](./windows.md) - the Windows baseline (Git for Windows with Git Bash, Python 3.11+, uv optional), installs, PATH notes and the commands that replace `make setup`, `make check` and `make lint`.
- [Testing a branch locally](./testing-a-branch-locally.md) - run an unmerged branch's `SKILL.md` and scripts as a real plugin against a target repo.
- [Design history](./superpowers/README.md) - the plans and specs behind the skills as they were built.
- [Modernization programme (2026-09)](./design/2026-09-modernization/README.md) - intent, recorded probes, and the eleven workstream specs behind the multi-plugin split.
- [Repository test suite](../tests/README.md) - what the plugin contract suite (`make test-contract`) pins, starting with `test_plugin_contract.py`.
- [Code review instructions](../.github/claude-review-instructions.md) - the guidelines the automated reviewer follows on pull requests.
  - [Review commands](../.github/claude-review/gh-commands.md) - the `gh` calls the reviewer reads on demand: full files, bot threads, the summary comment, inline reviews, thread resolution.
  - [/assess core boundary](../.github/claude-review/assess-core-boundary.md) - the deterministic-core rules the reviewer reads when a diff touches `skills/assess/scripts/`.
- [How to build a narrated skill explainer](./huddle-explainer/README.md) - the repeatable Claude Code + Claude Design + ElevenLabs pipeline, worked through end to end on `/huddle`.

The rendered example SVGs used in the README (the doc-navigability graph and the complexity heatmap before and after the action sweep, the calibration heatmaps, and the Step ladder, evidence waffle, package map, doc-drift map and review strip from a llama.cpp run) live alongside this file in `docs/`.
