"""Declared table of run-context scans, and the loop that runs them.

``assess_core.build_run_context`` grew by one import and one assignment per
scan until it was the most complex function in the repository, and the "a
broken scan must never block the assessment" rule held only where the author
remembered to wrap the call. Here a scan is declared once - its run-context
key, its callable, what it reads, how it degrades - and one loop runs the
table, so the degrade wrapper applies by construction and adding a scan does
not edit ``build_run_context``. The shape follows ``_DEAD_CODE_TOOLS`` in
``liveness_scan``: spec entries plus a single driving loop.

Each entry names its key and callable (plus any spread keys and offline callable) in code;
``spec_from_manifest`` reads the rest - ``reads``, ``stage``, ``degrade``, ``gate_reason``,
``label``, ``private``, ``network`` - from the key's collector entry in
``checks/core/<key>.toml`` (#953), so a scan's inputs change with no Python edit.

Each manifest read binds by name to the callable's parameter at its position
(``lib/run/scan_binding.py``, #1049): a reordered ``reads`` list fails the import.

``ScanSpec``, ``validate``, ``spec_from_manifest``, ``pinned_reads``, the stages and the gate
reasons live in ``lib/run/scan_spec.py`` (#848) and are re-exported here; this module keeps
the table and the loop.

The declared table of run-context scans and the loop that runs it. A `ScanSpec` names
the `key`, the callable, the names it `reads` (passed positionally: a core-provided
input from `PROVIDED_INPUTS` or the key of an earlier spec), its `stage`, and whether it
degrades. By default the
value is published as `ctx[key]`; a `private` spec's value (the stats, the diff, a raw
scan result) is kept in the inputs mapping for later specs and never reaches
`run-context.json`; a `spread` spec returns a mapping whose keys, all declared, are
copied into the context in returned order (the 25-key run header, the eleven keyhole
keys), with optional keys simply absent. `run_scans` routes every degrading spec
through `safe` (from `degrade.py`), which turns any exception into
`{"available": False, "reason": ...}` labelled by `label` or the key, so one broken
scan never stops the run; a degraded spread spec marks every key it declares. A spec
opts out only with a `gate_reason` drawn from `GATE_REASONS` (the setup steps, the
invalid-scope usage error, scans that normalise their own failure such as
`test_pressure` and `plugin_version`, and serialisers whose source already degrades);
every other entry degrades, and each reader of its key accepts the marker (#623:
`gap_actions` proposes no coverage action for a failed coverage read, the report and
gate say a failed `excluded_generated` was not disclosed, a failed
`mutation_not_run_cap` keeps Layer 6 capped, and `counts_only` keeps a marker under
a path-keyed or dropped key as `{"available": false}`). `validate` runs at import and raises `ScanRegistryError` on a
duplicate key, an unknown stage, a read that nothing provides, a read of a key
produced at a later stage, a callable that cannot take its declared reads, a spec
both private and spread, or a run-context key written twice, so a mis-declared scan
fails before any run. `run_scans` resolves reads outside the wrapper: an input the
core did not pass raises `ScanRegistryError` and stops the run, while a failure inside
the scan degrades. The core provides the `build_run_context` arguments
(`repo_root`, `requested_scope`, `run_date`, `non_interactive`, and `maturity_model`: the
`--profile` or `--levels` choice, `lib.profiles.ModelChoice`, or None for the default model,
which the `level` and `headline` entries read, #1150; and `packs`, the `--pack` files loaded by
`lib.packs.load_pack` in pass order, empty without the flag, which the `pack_checks` entry
reads, #1273); `scope` (the
absolute `--scope` path, or None), `instruction_files`, `excludes` (the
`(dirs, patterns)` pair from `.assess/config.toml`) and `history_window` (the stats
sidecar's churn window via `git_churn.window_from_churn_label`, or None) and
`fleet_config` (the repository's `[ai_usage]`, `[review]` and `[platform]` sections,
`lib/fleet_config.py`) are setup specs. `build_run_context` makes one `run_scans` call with no stage, which runs the
stages (`setup`, `read_side`, `post_offers`, `final`) in that order and each in table
order (#558). Only `anomalies` relies on its stage, staying the last scan key while
later entries append to the table. The `unit_readings` entry (#863) runs the collectors
the manifest marks `unit_scope` again for each monorepo unit; the module binds that pass
(`unit_readings.bind`) with a lazy table loader and `run_scans`, so the scan module never
imports the registry. A `--profile` or `--levels` run passes `run_scans` a `plan`
(`lib/run/scan_plan.py`, #1268): only its scans run, and each skipped entry leaves the plan's
"not run under <model>" marker where its value would go; the `scan_plan_stamp` entry
publishes the plan as `scan_plan`, and nothing for a full run. `--jobs` above 1 runs each
stage's scans through a bounded thread pool (`lib/run/scan_pool.py`, #1381), each after the
scans it reads, and puts the keys back in table order: the context matches `--jobs 1`.
"""
from __future__ import annotations

import time
from collections.abc import Callable, Iterable, Mapping, MutableMapping
from functools import partial
from typing import Any

import lib.manifest.check_manifest as cm
from lib.run import core_scans as cs
from lib.run import run_setup as rs
from lib.agents.agent_building import scan_agent_building
from lib.instructions.agent_consistency import scan_agent_consistency
from lib.agents.agent_environment import scan_agent_environment
from lib.agents.agent_harness import scan_agent_harness
from lib.agents.agent_ops import scan_agent_ops
from lib.agent_outcome import scan_agent_outcome
from lib.history.ai_usage import scan_ai_usage
from lib.history.concurrency import scan_concurrency
from lib.ci.ci_checks import scan_ci_checks
from lib.instructions.claude_config import scan_claude_config
from lib.hosting.config_drift import scan_config_drift
from lib.run.degrade import safe as safe  # re-exported: callers import it from here
from lib.run.degrade import unavailable
from lib.testing.coverage_gate import detect_coverage_gate
from lib.hosting.delivery import scan_delivery
from lib.external_ci import no_external_ci, read_external_ci
from lib.docs.doc_claims import scan_doc_claims
from lib.report.gate_cost import estimate_gate_cost
from lib.hosting.gitlab_notes import gitlab_note_facts
from lib.instructions.instruction_claims import scan_instruction_claims
from lib.instructions.instruction_files import nested_instruction_surface
from lib.instructions.instruction_placement import scan_instruction_placement
from lib.skill_disclosure import scan_skill_disclosure
from lib.instructions.instruction_map import scan_instruction_map
from lib.secrets_guard import scan_secrets_guard
from lib.backlog_ready_outcomes import scan_backlog_ready_outcomes
from lib.hosting.issue_outcomes import backlog_outcomes, offline_backlog_outcomes
from lib.skill_script_tests import scan_skill_script_tests
from lib.skill_personal_data import scan_skill_personal_data
from lib.skill_library import scan_skill_library
from lib.instructions.instruction_contradictions import scan_instruction_contradictions
from lib.ci.ci_model_jobs import scan_ci_model_jobs
from lib.ci.ci_hazards import scan_ci_hazards
from lib.testing.behaviour_pins import pins_or_unknown
from lib.ci.review_rules import rules_or_unknown
from lib.ci.repo_guards import guards_or_unknown
from lib.ai_governance import scan_ai_governance
from lib.ci.api_compat import scan_api_compat
from lib.pack_checks import IDENTITY_BLOCK, PACK_BLOCK
from lib.pack_checks import collect as collect_packs
from lib.hosting.org_security_policy import scan_org_security_policy
from lib.hosting.github_secret_scanning import scan_github_secret_scanning
from lib.hosting.deploy_controls import scan_deploy_controls
from lib.hosting.change_controls import scan_change_controls
from lib.scoring.layer_grades import scan_layer_grades
from lib.hosting.merged_census import change_census, merged_census, offline_merged_census
from lib.hosting.commit_reconcile import commit_reconciliation
from lib.hosting.merged_sample import merged_sample, offline_merged_sample
from lib.tracker_evidence import scan_tracker_evidence
from lib.hosting.gitlab_ci_lint import no_merged_ci, read_merged_ci
from lib.hosting.gitlab_include_renames import no_include_renames, read_include_renames
from lib.instructions.guardrails import scan_guardrails
from lib.ci.review_automation import review_evidence, scan_review_automation
from lib.hosting.review_reality import review_reality_from_sample
from lib.ci.shared_tooling import scan_shared_tooling
from lib.manifest.check_manifest import core_manifest
from lib.run.scan_plan import ScanPlan
from lib.run import scan_pool
from lib.run.scan_timings import record, timed, timings_block
from lib.unit_levels import READS as UNIT_LEVEL_READS
from lib.unit_readings import OWN_READS as UNIT_OWN_READS
from lib.unit_readings import UNIT_EXTERNAL_READS, UnitTable, unit_table
from lib.unit_readings import bind as bind_unit_pass
from lib.run.unit_pass import run_unit_pass

# The spec machinery lives in lib/run/scan_spec.py (#848); re-exported here.
from lib.run.scan_spec import (  # noqa: F401 - re-exported
    GATE_REASON_TEXT as GATE_REASON_TEXT,
    GATE_REASONS as GATE_REASONS,
    PROVIDED_INPUTS as PROVIDED_INPUTS,
    STAGE_FINAL as STAGE_FINAL,
    STAGE_POST_OFFERS as STAGE_POST_OFFERS,
    STAGE_READ_SIDE as STAGE_READ_SIDE,
    STAGE_SETUP as STAGE_SETUP,
    STAGES as STAGES,
    ScanRegistryError as ScanRegistryError,
    ScanSpec as ScanSpec,
    _BAD_SCOPE as _BAD_SCOPE,
    _SELF_DEGRADING as _SELF_DEGRADING,
    _SERIALISER as _SERIALISER,
    _SETUP as _SETUP,
    _accepts as _accepts,
    pinned_reads as pinned_reads,
    spec_from_manifest as spec_from_manifest,
    validate as validate,
)

def _resolve(spec: ScanSpec, name: str, inputs: Mapping[str, Any], ctx: Mapping[str, Any],
             spread: frozenset[str] = frozenset()) -> Any:
    if name in inputs:
        return inputs[name]
    if name in ctx:
        return ctx[name]
    if name in spread:  # a spread entry may leave one of its keys out (an omitted block)
        return None
    raise ScanRegistryError(
        f"scan {spec.key!r} reads {name!r}, which is neither in the inputs the core "
        f"passed nor in the run context yet"
    )


def _call(spec: ScanSpec, args: tuple[Any, ...]) -> tuple[Any, bool]:
    """``(value, degraded)``: the spec's result, or ``safe``'s marker on failure."""
    if not spec.degrade:
        return spec.fn(*args), False
    try:
        return spec.fn(*args), False
    except Exception as e:  # noqa: BLE001 - intentional catch-all; degrade, don't crash
        return unavailable(spec.label or spec.key, e), True


def _spread(spec: ScanSpec, ctx: dict[str, Any], value: Any, degraded: bool) -> None:
    if degraded:
        for name in spec.spread:
            ctx[name] = value
        return
    if not isinstance(value, Mapping):
        raise ScanRegistryError(f"spread scan {spec.key!r} returned {type(value).__name__}, not a mapping")
    undeclared = [name for name in value if name not in spec.spread]
    if undeclared:
        raise ScanRegistryError(f"spread scan {spec.key!r} returned undeclared key(s) {undeclared}")
    ctx.update(value)


def run_scans(
    ctx: dict[str, Any],
    inputs: MutableMapping[str, Any],
    stage: str | None = None,
    specs: Iterable[ScanSpec] | None = None,
    plan: ScanPlan | None = None,
    jobs: int = 1,
) -> None:
    """Run every spec of ``stage`` in table order, writing its result.

    ``stage`` None runs every stage in ``STAGES`` order: the whole table, as
    ``build_run_context`` does.

    A published spec's value is assigned to ``ctx[spec.key]``; a private spec's
    value is stored in ``inputs[spec.key]``; a spread spec's mapping is copied
    into ``ctx`` and also stored in ``inputs[spec.key]``. A read resolves
    against ``inputs`` first, then against ``ctx``. Reads are resolved outside
    the degrade wrapper: an unresolvable read is a wiring error in the table or
    the core, so it raises ``ScanRegistryError`` and stops the run, while a
    failure inside the scan itself degrades.

    ``plan`` (``lib/run/scan_plan.py``, #1268; by default the ``plan`` input) runs only ``plan.scans``: a skipped
    entry's value is ``plan.marker()``, written where its value would have gone
    (each spread key, the inputs for a private entry), and it is never called.

    Each stage's and each called entry's wall time goes into ``inputs["timings"]``
    (``lib/run/scan_timings.py``, #1380), never into ``ctx``: a diagnostic that differs
    on every run.

    ``jobs`` above 1 runs a stage's scans that many at a time (``lib/run/scan_pool.py``, #1381);
    ``ctx`` comes out the same as with ``jobs`` 1, which runs them one by one.
    """
    table = tuple(SCANS if specs is None else specs)
    # ``plan`` is optional for callers that predate it (#1268): absent means every scan runs
    plan = inputs.setdefault("plan", None) if plan is None else plan
    if stage is None:
        with scan_pool.widened(jobs):  # a scan's own fan-out (scan_pool.fan_out, #1382)
            for each in STAGES:
                run_scans(ctx, inputs, each, table, plan, jobs)
        return
    spread = frozenset(name for each in table for name in each.spread)
    staged = [spec for spec in table if spec.stage == stage]
    added: dict[int, list[str]] = {}

    def finish(index: int, outcome: _Outcome) -> None:
        before = len(ctx)
        _publish(staged[index], ctx, inputs, outcome)
        added[index] = list(ctx)[before:]

    with timed(inputs, "stages", stage):
        deps = scan_pool.dependencies([s.reads for s in staged], [(s.key, *s.spread) for s in staged])
        scan_pool.run_ordered(len(staged), deps, lambda i: _prepare(staged[i], ctx, inputs, plan, spread),
                              finish, jobs)
        if jobs > 1:  # completion order back to table order: the context and the timings
            times = timings_block(inputs)["scans"]
            scan_pool.restore_order(ctx, [added[i] for i in sorted(added)])
            scan_pool.restore_order(times, [[s.key] for s in staged if s.key in times])


# Value, degraded, wall time (None: skipped by the plan), and a gate scan's exception.
_Outcome = tuple[Any, bool, float | None, Exception | None]


def _prepare(spec: ScanSpec, ctx: dict[str, Any], inputs: MutableMapping[str, Any],
             plan: ScanPlan | None, spread: frozenset[str]) -> Callable[[], _Outcome]:
    """Resolve ``spec``'s reads now; the call returned runs (or, under ``plan``, skips) it."""
    if plan is not None and not plan.runs(spec.key):
        marker = plan.marker()
        return lambda: (marker, True, None, None)
    args = tuple(_resolve(spec, name, inputs, ctx, spread) for name in spec.reads)

    def call() -> _Outcome:
        start = time.perf_counter()
        try:
            value, degraded = _call(spec, args)
        except Exception as e:  # noqa: BLE001 - a gate scan's raise, re-raised by _publish
            return None, False, time.perf_counter() - start, e
        return value, degraded, time.perf_counter() - start, None
    return call


def _publish(spec: ScanSpec, ctx: dict[str, Any], inputs: MutableMapping[str, Any],
             outcome: _Outcome) -> None:
    """Record a called entry's time, then write its value or re-raise its exception."""
    value, degraded, seconds, error = outcome
    if seconds is not None:
        record(inputs, "scans", spec.key, seconds)
    if error is not None:
        raise error
    if spec.spread:
        _spread(spec, ctx, value, degraded)
        inputs[spec.key] = value
    elif spec.private:
        inputs[spec.key] = value
    else:
        ctx[spec.key] = value


def _spec(key: str, fn: Callable[..., Any], *, spread: tuple[str, ...] = (),
          offline_fn: Callable[..., Any] | None = None) -> ScanSpec:
    """``spec_from_manifest`` over the core manifest: one table entry."""
    return spec_from_manifest(cm.core_manifest(), key, fn, spread=spread, offline_fn=offline_fn)

KEYHOLE_KEYS = (
    "structure", "behaviour", "documentation", "understanding", "runtime",
    "derived_findings", "attention", "attention_low_signal", "findings_markdown",
    "keyhole_summary", "prescribed_actions",
)


SCANS: tuple[ScanSpec, ...] = (
    # -- STAGE_SETUP: the run's own state, then the run header ---------------
    # Every value a later entry or the publish step needs: a failure here
    # stops the run, as it did before these steps moved into the table.
    _spec("run_scope", rs.run_scope),
    _spec("scope", rs.scope_root),
    _spec("assess_dir", rs.run_assess_dir),
    # Minted once and stamped on every artifact of this run, so finalize can
    # prove the finalize-input it later consumes matches this run-context.
    _spec("run_id", rs.new_run_id),
    _spec("current", rs.current_stats),
    _spec("prior", rs.prior_stats),
    _spec("excluded_as_generated", rs.generated_paths),
    # Historical path -> current path from git's rename detection, built once:
    # it names where a departed hotspot moved, re-keys the first-flagged map and
    # folds co-change history in keyhole.
    _spec("rename_map", rs.rename_map),
    _spec("diff", rs.stats_diff),
    _spec("instruction_grading", rs.instruction_grading),
    _spec("instruction_files", rs.graded_instruction_files),
    _spec("first_flagged", rs.first_flagged),
    # `.assess/config.toml` excludes, loaded once and read by every scan.
    _spec("excludes", rs.config_excludes),
    # The git-history window a history-reading scan honours: the stats
    # sidecar's churn window in the `<n>d|w|mo|y` grammar, or None for all
    # history. The headless signals run provides `--window` instead.
    _spec("history_window", rs.history_window),
    # The fleet settings sections (#706): the repository's own `.assess/config.toml`
    # sections here; the headless signals run provides them merged with `--fleet-config`.
    _spec("fleet_config", rs.fleet_config),
    # The reposync root GitLab includes resolve against (#766, lib/ci/ci_includes.py):
    # None here; the headless signals run provides `--reposync-root`.
    _spec("reposync_root", rs.reposync_root),
    _spec("measured_commit", rs.measured_commit),
    _spec("superseded", rs.superseded_run),
    # Files first flagged only by a never-finalized run and now excluded (#356).
    _spec("unfinalized", rs.unfinalized_exclusions),
    # Promissory markers, scanned here because the hotspot pages carry each
    # file's marker debt; published later as promissory_markers.
    _spec("promissory", cs.promissory_scan),
    # Accretion ratchet over every file: never raises (it degrades to
    # available=False itself) and returns a dataclass, not a dict.
    _spec("accretion_scan", cs.accretion_scan),
    _spec("accretion_by_file", cs.accretion_by_file),
    # One repository test index, shared by test_focus and the hotspot pages.
    _spec("hot_test_index", cs.hot_test_index),
    # The first 25 run-context keys; the four wiki keys are filled after the
    # wiki is written (lib/run/run_publish.py).
    _spec("run_header", rs.run_header, spread=rs.RUN_HEADER_KEYS),
    # The scan plan a --profile or --levels run ran under (lib/run/scan_plan.py, #1268): the
    # scans it ran and left out. Absent from a full run, whose run context is unchanged.
    _spec("scan_plan_stamp", rs.scan_plan_stamp, spread=("scan_plan",)),
    _spec("working_notes", cs.working_notes),
    # Layer 0 navigability: the doc graph.
    _spec("doc_graph", cs.doc_graph),
    # -- STAGE_READ_SIDE ------------------------------------------------------
    # Doc staleness: each doc's last content change against its code subject's
    # churn, following renames (#425), over the doc graph's doc->code edges.
    _spec("doc_staleness", cs.doc_staleness),
    _spec("stale_hubs", cs.stale_hubs),
    # Degenerate git history (every file ~1 commit): churn-derived findings are
    # discounted. Read off the doc-staleness block, its single source of truth.
    _spec("churn_degenerate", cs.churn_degenerate),
    # The doc x complexity join (Signal C), read by the keyhole documentation
    # block. A failed join degrades that block, not the run.
    _spec("doc_join", cs.doc_join),
    # Instruction-surface integrity (Layer 0): uncommitted instruction files,
    # broken instruction references, and redacted sensitive content (#56).
    _spec("untracked_instruction_files", cs.untracked_instruction_files),
    _spec("broken_instruction_refs", cs.instruction_refs),
    _spec("sensitive_instruction_content", cs.sensitive_instruction_content),
    # Software repo or knowledge base (#224); a knowledge base marks L2-L7 N/A.
    _spec("archetype", cs.archetype),
    # Instruction files above the repo root that reach no fresh clone (#57).
    _spec("ancestor_instruction_files", cs.ancestor_instructions),
    # Progressive disclosure: skills factoring and oversized instruction files.
    _spec("skills", cs.skills_blocks, spread=("skills_present", "skills_count", "skill_files")),
    _spec("instruction_file_size", cs.instruction_sizes),
    # Layer 1 liveness. A failed scan yields explicit unavailable blocks, never
    # "no observability"; capability keys appear only when a language is found.
    _spec("liveness", cs.liveness_scan),
    _spec("liveness_blocks", cs.liveness_blocks,
          spread=("dead_code", "observability", "capability_offers", "language_capabilities")),
    _spec("structure_scan", cs.structure_scan),
    # Line coverage from a report the project already generated; /assess never
    # runs the suite. None when absent or malformed.
    _spec("coverage_data", cs.coverage_data),
    _spec("coverage_report", cs.coverage_report),
    # Layer 1 write-side truth pressure, read-only (the mutation pass is off).
    _spec("test_pressure_scan", cs.test_pressure_scan),
    # normalize_test_pressure turns a failed scan into the block's own
    # unavailable shape (null mutation_config_present, empty heuristic
    # buckets), which its readers rely on; the bare marker would drop those.
    _spec("test_pressure", cs.test_pressure_block),
    # Layer 6 cap while the mutation tier has not run; assess_finalize enforces it.
    _spec("mutation_not_run_cap", cs.mutation_cap),
    _spec("test_focus", cs.test_focus),
    _spec("promissory_markers", cs.promissory_block),
    # Agent-operations guardrails (permission allowlists, hooks, sandbox rules,
    # routine definitions): Layer 8 workflow-maturity evidence. Tracked-only
    # credit - an uncommitted settings file reaches no clone. Deliberately
    # excludes .claude/agents/ and .claude/skills/ (Layer 0's evidence) so the
    # two layers never double-count the same artifact.
    _spec("agent_ops", scan_agent_ops),
    # Configuration drift (Layer 5 lying signal): tracked ruleset and
    # branch-protection snapshots diffed against the live GitHub setting via
    # `gh`. Optional: no remote, no `gh`, no auth or a refused read degrades to
    # available: false with the reason, never a clean result.
    _spec("config_drift", scan_config_drift),
    # The shared sample of merged changes (#715): up to 30 merged in the run
    # window, newest merge first. Private; review_reality and delivery read it,
    # so one listing serves both and they describe the same changes. Offline it reads
    # the remote only: no_remote with none, else network (#908).
    _spec("merged_sample", merged_sample, offline_fn=offline_merged_sample),
    # Every sampled GitLab merge request's notes, read once, kept as facts (#716).
    _spec("gitlab_note_facts", gitlab_note_facts),
    # Merge and review rules kept as code (issue #856): a merge queue, a policy-bot policy, Prow
    # OWNERS, a committed ruleset and a review rubric a workflow names. Offline file reads; evidence
    # on the review condition, and review_reality's merge queue when the platform rules are unread.
    _spec("review_rules", rules_or_unknown),
    # Offline the sample is a reason, which the block passes through (#908).
    _spec("review_reality", review_reality_from_sample, offline_fn=review_reality_from_sample),
    # Delivery figures (#715): time to merge, first human comment, AI review;
    # review_reality's approved and self-merged shares are copied, not recomputed.
    _spec("delivery", scan_delivery),
    # Every change merged in an absolute --period (#1668): private, never cached, fails closed;
    # no --period makes no call. change_census publishes its counts.
    _spec("merged_census", merged_census, offline_fn=offline_merged_census),
    # Default-branch commits in the period matched to census changes (#1670): private; holds
    # the SHAs for the evidence export, change_census publishes the counts.
    _spec("commit_reconciliation", commit_reconciliation, offline_fn=commit_reconciliation),
    _spec("change_census", change_census, offline_fn=change_census),
    # The issue tracker read for backlog-ready level 2 (#1323, lib/hosting/issue_outcomes.py): issue
    # times and labels from GitHub or GitLab, in memory only. Private; offline it reads the remote only.
    _spec("backlog_outcomes", backlog_outcomes, offline_fn=offline_backlog_outcomes),
    _spec("gate_cost_estimate", estimate_gate_cost),
    # Layer 6: is a coverage threshold *configured*, not just measured? Each gate
    # names its file, line and threshold as written; none found reads
    # configured: false, never inferred from coverage_report. A scoped run reads
    # the scope plus the root CI and task-runner files (issue #488).
    _spec("coverage_gate", detect_coverage_gate),
    # Accretion filtered to files already in the top complexity/size band.
    _spec("accretion_ratchet", cs.accretion_ratchet),
    # Keyhole readiness: structure, behaviour, documentation, understanding and
    # runtime blocks, derived findings, attention and the report products.
    # integrate() wraps each block in its own catch-all.
    _spec("keyhole", cs.keyhole),
    _spec("keyhole_blocks", cs.keyhole_blocks, spread=KEYHOLE_KEYS),
    _spec("exclusion_disclosures", cs.exclusion_disclosures,
          spread=("excluded_by_config", "excluded_as_archive", "pruned_finding_paths")),
    _spec("excluded_generated", cs.generated_exclusions),
    # Declared ownership map vs where the code lives; omitted with no map.
    _spec("structure_drift_block", cs.structure_drift, spread=("structure_drift",)),
    # "unknown" when the manifest cannot be read: a string, as decline reads it.
    _spec("plugin_version", rs.read_plugin_version),
    # Active permanent declines of the optional tools (.assess/.no-<tool>).
    _spec("decline", cs.decline_blocks,
          spread=("decline_markers", "reoffer_mutation", "decline_disclosures")),
    # The owner's condition exclusions (.assess/config.toml [checks], #910); the level reads them.
    _spec("owner_exclusions", cs.owner_exclusions),
    # Monorepo units (#862): the shallowest build-manifest folders, a workspace root's
    # declared members in its place, or the [[units]] of .assess/config.toml. The headless
    # runner reports it under --units (signals.UNIT_SCANS, #866).
    _spec("units", cs.units),
    # Headless runs pre-record every offer as skipped; never inferred from stdin.
    _spec("offers_block", cs.offers_blocks, spread=("interactive", "offers")),
    _spec("uninstall_instructions_path", cs.uninstall_instructions_path),
    # -- STAGE_FINAL: last key of run-context.json ----------------------------
    _spec("anomalies", cs.anomalies),
    # -- STAGE_POST_OFFERS ----------------------------------------------------
    # Checkable claims in the graded instruction files ("`x.sh` is enforced in
    # CI", "Node 20.11.0 is pinned in `.nvmrc`"), verified against the repo; a
    # failed claim is a Layer 0 lying signal. Zeros when none.
    _spec("instruction_claims", scan_instruction_claims),
    # Claude Code configuration (Layer 0): legacy command files and skill,
    # command and agent frontmatter the runtime silently ignores, checked
    # against the documented field sets pinned in lib/instructions/claude_config_fields.py.
    # available: false when the run root has no .claude/ and no plugin
    # manifest. Last in the table so every earlier key keeps its position.
    _spec("claude_config", scan_claude_config),
    # Nested and path-scoped instruction files (Layer 0, issue #511): nested
    # CLAUDE.md / AGENTS.md / GEMINI.md, .claude/rules, Copilot and Cursor
    # rules, each graded with its scope; the always-loaded budget per tool;
    # and dead scope globs, ignored .cursor .md files, a CLAUDE.md shadowing a
    # different AGENTS.md, and nested files that repeat their parent.
    _spec("nested_instructions", nested_instruction_surface),
    # Committed agent harness (informational): what the repo's agent config
    # runs on every session (settings and frontmatter hooks, env, apiKeyHelper,
    # .mcp.json, .cursor/hooks.json) and the settings that expose a secret or
    # widen it (tracked settings.local.json or .env, broad Bash allow, hidden
    # Unicode, credential mounts, comment-triggered deploys). Issue #513.
    _spec("agent_harness", scan_agent_harness),
    # Agent working environment (Layer 5, issue #514): committed setup
    # (copilot-setup-steps.yml, devcontainer, Cursor environment, SessionStart
    # hook, setup script or target), the check command a graded instruction file
    # names, lockfiles per manifest, the Layer 5 Partial cap, and the optional
    # `gh` CI-duration probe. Reads agent_harness for the SessionStart hooks.
    # Headless runs call it with the probe off (ci_duration reports not_probed).
    _spec("agent_environment", scan_agent_environment,
          offline_fn=partial(scan_agent_environment, probe_ci=False)),
    # Shared tooling (issue #566): the shared CI sources a pipeline includes
    # (GitLab `include: project:` / `include: component:`, GitHub reusable
    # workflows) and the agent marketplaces the repository hosts or names
    # (`.claude-plugin/marketplace.json`, `extraKnownMarketplaces`), each with a
    # stable id so a fleet roll-up counts distinct sources. Offline file reads.
    _spec("shared_tooling", scan_shared_tooling),
    # AI review committed in CI (issue #696): a GitHub workflow step running a
    # pinned review action, a GitLab review component or include (pinned, or
    # listed in [review] ai_review_components), or an AI review app's config
    # file. Offline file reads; review_evidence (Layer 7 level 1) reads it with
    # review_reality and is rebuilt by the --platform pass (PLATFORM_SCANS).
    # GitLab's merged CI configuration (#796, lib/hosting/gitlab_ci_lint.py): the CI lint API,
    # asked only where an include did not resolve offline. Private, held in memory;
    # review_automation and ci_checks read it. Offline it reads nothing.
    _spec("gitlab_merged_ci", read_merged_ci, offline_fn=no_merged_ci),
    _spec("review_automation", scan_review_automation),
    _spec("review_evidence", review_evidence),
    # CI checks (issue #698): whether a GitHub Actions or GitLab CI line runs a
    # test or lint command (check_command.is_check_command); null when no
    # check is found but a CI file pulls jobs this run cannot read (an unresolved
    # include:, a remote reusable workflow; GitLab includes resolve offline against
    # `reposync_root`, #766; under --platform, GitLab's merged configuration where one did
    # not, #796). enforced_check_runs (#775, and
    # enforced_test_runs, #1775) leaves out masked
    # checks and checks off the ordinary triggers (lib/ci/ci_masking.py,
    # lib/ci/ci_triggers.py); Layer 5 level 1 of the default maturity model reads it.
    # lint_runs (#782) is the same test for lint lines; Layer 3 level 1 reads it.
    # Offline itself; under --platform it also reads external_ci (#928, lib/external_ci.py):
    # the check runs and statuses of the sampled merged pull requests, at most two GETs each.
    # Private, two counts in memory; offline it reads nothing.
    _spec("external_ci", read_external_ci, offline_fn=no_external_ci),
    # Include projects moved since the include was written (#1357, lib/hosting/gitlab_include_renames.py):
    # each one with no clone looked up through the API, so ci_checks reads the clone at its new
    # path. Private; offline it reads nothing.
    _spec("gitlab_include_renames", read_include_renames, offline_fn=no_include_renames),
    _spec("ci_checks", scan_ci_checks),
    # Agent building (issue #689): what the repository builds with agents, an
    # inventory and not scored - agent SDKs and frameworks in manifests, agent
    # configuration, a counts-only tool-call loop / MCP server heuristic and the
    # issue-tracker plus Git-host API-client pairing, reduced to one class. The
    # fleet roll-up counts classes per group and clusters similar builders.
    _spec("agent_building", scan_agent_building),
    # Deterministic layer grades (issue #620): instructions_grade republished as
    # a block, so a maturity model can name it in a headless or full run, with
    # the three-way instruction presence (root, nested_only, none; issue #821)
    # read from the root grading and the nested block.
    _spec("layer_grades", scan_layer_grades),
    # Instruction placement (Layer 0, issue #559): each instruction file split on
    # its headings, every section classified always-on or fetch-on-need, and the
    # sections to move named with line ranges and a suggested home; agent and
    # SKILL.md files over 200 lines reported separately. Advice; the grader
    # scores instruction files on the same split (#560). Reads
    # nested_instructions for the nested files.
    _spec("instruction_placement", scan_instruction_placement),
    # Skill disclosure (issue #1045): each SKILL.md and agent definition against Anthropic's
    # skill authoring guidance (body lines, tokens, name and description, references one level
    # deep). Feeds the skill-disclosure row; scoped per skill unit (unit_kinds = ["skill"]).
    _spec("skill_disclosure", scan_skill_disclosure),
    # Instruction-file map readings (issue #1896): one record per instruction file joining
    # tokens, complexity ratios, commits, load mode and disclosure breaks. A proxy for the
    # map (#1850); no condition reads it.
    _spec("instruction_map", scan_instruction_map),
    # Skill script tests (issue #1045): whether each skill's scripts have tests beside them in
    # its own folder (presence, not coverage). Scoped per skill unit (unit_kinds = ["skill"]).
    _spec("skill_script_tests", scan_skill_script_tests),
    # Personal data in skill text (issue #1045): the kinds found in each skill and agent file and
    # its skill's references/, never the data. Scoped per skill unit (unit_kinds = ["skill"]).
    _spec("skill_personal_data", scan_skill_personal_data),
    # Committed skill library (issue #848): valid SKILL.md files in a known skill location, with
    # shared symlinks, a skills-lock.json and hashed manifests as evidence. Feeds the skill-library row.
    _spec("skill_library", scan_skill_library),
    # Opposite rules in instruction files that load together (issue #1895): MUST or MAY against
    # MUST NOT on one backticked subject, with /doc-contradictions as the backstop. Informational.
    _spec("instruction_contradictions", scan_instruction_contradictions),
    # Model-backed CI jobs (issue #1242): each job that calls a model API (an eval harness, an
    # agent action or CLI, a model-provider secret) and whether a gate limits it. Feeds the
    # model-ci-gated row.
    _spec("ci_model_jobs", scan_ci_model_jobs),
    _spec("ci_hazards", scan_ci_hazards),
    # Ratchets and repo-owned guards (issue #854): lint baselines, boundary checkers and file-size
    # caps CI runs, and whether each guard script has its own tests. Feeds the repo-guards and
    # repo-guard-tested rows.
    _spec("repo_guards", guards_or_unknown),
    # Tests that pin behaviour beyond coverage (issue #855): fuzzing, property, network-isolated
    # and snapshot tests from dependency declarations and test signatures. Evidence only: the
    # level entry attaches it to the tests-run-in-CI condition while that condition is met.
    _spec("behaviour_pins", pins_or_unknown),
    # AI governance (issue #851): an AI disclosure a pull request workflow enforces, a policy
    # only declared, and Copilot review opt-outs. Feeds the ai-policy-enforced and
    # ai-policy-declared rows.
    _spec("ai_governance", scan_ai_governance),
    # API compatibility checks CI runs (issue #853): a compatibility tool a CI step invokes, or a
    # test pinning public exports while CI runs tests (reads ci_checks). Feeds the api-compat row.
    _spec("api_compat", scan_api_compat),
    # Contributor files (issue #1045): a contributing guide and a security policy (or a link to
    # GitHub private vulnerability reporting), with issue and change templates as evidence.
    # Feeds the contributor-files row; not measured for a knowledge base (reads archetype).
    # The owner's shared security policy (issue #1045): the SECURITY file of the owner's
    # public .github repository, which GitHub shows on a repository that has none. Network.
    _spec("org_security_policy", scan_org_security_policy),
    # GitHub's own secret scanning and push protection settings (issue #1173), admin-only. Network.
    _spec("github_secret_scanning", scan_github_secret_scanning),
    # Production deployment environments (issue #1666): how many there are, how many need no
    # reviewer, and how many let the person who started a deployment approve it. Network.
    _spec("deploy_controls", scan_deploy_controls),
    # Branch change controls (issue #1665): per branch, the settings that make a reviewed pull
    # or merge request the only way in, and who may bypass them. Network.
    _spec("change_controls", scan_change_controls),
    _spec("contributor_files", cs.contributor_files),
    # Secrets guard (issue #1173): a secrets hook in the pre-commit config and a secrets scan in CI,
    # each with its own grade; level 1 any guard (listed), level 2 one an agent cannot skip (counted).
    _spec("secrets_guard", scan_secrets_guard),
    # Backlog kept agent-ready, level 1 (issue #1322): an issue form with a required field, a
    # workflow that labels new issues untriaged, a documented ready label, and no stale job that
    # closes ready issues. Committed files only; the row waits in a test model for #1324.
    # Level 2 (#1323, lib/backlog_ready_outcomes.py) adds three outcome metrics from backlog_outcomes.
    _spec("backlog_ready", scan_backlog_ready_outcomes),
    # Outside tracker evidence (issue #1710): tracker kinds from clients, config, CI and MCP, and
    # merged changes carrying their keys, from history offline and from the sample on the platform.
    _spec("tracker_evidence", scan_tracker_evidence),
    # Top 3 candidates read from measured gaps. Post-offers since #821: the
    # root-instructions gap reads layer_grades; the removal proposal (#1084)
    # reads instruction_placement, so it runs after it.
    _spec("gap_actions", cs.gap_actions),
    # Cross-agent instruction consistency (issue #768): whether the root
    # instruction files of every agent system present (Claude Code, AGENTS.md,
    # Copilot, Cursor, Windsurf, Cline, Aider, Junie, Amazon Q, Kiro, Continue,
    # Zed; lib/instructions/agent_systems.py) name the same check commands and thresholds,
    # and whether each links to one canonical file. Feeds the agent-consistency row.
    _spec("agent_consistency", scan_agent_consistency),
    # AI-assisted change share (issue #547): commits in the churn window with an
    # AI-assistant Co-authored-by trailer, as counts and a share. A lower bound
    # on agent use, never an estimate; merge commits and automation bots
    # excluded. Since #695 also the commits an agent identity authored (pinned
    # defaults plus the [ai_usage] rules of `fleet_config`). Matcher: lib.agent_identity.
    _spec("ai_usage", scan_ai_usage),
    # Agent commit outcomes (issue #1085): of the ai_usage agent commits (trailer or
    # agent author), the share later reverted and the share whose added lines were
    # rewritten within REWORK_DAYS. Informational: no Step, count or headline reads it.
    _spec("agent_outcome", scan_agent_outcome),
    _spec("concurrency", scan_concurrency),  # merge touch share, informational (#985)
    # Checkable claims across the doc set (issue #491): the instruction_claims
    # kinds run over docs/ (minus the historical design records),
    # skills/*/references/ and skills/*/SKILL.md, plus the cross-document kind
    # - two files pinning different versions in one file or counting one glob
    # differently, citing every site. Layer 0 lying-signal evidence.
    _spec("doc_claims", scan_doc_claims),
    # Guardrails stated (issue #767): the gates the repository configures (ruff or
    # flake8 complexity limit, the coverage_gate floor, pre-commit hooks, mypy
    # strict), each checked against the graded instruction files; an unstated gate
    # carries a ready one-line snippet. stated_pct feeds the guardrails-stated row.
    # A scoped run walks the scope only, as coverage_gate does (issue #956).
    _spec("guardrails", scan_guardrails),
    # Practice pack checks (issue #1273, lib/pack_checks.py): each --pack check evaluated
    # offline against the repository's files, under pack.<pack>.<check>, and each pack's
    # name, version and sha256 under packs. A spread entry that writes neither key without
    # --pack, so such a run's run-context.json is unchanged. Before level, which reads pack.
    _spec("pack_checks", collect_packs, spread=(PACK_BLOCK, IDENTITY_BLOCK)),
)


# The verified tally and the autonomy Step (lib/scoring/level_tally.py, #744): the run's
# maturity model (the default, or the --profile / --levels choice, #1150) over the
# finished run context. Core-only: the
# headless runner never reports it; /fleet computes the same from each row.
# core_scans.level zips its blocks with LEVEL_READS, so checks/core/level.toml must list
# exactly those reads in that order, then maturity_model: checked here, at import, on every run.
SCANS = (*SCANS, pinned_reads(_spec("level", cs.level), cs.LEVEL_ENTRY_READS))
# The next Step's unmet gates as ready Top 3 actions (lib/report/blocker_actions.py, #1646): the
# first holds slot 1, which assess_finalize enforces. Reads the level block and the run's model.
SCANS = (*SCANS, _spec("blocker_actions", cs.blocker_actions))
# What changed since the previous run (lib/since_last_run.py, #1083): actions closed with their
# commits, gates gained or lost, the next blocker. Reads the run-context the previous run left,
# so it runs before the publish step overwrites it; the report and the log.md entry open with it.
SCANS = (*SCANS, _spec("since_last_run", cs.since_last_run))
# Monorepo unit readings (lib/unit_readings.py, #863): the scoped and override scans again
# for each unit of the units block, every condition tagged unit or inherited. The headless
# runner reports it under --units (signals.UNIT_SCANS, #866).
# core_scans.unit_readings splits its arguments by position, so the manifest reads are pinned.
SCANS = (*SCANS, pinned_reads(_spec("unit_readings", cs.unit_readings),
                              (*UNIT_OWN_READS, *UNIT_EXTERNAL_READS)))
# Each unit's Step and tally (lib/unit_levels.py, #864): the level engine over the run
# context with each unit's own readings in place. Core-only; reads pinned by position.
SCANS = (*SCANS, pinned_reads(_spec("unit_levels", cs.unit_levels), UNIT_LEVEL_READS))
# The repository roll-up over the units and the unit-unlock ranking (lib/unit_rollup.py,
# #865): the lowest unit's Step plus "N of M measured", and the changes ranked by the
# units they lift. Core-only.
SCANS = (*SCANS, _spec("unit_rollup", cs.unit_rollup))
# The deterministic headline (lib/scoring/headline.py, #747, #844, #1083): catalogue coverage and the per-tag
# strip, worded from the level block, and the badge and log entry summary. It carries the report's top
# card (lib/top_card.py, #1252), which reads since_last_run, unit_rollup and measured_commit, so it
# runs after the unit roll-up.
SCANS = (*SCANS, _spec("headline", cs.headline))

validate(SCANS)

# The unit pass (lib/unit_readings.py, #863), bound here so that scan module never imports
# the registry. The table is built on first use: the headless variants it reads import
# this module, so they cannot be imported while it loads.
def _unit_table() -> UnitTable:
    from lib.run.headless_layers import HEADLESS_SCANS as layer_scans
    from lib.run.headless_static import HEADLESS_SCANS as static_scans
    return unit_table(core_manifest(), SCANS, (*layer_scans, *static_scans))


bind_unit_pass(_unit_table, run_scans, run_unit_pass)
