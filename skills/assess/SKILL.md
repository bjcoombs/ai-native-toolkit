---
name: assess
description: "Assess a codebase's readiness for AI agent contributors against its maturity model of practices and autonomy Steps, and generate a complexity hotspot SVG treemap (size = LOC, hue = cyclomatic complexity, saturation = recent git churn). TRIGGER when the user types /assess, asks for an AI-readiness review, wants a complexity heatmap or hotspot map, asks 'how complex is this code?', wants migration risk triage, or asks for a codebase snapshot/report. Produces an MD report + SVG that can be opened as a PR in the target repo."
---

# AI Readiness Assessment + Complexity Hotspot

Three artefacts in one pass against a target repo:

1. **Practice assessment** - a deterministic headline (the autonomy Step, the gate that blocks the next one, "Catalogue coverage: N of M measured" and the per-tag strip) over per-practice verdicts across navigability, runtime liveness, code design, linters, architecture tests, CI, coverage, review bots, and AI project management.
2. **Complexity hotspot SVG** - Codecov-style treemap of the code. Size = LOC. Colour = cyclomatic complexity. Saturation = recent git churn. Vivid red = complex AND active = riskiest to change.
3. **Doc navigability SVG** - a node-graph of the docs. Structure = connectivity (centre = entry, rim = unreachable, dashed ring = orphan, solid edge = link, dotted edge = reference); colour = staleness (vivid red = a frozen doc beside churning code = a *lying map*); size = file length. Folds navigability and the decaying-map signal into one artifact.

Both SVGs are colour-blind-safe by default (OrRd ramp, no red-green).

All land as files inside the target repo. The skill always writes them locally; after writing, **ask the user** whether to open a PR in the target repo with the artefacts.

This file is the router: each step below says what to do, what decides it and what to refuse, and names the one reference to read for its detail. Read that reference when you reach the step; every pointer is one level deep.

## The model: truth-pressure, not presence

Score whether each self-description is under **active pressure to stay true**, never whether it exists: a stale-but-present doc scores **at or below absent**. The 9 layers (0-8) run read-side foundation (L0 navigability, L1 liveness), write-side enforcement (L2-L7) and meta (L8 feedback). A detected **knowledge / document base** marks the write-side layers (2-7) **N/A**, never Missing: Missing there is itself a lying verdict, gaps for tests on code the repo does not contain. Detection is the code-file ratio plus a runtime-surface gate (`package.json`, `pyproject.toml`, `go.mod`, `Dockerfile`), so a few helper scripts do not make a KB software; an `assess-archetype:` marker overrides it. The full model, the three write-side tendencies (accretion, unactioned intent, guardrail erosion) and archetype detection: `references/model.md` (relative to this skill dir). Read it before scoring.

<!-- chat-replace:tour-arguments -->
Arguments: **$ARGUMENTS**. **`--tour` (the guided first run):** when the arguments contain `--tour`, skip every step below. Do not assess the current repository. Follow `references/tour.md` (relative to this skill dir) instead: it builds a small sample repository in a temporary directory, walks the report one section at a time, has the newcomer make one fix and re-runs so they see the Step move.

## Step 1: Determine Repo Root and Output Directory

```bash
git rev-parse --show-toplevel   # from the arg path if given, else pwd
mkdir -p "$REPO_ROOT/.assess"
```

Set `$REPO_ROOT` to the result; output goes to `$REPO_ROOT/.assess/`.
- `--fix` or `--starter`: follow `references/fix.md` (relative to this skill dir). They are the only arguments that write starter files into the target, commit to a local `assess/fix-<gate>` branch and never push; only an added `--pr`, which an interactive run asks about first, pushes.
- A directory argument under the repo root scopes the whole run to it (`--scope` to every script, artefacts under `.assess/<slug>/`): `references/monorepo-scoping.md` (relative to this skill dir).
- `--offline`: `gh` and `glab` never start; each block that reads GitHub or GitLab (for example `agent_environment.ci_duration`) reads not measured, never unmet (`docs/what-we-measure.md`, "Network use"); the run skips the mutation offer and every write-back offer but uninstall.
- `--profile NAME`, `--levels FILE`, `--all-scans`, `--offline`, `--pack FILE`, `--period`, `--managed-settings`, and the artefact list: `references/run-options.md` (relative to this skill dir). Pass a profile, levels file or pack to every core run. Never read a block a profile did not run as zero or unmet.
- **Write-protected repo root?** The scripts write `.assess/` into `$REPO_ROOT` as subprocesses, so a guard on your own writes does not stop them. Create a worktree first and run `/assess` from there.

## Step 2: Generate the Code Heatmap + Doc Graph

### The consent lifecycle (read `references/consent-lifecycle.md`)

Steps 2a/2b/2d and the end-of-run offers share one consent model, **specified in full in `references/consent-lifecycle.md` (relative to this skill dir)** - load it before running the offers. Three phases, each a single batched question: Phase 1 tool installs (2a+2b), Phase 3 the mutation pass (2d), Phase 2 the end-of-run write-back offers. A headless/CI run makes **no AskUserQuestion call in any phase**. Decline markers go through `write_decline_marker`, never a bare `touch`; an accepted offer writes no marker. After the core runs, read `.interactive` and `.offers` from `run-context.json` before any Phase 2 or 3 question.

### 2a and 2b: Phase 1 - batched analysis-tool install offer

Detect whether `scc` would help (lizard-sparse repo, not on PATH, not declined) and which dead-code tools fit the languages present, then put every offer into **one AskUserQuestion call** (Install / Skip for now / Skip permanently), the only question before Step 3 unless Step 2d applies. Run the detection commands in every run, headless included; only the question is skipped. Never auto-install; a failed install degrades and never blocks. Headless: ask nothing, install nothing. Credit a tool the build already configures; never re-offer it. For a language not in the table, propose a fitting tool; name what you cannot serve (honest-degrade). The detection commands, the offer table, the question wording and the JVM/Maven `capability_offers` states: `references/tool-offers.md` (relative to this skill dir).

### 2c: Run the treemap, the doc graph and the deterministic core

```bash
# Rotate the prior stats sidecar so the diff has something to compare against next run
if [ -f "$REPO_ROOT/.assess/complexity-stats.json" ]; then
  cp "$REPO_ROOT/.assess/complexity-stats.json" "$REPO_ROOT/.assess/complexity-stats.prior.json" 2>/dev/null || true
fi

# Run the complexity treemap (produces fresh complexity-stats.json)
# (single line: the standalone transform replaces the marker + one following line)
<!-- chat-replace:uv-treemap -->
uv run "${CLAUDE_SKILL_DIR}/scripts/complexity-treemap.py" "$REPO_ROOT" -o "$REPO_ROOT/.assess/complexity-heatmap.svg" --stats "$REPO_ROOT/.assess/complexity-stats.json"

# Run the doc navigability graph (connectivity + staleness in one SVG; feeds Layer 0)
<!-- chat-replace:uv-doc-graph -->
uv run "${CLAUDE_SKILL_DIR}/scripts/doc-graph-svg.py" "$REPO_ROOT" -o "$REPO_ROOT/.assess/doc-graph.svg"

# Run the deterministic core (instruction grading, Claude Code config frontmatter,
# doc link-graph, doc staleness, liveness/dead-code, observability rungs, stats
# diff, wiki files, run-context.json)
# On a headless/CI run (as in Phase 1), append `--non-interactive` so every consent offer records as skipped; a normal interactive /assess omits the flag.
<!-- chat-replace:uv-core -->
uv run --with "ctok==1.4.0; python_version >= '3.12'" "${CLAUDE_SKILL_DIR}/scripts/assess_core.py" "$REPO_ROOT"
# Then render the instruction-file map from run-context.json (a proxy, holds no Step): references/instruction-map.md (relative to this skill dir)
```

On a headless/CI run, append `--non-interactive`; never probe stdin. Append `--managed-settings`, `--period`, `--pack` or `--offline` only when the user asks for it. If a script fails, record "could not be generated - <reason>" in the report and continue. How to embed a diagram with its tooltips: `references/embedding-diagrams.md` (relative to this skill dir). What the treemap filters, the dominance warning's three cases (build artifact, source concentration, reference data), custom excludes, generated-doc provenance and raw-source trees (after an exclude or provenance change, re-run this whole sequence): `references/treemap.md` (relative to this skill dir).

<!-- chat-skip:start -->
#### Windows (PowerShell, no uv)
```powershell
python -m pip install --user networkx grimp lizard==1.23.0 squarify matplotlib numpy  # once, no uv
$REPO_ROOT = git rev-parse --show-toplevel; python "${CLAUDE_SKILL_DIR}/scripts/assess_core.py" "$REPO_ROOT"
```
Run each other `uv run` line in this skill as `python` with the same arguments, dropping any `--with` option and its requirement (the map's tokens then read `estimate_chars_4`). The full PowerShell sequence and the ripgrep lookup (`RG_PATH`, then `PATH`, then the WinGet package folder): `references/windows.md`. Installs, PATH notes and the make-free commands: the [Windows setup guide](../../docs/windows.md).
<!-- chat-skip:end -->

Then read `run-context.json` before scoring: the level result and headline (computed by the core, never by you), `plugin_version`, and the blocks the layers read. Before scoring, act on its `capability_offers` (`references/tool-offers.md` (relative to this skill dir)). When `ai_usage.identities_awaiting_confirmation` is above 0 on an interactive run, list the candidates, ask the human, record the answers (`--confirm` rewrites only the `[identities]` section of `.assess/config.toml`) and re-run the core, following `references/identities.md` (relative to this skill dir); report `ai_usage` from that new run, never assuming the awaiting count is 0. A headless run never asks. Every block and field: `references/run-context.md` (relative to this skill dir); how a Step reads its gates: `references/scoring-model.md` (relative to this skill dir).

### 2d: Phase 3 - the bounded mutation pass (opt-in, kept separate)

Read `jq '.test_focus' "$REPO_ROOT/.assess/run-context.json"`. Only when `test_focus.entries` holds an entry with test evidence (`covered_but_hollow` or `sibling_test_only`); otherwise go to Step 3. Ask it as its **own** question, never batched with Phase 1, framing that **it modifies source files** and runs the test suite, time-boxed, then reverts. Three options, as in Phase 1: **Run mutation analysis**, **Skip for now** (no marker; ask again next run) and **Skip permanently** (`write_decline_marker "$MUT_TOOL"`); a plain "no" is Skip for now. Skip the question on a headless run, on `--offline`, or after a permanent decline unless `reoffer_mutation` is true. When the pass does not run, the report says so and why. On accept, re-run the core with `--opt-in-mutation` and regenerate the heatmap with the survivor overlay. The tool detection, the question, the commands and how the pass runs: `references/mutation-pass.md` (relative to this skill dir).

## Step 3: Score the Layers

**Layer 6 (truth pressure) is capped at Partial when mutation testing did not run.** Read `mutation_not_run_cap` from `run-context.json`: when `applies` is true (the default read-only pass leaves it true - mutation only runs on the opt-in Step 2d accept), Layer 6 **cannot** be scored Present. A Present verdict there claims the suite *proves* behaviour, which only a mutation run substantiates - absent it, the strongest honest verdict is Partial, annotated with `mutation_not_run_cap.annotation` (`truth pressure not yet measured (mutation not run)`). This is enforced deterministically: `assess_finalize.py` refuses a finalize-input whose Layer 6 score exceeds Partial while `mutation_run` is false, so scoring it Present will fail the finalize step, not merely read wrong. The same hold applies when mutation ran on partial evidence only: `mutation_not_run_cap.partial` is true when every mutation group that produced records stopped at the time budget, `applies` stays false (mutation did run), `max_layer6_band` is Partial, and the annotation is `truth-pressure partial (mutation stopped at budget)`; finalize refuses Present here too. One complete group lifts the hold, since its files carry full mutation evidence.

<!-- chat-replace:layer-scorer-delegate -->
Spawn the `assess-layer-scorer` agent (`subagent_type: "assess-layer-scorer"`), passing `REPO_ROOT`. It reads `.assess/run-context.json`, gives every practice a verdict, and returns the per-practice verdicts with evidence and the structured `evidence` list Step 4 re-checks. Hold that scorecard for Step 4.

## Step 3.5: Read Cross-Run Context

Run `jq '.diff, .diff_detail' "$REPO_ROOT/.assess/run-context.json"` before Step 4; skip on a first run, and suppress the "What Changed Since Last Run" section when `diff_reliable` is false. The categories and their wording: `references/cross-run.md` (relative to this skill dir).

## Step 4: Write the Report

<!-- chat-replace:evidence-check -->
**Verify the scorecard's evidence first** - the only point where a false claim can still be kept out of the report. Write the scorer's `evidence` list to `$REPO_ROOT/.assess/.cache/evidence.json` (after `mkdir -p "$REPO_ROOT/.assess/.cache"`), then run the check: `uv run "${CLAUDE_SKILL_DIR}/scripts/lib/report/evidence_check.py" "$REPO_ROOT" "$REPO_ROOT/.assess/.cache/evidence.json" --json "$REPO_ROOT/.assess/.cache/evidence-checked.json"`. It prints `verified N, rejected M` and exits 0 (all hold) or 1 (some rejected); without that line, or with no `evidence-checked.json`, the check did not run - fix it before writing, never read it as a pass. The output's `evidence` replaces the scorer's list in the scorecard handed on; entries under `evidence_rejected` (each with a `reason`) are handed on beside it as the record of refuted claims, never cited as fact. When every entry a layer cited was rejected, re-score that layer yourself from `run-context.json` and its remaining verified entries, not from the scorer's prose. Delete both files once read. Assembling `.assess/assess-report.md` - the scorecard, the snapshots, the verbatim cross-practice findings, the findings where the repository says one thing and does another, and the mandatory Top 3 Actions - is a reusable, mostly-deterministic procedure. It runs as a sub-skill.

<!-- chat-replace:findings-delegate -->
Use the assess-findings skill, handing it the scorecard the layer-scorer returned. It assembles `.assess/assess-report.md` from the data bus plus the scorecard: the verbatim findings section, the findings where the repository says one thing and does another, and the Top 3 Actions (the attention list is mandatory).

Then audit the written report against `references/report.md` (relative to this skill dir): every statement the report must make, gathered from the earlier steps - the top card verbatim, `plugin_version`, agent usage from the re-run, the mutation pass and the Layer 6 ceiling, the hotspot snapshot and the capabilities. When a statement that applies to this run is missing or wrong, edit `.assess/assess-report.md` to add or correct it, then continue to Step 7.5.

## Step 7.5: Finalize the wiki (required)

Write `finalize-input.json` to `$REPO_ROOT/.assess/.cache/` - at minimum `run_id` and `top_action`, plus `layer_scores` (Missing 0.0 / Partial 0.5 / Present 1.0), the verified `evidence`, `hotspot_actions` keyed only by `stats_summary.top_hotspots`, and `actions` - and run:

```bash
<!-- chat-replace:uv-finalize -->
uv run "${CLAUDE_SKILL_DIR}/scripts/assess_finalize.py" "$REPO_ROOT"
```

Finalize refuses, writing nothing, when the input is not honest: `run_id` not copied verbatim from `run-context.json`, a Layer 6 score above 0.5 under `mutation_not_run_cap`, a hotspot not in `stats_summary.top_hotspots`, a condition id the level result does not list, a layer whose every `evidence` entry is rejected, or a missing `## Decisions that lead` opening under a shipped profile. Relay every `finalize: warning:` line. The badge (`.assess/badge.json`) is written by `assess_core.py` from `headline.summary`; finalize never rewrites it, and the input has no badge field. The `actions` array carries every Top 3 row, each with `rank`, `action`, `done_when` and `scope_fence` (`finding` sets its execution mode). The input schema, the badge and the `actions.json` contract: `references/finalize.md` (relative to this skill dir), with the action fields in `references/actions-schema.md` (relative to this skill dir).

## Step 8: End-of-Run Offers

With the report written and the wiki finalized, run the end-of-run offers - open a PR, track the Top 3 Actions, freeze the assessment into a CI gate, the tool-feedback prompt, and the **uninstall** escape hatch (remove everything this run wrote, per `run-context.json .uninstall_instructions_path`). These are batched into Phase 2's single question and honour the non-interactive contract. This is a reusable procedure (akin to `pr-review-merge`), so it runs as a sub-skill.

<!-- chat-replace:pr-delegate -->
Use the assess-followup skill. It runs the write-back offers (PR, issue tracking, freeze-into-CI) plus the tool-feedback prompt and the uninstall offer, reading the written `.assess/assess-report.md` artifact - notably mutating the Top 3 Actions table's `Issue` column in place when the user creates tracking items.
