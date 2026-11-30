"""Why a signal can be unavailable, the text ``next_step_guidance.measure_hint`` returns (#1735).

``MEASURE_HINTS`` holds one hint per block, keyed by a signal's first path segment, and
``SETTING_HINT`` the hint for a group setting repostate could not read. ``NEEDS`` words a block a
missing tool leaves unavailable. The secrets guard and coverage gate hints on an unread GitLab
include are ``next_step_guidance_includes``'s (#1350); the backlog, repo guard and API
compatibility hints sit beside their wording. The texts follow the plain-language rules
(``lib/plain_language.py``). It sits apart from ``next_step_guidance.py`` to keep that file under
its size ceiling. Tests: ``tests/test_fleet_next_steps.py``, ``tests/test_plain_language.py``.
"""
from __future__ import annotations

from lib.scoring.next_step_guidance_backlog import BACKLOG_HINT
from lib.scoring.next_step_guidance_contracts import API_COMPAT_HINT
from lib.scoring.next_step_guidance_guards import GUARD_HINT
from lib.scoring.next_step_guidance_includes import COVERAGE_INCLUDES_HINT, SECRETS_GUARD_HINT

NEEDS = "A headless scan reports the `{}` block unavailable when {}; install it and rerun."

# Why a signal can be unavailable, by its first path segment (the block name).
MEASURE_HINTS = {
    "guardrails": "Not applicable when the `guardrails` scan finds no configured gate. Such "
                  "gates are a ruff or flake8 complexity limit, a coverage floor, pre-commit "
                  "hooks or mypy strict. With nothing to state there is no share to measure "
                  "(`stated_pct_reason: no_configured_gates`).",
    "agent_consistency": "Not applicable when fewer than two agent systems have a root "
                         "instruction file. One system has nothing to agree with, so "
                         "`conflicts` and `unlinked` are null (`applicable: false`, "
                         "reason `fewer_than_two_systems`).",
    "structure": NEEDS.format("structure", "grimp or networkx is not installed (`no_grimp`, "
                               "`no_networkx`)") + " With no import graph the reason names "
                 "the dominant source language. It reads `no_builder:<language>` when no "
                 "builder covers that language, and names a tool that would, "
                 "such as `jdeps`. It reads `no_import_graph_<language>` when its builder "
                 "found nothing to graph. It reads `no_python_packages` for a Python "
                 "repository with no importable package, and `no_source_files` with no "
                 "source at all. An import graph with no edges leaves "
                 "`modularity_q` null (`modularity_reason: no_import_edges`): modules "
                 "that never import each other have no community structure to measure.",
    "stats_summary": NEEDS.format("stats_summary", "lizard is not installed (`no_lizard`)")
                     + " With no production source file scored the file size is not measured "
                     "(`no_source_files`). That is a docs-only repository, or one with only "
                     "tests, fixtures or examples. A percentile of no files says nothing. A stats "
                     "sidecar from an older toolkit has no class split (`no_class_split`); "
                     "rerun `/assess`. A full run with no `complexity-stats.json` "
                     "reads `no_complexity_stats`. The treemap step did not run or did not "
                     "finish, or scored nothing without `scc` on `PATH`. With `scc`, it writes "
                     "an empty set as `files_scored` 0. Install `scc`. After the next `/assess` "
                     "run, check the treemap step's output.",
    "promissory_markers": NEEDS.format("promissory_markers", "`rg` is not on `PATH` "
                                        "(`no_rg`)") + " A repository with no lint "
                          "suppressions has no `suppression` family, so it is not measured there "
                          "too.",
    "structure_drift": "Unavailable (`no_ownership_map`) when the repository commits no "
                       "supported ownership map (`CODEOWNERS`, `ARCHITECTURE.md`, `DESIGN.md`, "
                       "or a `README.md` that declares module boundaries).",
    "observability": "A full `/assess` run and a headless scan both read it from committed "
                     "files. It is unavailable when the scan raised (`scan_failed`). It is also "
                     "unavailable for a scan from an older toolkit, which measured it in a full "
                     "run only.",
    "doc_staleness": "Measured from git history. It is unavailable (`not_git_root`) outside a "
                     "git work tree. The stale share is null on a shallow clone (rescan a "
                     "full-history clone), or where every file has about one commit. It is also "
                     "null when no doc describes a part of the code of its own, or below 20 "
                     "measured docs (`too_few_measured_docs`). Docs kept true by CI are not "
                     "measured (`ci_not_read`) when the scan finds no such check. This also needs a "
                     "CI file in the tree from a system this reader does not parse.",
    "review_reality": "Unavailable (`unsupported_host`) when the remote's host is not GitHub or a "
                      "GitLab host glab reaches. Examples are Bitbucket, Azure DevOps and GitHub "
                      "Enterprise. Neither `--platform` nor `/assess` reads merged changes there. "
                      "If the host is a GitLab, sign glab in to it. Otherwise it "
                      "needs GitHub or GitLab API access; a headless fleet scan makes no network "
                      "calls, so this is not measured there.",
    "review_evidence": "Unknown when no AI review step is committed to CI and review on merged "
                       "changes is not read. A headless fleet scan reads that review with "
                       "`--platform`.",
    "contributor_files": "Not measured (`knowledge_base`) for a knowledge base, which takes no "
                         "code patches. The policy is not measured (`org_policy_not_read`) when the "
                         "repository holds none and the owner's shared `.github` repository was not "
                         "read. Run with `--platform`, or run `/assess` with `gh` signed in.",
    "agent_ops": "Permissions are not measured (`managed_settings_unreadable`) when the repository "
                 "lists none and a managed settings source could not be read. Agent work and the "
                 "agent job scope are not measured (`agent_workflows_unread`) when only another "
                 "repository's reusable workflow may run the agent. The agent job scope is not "
                 "measured (`no_agent_jobs`) when no committed workflow job runs an agent. It is "
                 "also not measured (`agent_job_scope_unread`) when an agent job's `permissions:` "
                 "is an expression or another value the scan cannot read.",
    "skill_library": "Not measured (`not_a_git_repository`) outside a git repository, where the "
                     "committed files cannot be listed.",
    "ai_governance": "Not measured (`no_pr_workflows`) when no workflow runs on pull requests, and "
                     "(`ruby_unread`) when none enforces but a step runs Ruby naming an AI marker.",
    "ci_hazards": "Not measured (`no_pr_checks`) when no GitHub Actions workflow runs a check on pull "
                  "requests. Not measured (`no_ci_files`) when no CI file, Jenkinsfile or root "
                  "`pom.xml` is tracked.",
    "ci_model_jobs": "Not measured (`no_model_jobs`) when no model-calling CI job is detected. "
                     "Not measured (`trigger_unresolved`, `ci_jobs_unread`) when no job is ungated, but "
                     "one could still run on every change. That is a trigger, a condition or a job "
                     "this reader cannot read. "
                     "Agent evals are not measured (`eval_ci_unread`) when an eval suite holds a "
                     "baseline that no CI file read runs. A CI file or include must also have been "
                     "left unread.",
    "instruction_claims": "Not measured (`unchecked_instruction_claims`) when no claim was checked "
                          "but a claim was found that the repository cannot settle, or a file could "
                          "not be read. A file that makes no claim this check reads has no claim to correct.",
    "nested_instructions": "The always-loaded budget is not measured (`no_loaded_instructions`) when "
                           "Claude Code loads no instruction file at launch: there is no budget to keep.",
    "secrets_guard": SECRETS_GUARD_HINT,
    "skill_personal_data": "Not measured (`no_skill_files`) when the repository, or the skill unit, "
                           "holds no `SKILL.md` or agent definition: there is nothing to scan.",
    "skill_script_tests": "Not measured (`no_skill_scripts`) when no skill in the repository, or in "
                          "the skill unit, holds a script: there is nothing to test.",
    "skill_disclosure": "Not measured (`no_skill_files`) when the repository, or the skill unit, "
                        "holds no `SKILL.md` or agent definition: there is nothing to disclose.",
    "agent_environment": "The `agent_environment` scan reported it unavailable or did not run: "
                         "check the fleet run's `--scans` and its `logs/` directory. The lockfile "
                         "check (`unlocked_total`) is also not measured with no dependency manifest "
                         "read (`manifests_total` 0, `no_manifests`): there is nothing to lock. "
                         "Some library ecosystems commit no lock: Composer, published Pub and "
                         "SwiftPM libraries. The scan lists such a library with the note "
                         "`skipped_library` and does not count it. A manifest under an example "
                         "folder (`examples/`, `samples/`, `demos/`) is listed as `skipped_example` "
                         "and not counted either.",
    "ci_checks": "The CI runs tests gate reads `enforced_test_runs` and `test_basis`. It is "
                 "unknown when a CI command may or may not run tests. Examples are `make check`, "
                 "`npm run check`, `pre-commit run` and `mvn package`. So is a test runner the "
                 "scan does not recognise, such as `sbt test`. A linter runs no tests. The cases "
                 "below apply to `test_basis` too. A scan stored without `enforced_test_runs` "
                 "needs a re-run. The other CI signals are unknown when no GitHub Actions or GitLab CI line runs a test or lint command "
                 "that can stop its job. That reading also needs a CI file that pulls jobs from a "
                 "file the run could not read. The check may live there (`basis: included_jobs`). That file is a GitLab "
                 "`include:` whose template is not cloned in the fleet root. It can also be a "
                 "`template:` or `remote:` include, or a reusable workflow from another "
                 "repository. Clone the template into the same reposync root to let the fleet read "
                 "it. `enforced_check_runs` is also unknown when the scan cannot settle the "
                 "check's triggers (`enforced_basis: unknown_trigger`). Examples are no `on:` "
                 "key, a `workflow_call` nobody calls, or a GitLab `rules: if:` on a custom "
                 "variable. Say when the workflow runs: add `push` or `pull_request` triggers, or "
                 "a merge request rule. It is unknown when the only CI line runs a target whose "
                 "recipe the scan does not read (`enforced_basis: check_target`). Examples are "
                 "`make foo`, `npm run foo`, `./scripts/foo.sh` and `docker run img`. Call the "
                 "test command in its own CI step (`make test`, `pytest`) to measure it. It is "
                 "unknown when the only check's exit status may not reach its step "
                 "(`enforced_basis: check_may_pass`). Examples are `pytest || echo failed` and "
                 "`if pytest; then ...; fi`. Others are `until pytest; do break; done`, and "
                 "`pytest && echo ok` with more of the step after it. Run the check on its own "
                 "line, or end the fallback with `exit 1` (`pytest || { echo failed; exit 1; }`). "
                 "It is unknown when the only check runs a committed script the tree does not "
                 "hold (`enforced_basis: script_not_found`, `run: ./ci.sh` with no `ci.sh`). "
                 "Commit the script, or call the test command in its own CI step. It is unknown "
                 "too when the repository commits a CI file of another system (`basis: "
                 "unread_ci_system`). This applies when no GitHub Actions or GitLab CI line runs "
                 "a check. Such systems "
                 "are Jenkins, CircleCI, Azure Pipelines, Buildkite, LUCI, Prow, Zuul and others. "
                 "`unread_ci_files` counts their files. The scanner cannot read those systems, so "
                 "their checks are not measured; nothing in the repository needs to change. It is "
                 "unknown when CI runs off the repository. Under `--platform`, most sampled merged "
                 "pull requests carry a check from a known external CI system (`enforced_basis: "
                 "external_ci`). Offline, the root holds a Prow `OWNERS_ALIASES` file and no CI "
                 "file (`enforced_basis: external_ci_marker`). For `external_ci_marker`, a run "
                 "with `--platform` reads the checks on merged pull requests instead. A scan "
                 "stored before `enforced_check_runs` existed has no such key: re-run the scan to "
                 "measure it. `lint_runs` (the linters practice) is unknown for the same reasons. "
                 "It is also unknown when no CI line calls a linter, but one runs a check target "
                 "or script that may (`lint_basis: check_target`). Examples are `make check`, "
                 "`npm test`, `tox` and `pre-commit run`. The scan does not read recipes. Call "
                 "the linter in its own CI step (`ruff check .`, `make lint`) to measure it.",
    "coverage_gate": "The `coverage_gate` scan reads the threshold unknown when no committed "
                     "threshold is at least 50 percent, but one gate's threshold is not a "
                     "readable percentage. Examples are a variable "
                     "(`--cov-fail-under=${{ env.COV_MIN }}`), an nyc/c8 default, or a Jest "
                     "uncovered-line count. Write the threshold as a number to measure it. A Go "
                     "or Rust repository can also be not measured (`unmeasured_reason` "
                     "`go_rust_gate_form_not_read`). That happens when it has no Go or Rust gate, "
                     "and none of at least 50 percent for another language. The scan does not "
                     "read a script comparing `go tool cover` to a number. It does read "
                     "go-test-coverage's `.testcoverage.yml`, `cargo tarpaulin --fail-under` and "
                     "`cargo llvm-cov --fail-under-lines`. A scoped run of a Python package with "
                     "no coverage.py config of its own can be not measured "
                     "(`root_coverage_config_unresolved`). That happens when the root config's "
                     "floor would decide it, but where CI runs coverage is not resolved. Run "
                     "coverage from the root in CI, or pass `--cov-config`. A Codecov project "
                     "status with `target: auto` (or no target) is not measured "
                     "(`codecov_target_not_read`). So is a patch status alone "
                     "(`codecov_patch_only`). A numeric Codecov target leaves CI not measured "
                     "(`enforced_basis: status_check_unconfirmed`): whether branch protection "
                     "requires the status is not read. To measure the level, run a threshold of "
                     "at least 50 percent in a CI step (`pytest --cov --cov-fail-under=80`). "
                     "The block is unavailable when the scan did not run: check "
                     "the fleet run's `--scans` and its `logs/` directory." + COVERAGE_INCLUDES_HINT,
    "test_pressure": "Only a full `/assess` run with its opt-in mutation pass measures this; a "
                     "headless fleet scan does not.",
    "backlog_ready": BACKLOG_HINT,
    "repo_guards": GUARD_HINT,
    "api_compat": API_COMPAT_HINT,
}
SETTING_HINT = ("repostate could not read this setting (token scope or provider tier); rerun "
                 "repostate with access to group settings and pass them to the fleet run with "
                 "`--settings`.")
