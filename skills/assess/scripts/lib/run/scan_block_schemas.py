"""Field descriptions of the scan blocks a fleet reader reads first (issue #779).

``signals_schema`` keeps per-scan blocks open: each scan owns its shape. A few
blocks carry the figures a fleet reader compares across repositories, so the
published schemas (``skills/assess/references/signals.schema.json`` and
``skills/fleet/references/repos.schema.json``) name and explain their fields
here: ``ai_usage`` (#547, #695), ``ci_checks`` (#698), ``coverage_gate`` (#781),
``delivery`` (#715), ``review_reality`` (#943), ``guardrails`` (#767), ``agent_consistency`` (#768),
``agent_outcome`` (#1085), ``concurrency`` (#985), ``change_census`` (#1668),
``deploy_controls`` (#1666),
``change_controls`` (#1665, described in ``scan_block_schemas_controls.py``),
``tracker_evidence`` (#1710, in ``scan_block_schemas_tracker.py``) and
``layer_grades`` (#620, #821).
Both generators read :data:`BLOCK_SCHEMAS`, so the two files describe the same
fields in the same words.

The descriptions stay loose on purpose. No field is required (an unavailable
block is ``{"available": false, "reason"}`` and counts-only output drops text
fields), there is no ``additionalProperties`` limit, and a list of strings is
typed as an array or an integer because counts-only output keeps only its
length. ``tests/test_scan_block_schemas.py`` checks every described field is
a field of the block's TypedDict, and that real documents validate.

`BLOCK_SCHEMAS` (`dict[str, JsonDict]`): hand-written field descriptions (with units: delivery durations are hours)
of the blocks a fleet reader compares, `ai_usage`, `ci_checks`, `coverage_gate` (#781),
`delivery` (#779), `review_reality` (#943), `guardrails` (#767), `agent_consistency` (#768) and
`agent_outcome` (#1085), `concurrency` (#985), `change_census` (#1668), `deploy_controls` (#1666), `change_controls` (#1665) and `tracker_evidence` (#1710), read
by both `signals_schema` and `fleet_schema` so `signals.schema.json` and `repos.schema.json`
describe them alike. Tests: `tests/test_scan_block_schemas.py` (every described field is a
TypedDict field and every TypedDict field is described; real full and counts-only blocks
validate). `tests/test_signals.py` fails when the checked-in file differs from
`build_schema()`; regenerate with `uv run --locked python scripts/lib/run/signals_schema.py`
from `skills/assess`.
"""
from __future__ import annotations

from lib.ci.ci_includes import KINDS, RENAME_BASES, STATUSES
from lib.ci.merged_ci import MERGED_STATUSES
from lib.run.scan_block_schemas_controls import CHANGE_CONTROLS
from lib.run.scan_block_schemas_tracker import TRACKER_EVIDENCE
from lib.run_context_types import JsonDict

_NUM_OR_NULL: JsonDict = {"type": ["number", "null"]}
_INT: JsonDict = {"type": "integer"}
_STRINGS: JsonDict = {"type": ["array", "integer"],
                      "description": "A list of strings; counts-only output keeps only its length."}


def _field(base: JsonDict, description: str) -> JsonDict:
    return {**base, "description": description}


def _share(of: str) -> JsonDict:
    return _field(_NUM_OR_NULL, f"Share (0 to 1) of {of}; null when nothing was counted.")


def _hours(what: str) -> JsonDict:
    return _field(_NUM_OR_NULL, f"{what}, in hours (rounded to 0.01, nearest-rank percentile); "
                                "null when no sampled change has both timestamps.")


AI_USAGE: JsonDict = {
    "description": (
        "Agent involvement in the commits of the run window (lib/history/ai_usage.py), counted from git "
        "history. An agent identity is matched by trailer (Co-Authored-By and similar) or by "
        "author against the accounts confirmed in [identities], the pinned agent rules and any "
        "[[ai_usage.agent_identities]] rules of --fleet-config. Counts are commits; shares are of total_commits. A lower bound: an "
        "agent that leaves no trace is not counted."),
    "properties": {
        "available": {"type": "boolean"},
        "window": _field({"type": "string"}, "The history window read, for example 6mo."),
        "since": _field({"type": ["string", "null"]},
                        "The window as an absolute git --since bound (@<epoch>, counted back "
                        "from HEAD's commit time); dropped in counts-only output."),
        "merge_rule": _field({"type": "string"}, "How merge commits are treated (excluded: not counted)."),
        "total_commits": _field(_INT, "Commits in the window."),
        "agent_trailer_commits": _field(_INT, "Commits carrying an agent trailer."),
        "agent_trailer_share": _share("commits carrying an agent trailer"),
        "agent_authored_commits": _field(_INT, "Commits whose author an agent identity matches."),
        "agent_authored_share": _share("commits whose author an agent identity matches"),
        "agent_either_commits": _field(_INT, "Commits with an agent trailer or an agent author."),
        "agent_either_share": _share("commits with an agent trailer or an agent author"),
        "dependency_bot_commits": _field(_INT, "Commits by a dependency-update bot (Dependabot, "
                                               "Renovate); never counted as agent work."),
        "token_user_commits": _field(_INT, "Commits by a GitLab access-token user "
                                           "(project_<id>_bot_<hex>) not promoted to agent; a "
                                           "config rule or token_users_as_agents promotes one."),
        "agent_identity_rule_commits": _field(
            {"type": "array", "items": _INT},
            "Commits each [[ai_usage.agent_identities]] rule matched, a positional list in rule "
            "order; the rule patterns themselves are never written."),
        "identities_awaiting_confirmation": _field(
            _INT, "Accounts in the window that look automated (a [bot] suffix, a GitLab "
                  "token user, a bot or AI tool name) and are neither classified in the "
                  "[identities] config section nor counted by an agent rule (#765). A next "
                  "step for the human, never a score; the accounts are listed only by "
                  "scripts/identity_candidates.py."),
        "lower_bound": {"type": "boolean"},
        "covered_agents": _STRINGS,
        "covered_author_agents": _STRINGS,
        "limits": _STRINGS,
        "reason": {"type": "string"},
    },
}

AGENT_OUTCOME: JsonDict = {
    "description": (
        "Revert and rework rate of the agent commits of the run window (lib/agent_outcome.py, "
        "issue #1085). Informational: no Step, count or headline reads it. The agent commits "
        "are those ai_usage counts in agent_either_commits (an AI-assistant trailer or an agent "
        "author). Reverted: a later commit's 'This reverts commit' message names it, or a later "
        "commit's diff is its exact inverse (equal git patch-id). Reworked: git blame, "
        "rework_days after the commit, no longer attributes some line it added to it. A share "
        "with nothing to divide by is null with a token reason."),
    "properties": {
        "available": {"type": "boolean"},
        "window": _field({"type": "string"}, "The history window read, as in ai_usage."),
        "since": _field({"type": ["string", "null"]},
                        "The window as an absolute git --since bound; dropped in counts-only output."),
        "informational": _field({"type": "boolean"}, "Always true: nothing scores this block."),
        "agent_rule": _field({"type": "string"},
                             "Which commits count as agent commits (trailer_or_author)."),
        "agent_commits": _field(_INT, "Agent commits in the window."),
        "reverted_commits": _field(_INT, "Agent commits later reverted, by message or by inverse diff."),
        "reverted_by_message": _field(_INT, "Agent commits a 'This reverts commit' message names."),
        "reverted_by_restore": _field(_INT, "Agent commits a later commit's inverse diff undoes; "
                                            "a git revert usually counts here too."),
        "revert_share": _share("agent commits later reverted"),
        "revert_null_reason": _field({"type": ["string", "null"]},
                                     "Why revert_share is null: no_agent_commits."),
        "rework_days": _field(_INT, "The rework span, in days after each agent commit."),
        "rework_observed_commits": _field(_INT, "Agent commits at least rework_days older than HEAD."),
        "rework_sampled_commits": _field(_INT, "Of those, the newest checked (at most 50)."),
        "reworked_commits": _field(_INT, "Sampled agent commits with an added line rewritten "
                                         "or removed within rework_days."),
        "rework_share": _share("sampled agent commits reworked within rework_days"),
        "rework_null_reason": _field({"type": ["string", "null"]},
                                     "Why rework_share is null: no_agent_commits or none_old_enough."),
        "limits": _STRINGS,
        "reason": {"type": "string"},
    },
}

CONCURRENCY: JsonDict = {
    "description": (
        "How often the same files change across merges (lib/history/concurrency.py, issue #985): "
        "the newest merge_sample first-parent commits of the run window, each file's share of "
        "them, the files at or above threshold, the median files per merge, the generated files "
        "touched (a linguist-generated attribute, a generated name or a generator header) and "
        "the registry fan-in of the files above threshold. Informational: no Step, count or "
        "headline reads it."),
    "properties": {
        "available": {"type": "boolean"},
        "window": _field({"type": "string"}, "The history window read, as in ai_usage."),
        "since": _field({"type": ["string", "null"]},
                        "The window as an absolute git --since bound; dropped in counts-only output."),
        "informational": _field({"type": "boolean"}, "Always true: nothing scores this block."),
        "merge_sample": _field(_INT, "The most first-parent commits read, newest first."),
        "merges": _field(_INT, "First-parent commits read: one per merged change on a "
                               "squash-merge or merge-commit branch. Under a scope, only those "
                               "that touched it, so every share is relative to them."),
        "threshold": _field({"type": "number"}, "The touch share (0 to 1) a file is counted "
                                                "above at or past: 0.25, one merge in four."),
        "files_touched": _field(_INT, "Distinct files the merges changed."),
        "files_above_threshold": _field(_INT, "Files whose touch share is at or above threshold."),
        "max_touch_share": _field({"type": "number"}, "The highest touch share of any file."),
        "median_files_per_merge": _field({"type": "number"}, "Median files a merge changed."),
        "generated_files_touched": _field(_INT, "Distinct generated files the merges changed."),
        "generated_files_above_threshold": _field(
            _INT, "Generated files at or above threshold: generated churn."),
        "generated_diff_share": _share("file changes that were to generated files"),
        "generated_merge_share": _field({"type": "number"},
                                        "Share (0 to 1) of merges that changed a generated file."),
        "max_fan_in": _field({"type": ["integer", "null"]},
                             "Most distinct top-level folders changed beside one file above "
                             "threshold; null when no file is above it."),
        "fan_in_null_reason": _field({"type": ["string", "null"]},
                                     "Why max_fan_in is null: none_above_threshold."),
        "hot_files": _field({"type": "array"},
                            "The files above threshold (at most 20) with their touch share, "
                            "generated flag and fan-in; empty in counts-only output, where "
                            "files_above_threshold carries the count."),
        "limits": _STRINGS,
        "reason": {"type": "string"},
    },
}

CI_CHECKS: JsonDict = {
    "description": (
        "Does CI run a test or lint check (lib/ci/ci_checks.py), read from the git-tracked CI "
        "files and the GitLab includes resolved offline (lib/ci/ci_includes.py: local files, and "
        "project or component files of clones in the --reposync-root). test_or_lint_configured is true "
        "when an own or included CI line runs one, false when none does and every include "
        "resolved, and null (unknown) when a CI file pulls jobs from a file this run could not "
        "read (an unresolved GitLab include, a reusable workflow in another repository); basis "
        "says which. Under --platform, a repository with an unresolved GitLab include also gets "
        "GitLab's merged configuration from the CI lint API (lib/hosting/gitlab_ci_lint.py), counted "
        "apart in merged_check_commands; a template resolved offline wins. enforced_check_runs (issue #775) is the same test with "
        "masked checks left out (|| true, continue-on-error: true, allow_failure: true, set +e "
        "without a re-raise; lib/ci/ci_masking.py) and checks off the ordinary triggers left out "
        "(lib/ci/ci_triggers.py); masked_check_commands and off_trigger_check_commands count the "
        "lines left out. lint_runs (issue #782) is the enforced test for lint lines only (Layer 3 "
        "level 1); a check target or script that may run a linter inside it reads null. "
        "CI files of other systems are not parsed (issues #787, #928): unread_ci_files counts "
        "them, and with no readable check one makes basis unread_ci_system and "
        "enforced_check_runs null (and lint_runs null with no readable lint line). The "
        "unread-CI paths, all relative to the repository root: Jenkinsfile, "
        ".circleci/config.yml, bitbucket-pipelines.yml, .travis.yml, azure-pipelines.yml, "
        "azure-pipelines.yaml, .azure-pipelines.yml, .azure-pipelines.yaml, "
        ".buildkite/pipeline.yml, .buildkite/pipeline.yaml, buildkite.yml, buildkite.yaml, "
        ".ci.yaml (Flutter Cocoon / LUCI), .prow.yaml, .zuul.yaml, .drone.yml, .woodpecker.yml, "
        ".cirrus.yml, appveyor.yml, .semaphore/semaphore.yml, cloudbuild.yaml, bitrise.yml and "
        "codemagic.yaml; any *.star or *.cfg file under infra/config/ (LUCI project "
        "configuration); any *.yml or *.yaml file under .azure/pipelines/, eng/pipelines/, "
        ".azure-pipelines/, azure-pipelines/ (Azure Pipelines) or .woodpecker/; and any file "
        "under zuul.d/ (lib/unread_ci.py). Off-repository CI (issue #928): under --platform, "
        "when more than half of the sampled merged pull requests carry a check run or commit "
        "status of a known external CI system (lib/external_ci.py, at most two GET calls per "
        "sampled pull request), the false cases read null with basis external_ci; offline, a "
        "root Prow OWNERS_ALIASES file with no CI file of any kind reads null with basis "
        "external_ci_marker. Neither earns credit."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "ci_files": _field(_INT, "CI configuration files read."),
        "check_commands": _field(_INT, "CI lines that run a test or lint check."),
        "included_files": _field(_INT, "CI files that pull jobs from elsewhere."),
        "included_check_commands": _field(_INT, "Lines of resolved included files that run a "
                                                "test or lint check."),
        "resolved_includes": _field(_INT, "Include items whose every file was read."),
        "unresolved_includes": _field(_INT, "Include items not read (status other than resolved)."),
        "includes": _field(
            {"type": ["array", "integer"], "items": {"type": "object", "properties": {
                "kind": _field({"enum": list(KINDS)},
                               "local, project, component, template, remote, or unknown (an "
                               "include entry this reader cannot parse; status unparsed)."),
                "id": _field({"type": ["string", "null"]},
                             "gitlab_project:<path> or gitlab_component:<path>; null for the "
                             "other kinds."),
                "status": _field({"enum": list(STATUSES)},
                                 "resolved; toolkit_gate (the toolkit's own regression gate "
                                 "template, known to run no project tests); or why not: "
                                 "no_root, not_cloned, file_missing, "
                                 "not_offline (template, remote), glob, bad_path, depth_limit, "
                                 "file_limit, unparsed, ref_missing (a pin the clone does not "
                                 "hold), input_ref (a $[[ inputs.<name> ]] ref with no value "
                                 "known from the include's inputs or the spec default)."),
                "ref_basis": _field({"enum": ["ref", "head", "worktree", None]},
                                    "How the file was read: at the pinned ref, at the clone's "
                                    "HEAD (no pin), or from the work tree; null when not "
                                    "resolved."),
                "depth": _field(_INT, "Include level: 1 for the repository's own include."),
                "rename": _field({"enum": [*RENAME_BASES, None]},
                                 "A project or component with no clone at its written path "
                                 "(#1357): followed (read from the clone at the path GitLab's "
                                 "API answered under), checked (looked up, no clone at a new "
                                 "path) or not_checked (offline, or not answered); null for "
                                 "every other include."),
            }}},
            "One record per include item, nested includes after their parent; no file name "
            "or text."),
        "merged_config": _field(
            {"enum": list(MERGED_STATUSES)},
            "The CI lint API read: not_read (offline), not_needed (every include resolved "
            "offline), read, invalid (GitLab marked the configuration invalid) or unavailable."),
        "merged_config_reason": _field(
            {"type": ["string", "null"]},
            "The reason code when merged_config is unavailable (no_access, not_found, "
            "not_gitlab, ...); null otherwise."),
        "merged_check_commands": _field(_INT, "Lines of the merged configuration that run a test "
                                              "or lint check; the text is never published."),
        "test_or_lint_configured": _field(
            {"type": ["boolean", "null"]},
            "The CI test-or-lint signal: true, false, or null when included jobs may hold "
            "the check or a Maven run skips its tests."),
        "basis": _field(
            {"enum": ["check_command", "merged_config", "included_jobs", "merged_config_partial",
                      "unread_ci_system", "external_ci", "external_ci_marker",
                      "check_target", "no_check_command", "no_ci"]},
            "The reason for test_or_lint_configured: check_command or merged_config (true; the second "
            "when only the merged configuration ran a check), included_jobs or "
            "merged_config_partial (null; the second when the merged configuration was read "
            "with no check but may lack jobs: an include under rules:, or a trigger: child "
            "pipeline), check_target (null: no check, but a Maven or Gradle run with its tests "
            "skipped, mvn -DskipTests verify or ./gradlew check -x test, which may still run a "
            "lint task), "
            "unread_ci_system (false: no readable check, but a CI file of a system "
            "the scan does not parse is tracked), external_ci or external_ci_marker (false: no "
            "readable check, but CI runs off the repository; as enforced_basis), "
            "no_check_command or no_ci (false)."),
        "enforced_check_runs": _field(
            {"type": ["boolean", "null"]},
            "True when a CI line runs a check that can fail its job on ordinary "
            "changes, null when none does but included jobs, unsettled triggers, a committed "
            "script the tree does not hold, a target whose recipe is not read, a CI system the "
            "scan does not parse or an external CI system may hold one, else false."),
        "enforced_basis": _field(
            {"enum": ["enforced_check", "included_jobs", "unknown_trigger", "check_may_pass",
                      "script_not_found", "check_target", "unread_ci_system", "external_ci",
                      "external_ci_marker", "not_enforced", "no_check_command", "no_ci"]},
            "The reason for enforced_check_runs: enforced_check (true), included_jobs, "
            "unknown_trigger, check_may_pass (a check whose failure the step may hide: pytest || "
            "echo failed, an if or while condition, an until loop that breaks out, a check before "
            "&& with more of the step after it, a { } group or function called in such a "
            "position; issue #1008), script_not_found, check_target or unread_ci_system (null), "
            "external_ci (null: an "
            "external check context on merged changes under --platform; more than half of the "
            "sampled merged pull requests carry a check run or commit status of a known "
            "external CI system such as Buildkite, LUCI, Prow tide or Azure Pipelines, read with "
            "at most two GET calls per sampled pull request; it never gives credit), "
            "external_ci_marker (null: offline, a root Prow OWNERS_ALIASES file with no CI file "
            "present, neither a workflow, a .gitlab-ci.yml nor an unread CI file; an OWNERS file "
            "alone is not a marker), not_enforced, no_check_command or no_ci (false)."),
        "masked_check_commands": _field(
            _INT, "CI lines that run a check whose failure cannot fail the job."),
        "off_trigger_check_commands": _field(
            _INT, "Unmasked CI check lines whose workflow or job does not run on ordinary changes "
            "(workflow_dispatch or schedule only, a manual GitLab job)."),
        "enforced_test_runs": _field(
            {"type": ["boolean", "null"]},
            "Layer 5 level 1 (#1775): true when a CI line runs tests that can fail their job on "
            "ordinary changes, null when none does but an unread command or one of the "
            "enforced_check_runs null cases may run them, else false. A linter or type checker "
            "alone reads false."),
        "test_basis": _field(
            {"enum": ["enforced_test", "included_jobs", "unknown_trigger", "check_may_pass",
                      "script_not_found", "check_target", "unread_ci_system", "external_ci",
                      "external_ci_marker", "not_enforced", "no_test_command", "no_ci"]},
            "The reason for enforced_test_runs: as enforced_basis, with enforced_test (true) and "
            "no_test_command (false)."),
        "lint_runs": _field(
            {"type": ["boolean", "null"]},
            "Layer 3 level 1 (issue #782): true when a CI line runs a linter that can fail its job "
            "on ordinary changes (not --version or --help), or a step uses a known lint action "
            "(golangci-lint-action, ruff-action, super-linter, reviewdog) not set to install only "
            "(issue #893: ruff-action args --version, golangci-lint-action install-only true), "
            "null when none does but included "
            "jobs, a reviewdog step with no failing fail_level (it cannot fail its job), "
            "unsettled triggers, a lint script the tree does not hold or a check target or "
            "script that may lint inside it could "
            "hold one, or when the only static gate is a compiler run with warnings as errors or "
            "a .NET build's analysers (issue #926), else false. A formatter that rewrites files "
            "counts only when a later line of its job runs git diff --exit-code."),
        "lint_basis": _field(
            {"enum": ["lint_command", "included_jobs", "merged_config_partial", "unknown_trigger",
                      "check_may_pass", "script_not_found", "check_target", "unread_ci_system", "external_ci",
                      "external_ci_marker", "analysers_in_build", "compiler_gate_only", "not_enforced",
                      "no_lint_command", "no_ci"]},
            "The reason for lint_runs: lint_command (true), included_jobs, merged_config_partial, "
            "unknown_trigger, check_may_pass, script_not_found, check_target, unread_ci_system, external_ci or "
            "external_ci_marker "
            "(null; as enforced_basis), analysers_in_build (null: "
            "a CI .NET build runs the analysers a committed Directory.Build.props or .csproj turns "
            "on with EnforceCodeStyleInBuild or AnalysisLevel; their severities live in "
            ".editorconfig, which the scan does not evaluate), compiler_gate_only (null: the only "
            "static gate is a compiler run with warnings as errors, such as mix compile "
            "--warnings-as-errors, -Werror or TreatWarningsAsErrors; issue #926), not_enforced, "
            "no_lint_command or no_ci (false)."),
        "unread_ci_files": _field(
            _INT, "Tracked CI files of systems the scan does not parse, at the unread-CI paths "
            "the block description lists; a count, never the paths."),
    },
}

COVERAGE_GATE: JsonDict = {
    "description": (
        "Committed line-coverage thresholds (lib/testing/coverage_gate.py), read from config and CI "
        "files at HEAD, never from measured coverage. Each gate keeps its threshold as written "
        "beside threshold_percent, the same value as a percentage (a JaCoCo ratio 0.80 is 80)."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "configured": _field({"type": "boolean"},
                             "True when any gate gates something (a non-zero threshold, or a "
                             "null one from a tool default or a templated flag). Read from configuration text at HEAD; was enforced before issue #783. "
                             "A root coverage.py gate listed on a scoped run whose hold on the scope is not resolved "
                             "(unmeasured_reason root_coverage_config_unresolved, issue #1032) is not counted here."),
        "gates": _field(
            {"type": "array", "items": {"type": "object", "properties": {
                "file": {"type": "string"},
                "line": _INT,
                "tool": {"type": "string"},
                "form": {"type": "string"},
                "threshold": _field(_NUM_OR_NULL, "The threshold as written; null when not "
                                                  "read (a template variable, a tool default)."),
                "unit": {"enum": ["percent", "ratio", "uncovered_count", "missed_ratio"]},
                "threshold_percent": _field(
                    _NUM_OR_NULL, "The threshold as a percentage: as written for percent, "
                                      "times 100 for ratio; null for uncovered_count, "
                                      "missed_ratio (a JaCoCo MISSEDRATIO maximum) or a "
                                      "threshold not read."),
                "metric": {"type": ["string", "null"]},
            }}},
            "Each gate found, with its file and 1-based line."),
        "max_threshold_percent": _field(
            _NUM_OR_NULL, "The highest non-null threshold_percent across the gates; null "
                              "when no gate has one. An unresolved root gate on a scoped run (issue #1032) "
                              "and a Codecov patch target (issue #882) are left out."),
        "threshold_meets_minimum": _field(
            {"type": ["boolean", "null"]},
            "The Layer 6 level 1 signal: true when a counted gate's threshold_percent is at "
            "least 50; null (unknown) when none is but a counted gate's percentage was not "
            "read, or when a repository holding a go.mod or Cargo.toml has no gate of that "
            "language and none of at least 50 for another, or when a Codecov project status "
            "target is auto or missing, or the only Codecov status is a patch status, and no "
            "other gate decides it (issue #882), or when a scoped run cannot tell "
            "whether the root coverage.py floor governs the scope and that floor would change "
            "the reading (see unmeasured_reason); false "
            "otherwise. Gates counted are those enforced "
            "counts."),
        "unmeasured_reason": _field(
            {"type": ["string", "null"]},
            "Why threshold_meets_minimum is null when no gate of the repository's Go or Rust "
            "module is found: go_rust_gate_form_not_read when the repository holds a go.mod "
            "or Cargo.toml with no gate read for it and none of at least 50 percent for "
            "another language (issue #937), so its gate may be a script this scan does not "
            "read; root_coverage_config_unresolved on a scoped run when the repository "
            "root's coverage.py floor would change the reading but where CI runs coverage "
            "is not resolved (issue #1032); codecov_target_not_read when the only gate that "
            "could reach 50 percent is a Codecov project status with an auto, missing or "
            "non-numeric target, codecov_patch_only when it is a Codecov patch status, which "
            "bounds changed lines only (issue #882); null otherwise."),
        "enforced_meets_minimum": _field(
            {"type": ["boolean", "null"]},
            "The Layer 6 level 1 signal (issue #921): threshold_meets_minimum with a CI run "
            "required. True when it is true and an enforced CI line (unmasked, on ordinary "
            "triggers; lib/ci/ci_masking.py, lib/ci/ci_triggers.py) passes a counted threshold of at "
            "least 50 itself or runs the tool that reads it; null when threshold_meets_minimum "
            "is null or the run cannot be told (see enforced_basis); false otherwise."),
        "enforced_basis": _field(
            {"enum": ["ci_run", "no_gate", "threshold_below_minimum", "threshold_not_read",
                      "unknown_trigger", "check_may_pass", "indirect_run", "included_jobs",
                      "unread_ci_system", "status_check_unconfirmed", "not_run_in_ci", "no_ci",
                      "ci_includes_unresolved"]},
            "The reason for enforced_meets_minimum: ci_run (true); no_gate, "
            "threshold_below_minimum, not_run_in_ci and no_ci (false); threshold_not_read, "
            "unknown_trigger, check_may_pass (the run's failure may not fail its job: pytest "
            "--cov || echo failed; issue #1008), indirect_run (a check target or script such as make test may run "
            "it), included_jobs, unread_ci_system and status_check_unconfirmed (a Codecov "
            "status target, which no CI line runs and which gates a merge only when branch "
            "protection requires it; issue #882) and ci_includes_unresolved (no gate in the checkout, "
            "and a GitLab include the coverage scan does not read could hold one; issue #1350) (null)."),
        "not_detected": _STRINGS,
    },
}

DELIVERY: JsonDict = {
    "description": (
        "How work flows through review to merge (lib/hosting/delivery.py), from one shared sample of "
        "up to 30 changes merged inside the run window, newest merge first (the sample "
        "review_reality reads). A platform block: present only under --platform (absent "
        "otherwise); a refused read is available false with a reason (no_access on HTTP 403), "
        "never zeros. Durations are hours; shares are of merged_count."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "merged_count": _field(_INT, "Merged changes in the sample (at most 30)."),
        "time_to_merge_hours_p50": _hours("Median time from opened to merged"),
        "time_to_merge_hours_p90": _hours("90th percentile time from opened to merged"),
        "first_human_comment_hours_p50": _hours(
            "Median time from opened to the first comment or review by a person other than "
            "the author (bots and agent identities excluded)"),
        "first_human_comment_hours_p90": _hours(
            "90th percentile time from opened to the first human comment or review"),
        "human_commented_share": _share("changes with any human comment or review"),
        "ai_review_share": _share("changes with a review or comment by an AI reviewer other "
                                  "than the author"),
        "approved_share": _share("changes approved by someone other than the author (copied "
                                 "from review_reality)"),
        "self_merged_share": _share("changes merged by their author (copied from "
                                    "review_reality); null also when a change has no author "
                                    "or merger login"),
        "agent_authored_share": _share("changes an agent identity authored"),
        "sample_page_size": _field(
            {"type": ["integer", "null"]},
            "Changes per heavy read of the sample (lib/hosting/merged_sample.py PAGE_SIZE, or half "
            "of it after one retry on HTTP 502 or 504); null when no heavy read was made."),
        "unconfirmed_ai_accounts": _field(
            _INT,
            "Distinct sampled accounts that are name-only AI matches awaiting confirmation in "
            "[identities] (#883): change authors, and on GitLab note authors. A non-zero count "
            "is why the share it would decide reads null."),
    },
}

_TOKENS: JsonDict = {"type": "array", "items": {"type": "string"}}


def _approvals(what: str) -> JsonDict:
    """An approval-integrity count of sampled changes (#1664)."""
    return _field({"type": ["integer", "null"]},
                  f"Sampled changes {what}; null when an account whose bot status is unknown, "
                  "a missing commit or an unreadable time decides it.")

REVIEW_REALITY: JsonDict = {
    "description": (
        "Whether merged changes were reviewed (lib/hosting/review_reality.py), from the shared sample "
        "of up to 30 changes merged inside the run window. A platform block: a refused read is "
        "available false with a reason (no_access on HTTP 403), never zeros. Shares are of "
        "merged_count; no title, number, login or name is written."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "merged_count": _field(_INT, "Merged changes in the sample (at most 30)."),
        "oldest_merged_days_ago": _field({"type": ["integer", "null"]},
                                         "Age in days of the oldest sampled merge; null when no "
                                         "merge time was read."),
        "reviewed_share": _share("changes with a review by an account other than the author "
                                 "(on GitLab also an approval, a human comment or AI review); "
                                 "null also when a GitLab merge request's notes decide nothing"),
        "approved_share": _share("changes approved by an account other than the author"),
        "bot_review_share": _share("changes with review-bot output (a GitHub comment by a bot "
                                   "other than github-actions, a GitLab AI-review note)"),
        "self_merged_share": _share("changes merged by their author; null also when a "
                                    "change has no author or merger login (#1684)"),
        "review_required": _field({"type": ["boolean", "null"]},
                                  "Whether the default branch requires an approving review; "
                                  "null when the rules could not be read."),
        "hollow_required_review": _field(
            {"type": ["boolean", "null"]},
            "review_required and reviewed_share under 0.2; null when either is unknown or "
            "fewer than 5 changes were sampled."),
        "required_approval_bypassed": _field(
            {"type": ["boolean", "null"]},
            "review_required and approved_share under 0.2; null as for hollow_required_review."),
        "merge_queue": _field({"type": ["boolean", "null"]},
                              "GitHub only (#856): merges to the default branch go through a queue. "
                              "True from the rules' merge_queue rule; where the rules or the "
                              "protection could not be read, from a committed merge queue "
                              "(review_rules); null otherwise, never false (a classic-protection queue is not read)."),
        "merge_queue_source": _field({"type": ["string", "null"]},
                                     "ruleset (the platform's rules) or committed (the review_rules "
                                     "block); null when merge_queue is null."),
        "sequence": _field(_TOKENS, "One token per sampled change, oldest merge first: approved, "
                                    "reviewed, unreviewed or unknown, read with the predicates "
                                    "behind approved_share and reviewed_share (#943)."),
        "bot_sequence": _field(_TOKENS, "One token per sampled change, in the order of sequence: "
                                        "bot, none or unknown (review-bot output, #943)."),
        "independent_approval_count": _approvals(
            "approved by a person other than the author (bots, [identities] bots and agents "
            "excluded; lib/hosting/approval_integrity.py, #1664)"),
        "no_independent_approval_count": _approvals(
            "without an approval by a person other than the author"),
        "bot_only_approval_count": _approvals(
            "approved by another account, every one of them a bot"),
        "stale_approval_count": _approvals(
            "whose approvals by people all name a commit other than the head (always null on "
            "GitLab, which gives no reviewed commit)"),
        "approved_after_merge_count": _approvals(
            "whose earliest approval by a person came after the merge (null on GitLab where no "
            "approval time is given)"),
        "self_merged_unapproved_count": _approvals(
            "merged by their author without an approval by a person (unknown, so null, "
            "when an unapproved change has no author or merger login, #1684)"),
        "bot_authored_count": _approvals("authored by a bot"),
    },
}

# Block name -> the block's described fields (no ``type``; each generator adds its own rules).
GUARDRAILS: JsonDict = {
    "description": (
        "Guardrails stated (lib/instructions/guardrails.py): the gates the repository configures at HEAD "
        "(a ruff or flake8 complexity limit, the coverage floor from coverage_gate, pre-commit "
        "hooks, mypy strict) and whether a graded instruction file states each one's rule and "
        "threshold on one line."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "gates": _field(
            {"type": "array", "items": {"type": "object", "properties": {
                "kind": {"enum": ["complexity_limit", "coverage_floor", "pre_commit",
                                  "type_strictness"]},
                "tool": {"type": "string"},
                "rule": {"type": "string"},
                "threshold": _field(_NUM_OR_NULL, "The limit or floor; null for a gate with "
                                                  "none (pre-commit, mypy strict)."),
                "file": {"type": "string"},
                "line": {"type": ["integer", "null"]},
                "stated": {"type": "boolean"},
                "stated_in": _field({"type": ["string", "null"]},
                                    "The first instruction file that states the gate."),
                "snippet": _field({"type": ["string", "null"]},
                                  "A ready one-line sentence for an unstated gate; null when "
                                  "stated. Dropped from counts-only output."),
            }}},
            "Each gate found, one per configuring file."),
        "enforced": _field(_INT, "Gates found."),
        "stated": _field(_INT, "Gates a graded instruction file states."),
        "unstated": _field(_INT, "Gates no graded instruction file states."),
        "stated_pct": _field(
            _NUM_OR_NULL, "The guardrails-stated row's signal: stated as a percentage of "
                          "enforced; null when no gate is found."),
        "stated_pct_reason": _field(
            {"type": "string"}, "no_configured_gates beside a null stated_pct: the row does not "
                                "apply, so the tally reads it not applicable (#1407)."),
        "instruction_files_read": _field(_INT, "Graded instruction files read."),
        "not_read": _STRINGS,
    },
}

_SYSTEMS: JsonDict = {"type": ["array", "integer"],
                      "description": "Agent system ids (lib/instructions/agent_systems.py SYSTEMS)."}
AGENT_CONSISTENCY: JsonDict = {
    "description": (
        "Cross-agent instruction consistency (lib/instructions/agent_consistency.py): the root instruction "
        "files of every agent system present at HEAD (Claude Code, AGENTS.md, Copilot, Cursor, "
        "Windsurf, Cline, Aider, Junie, Amazon Q, Kiro, Continue, Zed), the check commands and "
        "thresholds they disagree on, and how each links to one canonical file."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "systems": _SYSTEMS,
        "systems_total": _field(_INT, "Agent systems with a root instruction file."),
        "applicable": _field({"type": "boolean"},
                             "False with fewer than two systems: nothing to agree with."),
        "canonical": _field({"type": ["string", "null"]},
                            "The canonical file: AGENTS.md when present, else the first root "
                            "file in system order; null with no instruction file."),
        "files": _field(
            {"type": "array", "items": {"type": "object", "properties": {
                "path": {"type": "string"},
                "system": {"type": "string"},
                "link": {"enum": ["canonical", "symlink", "import", "pointer", "config_read",
                                  "mirror", "independent"]},
            }}},
            "Each root-context instruction file, its system and how it links to the canonical."),
        "divergences": _field(
            {"type": "array", "items": {"type": "object", "properties": {
                "kind": {"enum": ["command", "threshold"]},
                "value": _field({"type": "string"}, "The command, or the threshold keyword; "
                                                    "dropped from counts-only output."),
                "named_in": _SYSTEMS,
                "missing_from": _SYSTEMS,
                "stated": {"type": "array"},
            }}},
            "A command one system names and another does not, or a threshold two state "
            "differently."),
        "conflicts": _field({"type": ["integer", "null"]},
                            "The agent-consistency row's level 1 signal: divergences; null "
                            "when not applicable."),
        "unlinked": _field({"type": ["integer", "null"]},
                           "The level 2 signal: systems not linked to the canonical file; null "
                           "when not applicable."),
        "conflicts_reason": _field(
            {"type": "string"}, "fewer_than_two_systems beside a null conflicts: the tally reads "
                                "the condition not applicable (#1407)."),
        "unlinked_reason": _field(
            {"type": "string"}, "fewer_than_two_systems beside a null unlinked: the tally reads "
                                "the condition not applicable (#1407)."),
        "consistent": _field({"type": ["boolean", "null"]},
                             "No divergence and every system linked; null when not applicable."),
        "next_steps": _field(
            {"type": "array", "items": {"type": "object", "properties": {
                "system": {"type": "string"},
                "path": {"type": "string"},
                "pointer": _field({"type": "string"}, "The exact pointer line for the tool; "
                                                      "dropped from counts-only output."),
                "symlink": _field({"type": ["string", "null"]},
                                  "A symlink command; null for Aider (config-only)."),
            }}},
            "One per unlinked system."),
        "not_read": _STRINGS,
    },
}

# The deterministic Layer 0 grade and where the instruction files are (#620, #821).
LAYER_GRADES: JsonDict = {
    "description": (
        "Deterministic layer grades (lib/scoring/layer_grades.py): the best instruction-file grade and "
        "where the agent instruction files are. Tokens and a boolean, kept whole by counts-only "
        "output; no path is carried."),
    "properties": {
        "instruction_presence": _field(
            {"enum": ["root", "nested_only", "stub", "none", None]},
            "root: a file at a root location (CLAUDE.md, AGENTS.md, GEMINI.md, .cursorrules, "
            ".github/copilot-instructions.md and the others instruction_files grades) or one the "
            "tool loads at session start, always loaded. nested_only: no root file, but a nested or "
            "path-scoped file (pkg/AGENTS.md, a .claude/rules file with paths), loaded on demand "
            "where the agent works. stub: every root file holds only headings and blank lines, and "
            "no nested file exists (#922). none: no instruction file at any known location. Null when "
            "there is no root file with a body (none, or only stubs) and the nested_instructions scan "
            "did not run."),
        "instruction_file_present": _field(
            {"type": ["boolean", "null"]},
            "True for root and nested_only, false for stub and none, null with instruction_presence. "
            "Layer 0 level 1 of the default maturity model reads it."),
        "instructions_grade": _field(
            {"type": ["string", "null"]},
            "Best letter grade (A to F) of the files instruction_presence counts: the root files, "
            "else the always-loaded or nested ones, or a stub's. Null only for none."),
    },
}

_CENSUS_COUNT: JsonDict = {"type": ["integer", "null"]}

CHANGE_CENSUS: JsonDict = {
    "description": (
        "Every change merged in an absolute --period (lib/hosting/merged_census.py, #1668), read "
        "through gh or glab: the population for the auditor to sample. Fails closed: a capped "
        "listing, the call ceiling or a refused read sets population_complete false and every "
        "count null. Absent from a run without --period."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the census could not start."),
        "provider": _field({"type": "string", "enum": ["github", "gitlab"]}, "The platform read."),
        "population": _field({"type": "string", "enum": ["census"]},
                             "census: every change in the period, not the 30-change sample."),
        "period_start": _field({"type": "string"}, "The period's first day, YYYY-MM-DD (UTC)."),
        "period_end": _field({"type": "string"}, "The period's last day, YYYY-MM-DD, inclusive."),
        "population_complete": _field(
            {"type": "boolean"}, "True only when every page was read with no cap or error."),
        "incomplete_reason": _field(
            {"type": "string"}, "Why the census is incomplete: truncated, no_access, not_found, "
                                "inconsistent or the CLI's reason code."),
        "census_calls": _field(_INT, "CLI calls the census made."),
        "census_call_ceiling": _field(_INT, "The most CLI calls a census makes."),
        "merged_count": _field(_CENSUS_COUNT, "Changes merged in the period; null when incomplete."),
        "unlinked_change_count": _field(
            _CENSUS_COUNT, "Changes with no closing issue reference (a mention in the body does "
                           "not count); null when incomplete or a change's references were unread."),
        **{name: _field(_CENSUS_COUNT, f"Census changes {what} (lib/hosting/approval_integrity.py, "
                                       "#1664); null when incomplete or an unknown account decides.")
           for name, what in (
               ("independent_approval_count", "approved by a person other than the author"),
               ("no_independent_approval_count", "without such an approval"),
               ("bot_only_approval_count", "approved by other accounts, every one a bot"),
               ("stale_approval_count", "whose people approved an older commit (null on GitLab)"),
               ("approved_after_merge_count", "first approved by a person after the merge"),
               ("self_merged_unapproved_count", "merged by their author with no such approval"),
               ("bot_authored_count", "a bot authored"))},
        "reconciliation_complete": _field(
            {"type": "boolean"},
            "True only when every first-parent default-branch commit in the period was matched to a "
            "change or found unlinked (lib/hosting/commit_reconcile.py, #1670)."),
        "reconciliation_incomplete_reason": _field(
            {"type": "string"},
            "Why the reconciliation is incomplete: census_incomplete, truncated (the lookup ceiling "
            "or a second gateway error), shallow_clone, no_default_branch, git_error or the CLI's "
            "reason code."),
        "commit_count": _field(_CENSUS_COUNT, "First-parent default-branch commits whose committer "
                                              "date is in the period; null when the clone was unread. "
                                              "A commit made before the period and pushed in it keeps "
                                              "its earlier date and is not counted, so fetch first and "
                                              "read an unlinked count of 0 as no proof of no direct push."),
        "linked_commit_count": _field(_CENSUS_COUNT, "Commits matched to a census change into the "
                                                     "default branch by its merge commit or a per-commit "
                                                     "lookup; null when incomplete."),
        "unlinked_commit_count": _field(_CENSUS_COUNT, "Commits no merged change carried (a direct "
                                                       "push); null when incomplete."),
        "bot_identity_unlinked_count": _field(
            _CENSUS_COUNT, "Of the unlinked commits, those whose author is an [identities] bots "
                           "account. They stay in unlinked_commit_count, since anyone can set an "
                           "author address; null when incomplete."),
        "commit_lookups": _field(_INT, "REST calls made: the default-branch read and the "
                                       "per-commit lookups, retries included."),
        "commit_lookup_ceiling": _field(_INT, "The most REST calls a reconciliation makes."),
    },
}

_COUNT_OR_NULL: JsonDict = {"type": ["integer", "null"]}
_CODE: JsonDict = {"type": "string"}

DEPLOY_CONTROLS: JsonDict = {
    "description": (
        "Whether production deployment environments require a reviewer "
        "(lib/hosting/deploy_controls.py, #1666), read through gh or glab. Production environments "
        "are those [change_controls] environments names, else any named production or prod. A "
        "platform block: a refused environment list is available false with a reason, never zeros; "
        "a count the tier or token cannot read is null with its reason code."),
    "properties": {
        "available": {"type": "boolean"},
        "reason": _field({"type": "string"}, "Why the block is unavailable."),
        "provider": _field({"type": "string", "enum": ["github", "gitlab"]}, "The platform read."),
        "configured": _field({"type": "boolean"},
                             "True when [change_controls] environments named the production "
                             "environments, false when the default names applied."),
        "production_environments": _field(
            _INT, "Production environments found; 0 means none, which a reader takes as not "
                  "applicable, never unmet."),
        "unreviewed_count": _field(
            _COUNT_OR_NULL, "Production environments a deployment reaches with no required "
                            "reviewer; null when the protection settings could not be read."),
        "unreviewed_count_reason": _field(_CODE, "Why unreviewed_count is null (a reason code)."),
        "self_review_allowed_count": _field(
            _COUNT_OR_NULL, "Reviewed production environments where the person who started the "
                            "deployment may approve it (GitHub prevent_self_review false; GitLab "
                            "allow_pipeline_trigger_approve_deployment true); null when not read."),
        "self_review_allowed_count_reason": _field(
            _CODE, "Why self_review_allowed_count is null (a reason code)."),
    },
}

BLOCK_SCHEMAS: dict[str, JsonDict] = {
    "agent_consistency": AGENT_CONSISTENCY,
    "agent_outcome": AGENT_OUTCOME,
    "ai_usage": AI_USAGE,
    "change_census": CHANGE_CENSUS,
    "change_controls": CHANGE_CONTROLS,
    "ci_checks": CI_CHECKS,
    "concurrency": CONCURRENCY,
    "coverage_gate": COVERAGE_GATE,
    "delivery": DELIVERY,
    "deploy_controls": DEPLOY_CONTROLS,
    "guardrails": GUARDRAILS,
    "review_reality": REVIEW_REALITY,
    "tracker_evidence": TRACKER_EVIDENCE,
    "layer_grades": LAYER_GRADES,
}
