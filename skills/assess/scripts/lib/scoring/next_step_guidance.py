"""Repository-native wording for a maturity model criterion: the change and its "done when".

A team page (``lib/fleet/fleet_next_steps.py``) turns each unmet maturity model criterion into
one next step a team can accept or decline on its own. A signal path such as
``agent_environment.check.named_total`` means nothing to a maintainer without
the plugin, so each step leads with:

- ``change``: the one change that moves the criterion;
- ``done_when``: how a maintainer checks it in the repository's own terms (a
  file state, a command, a CI or platform setting), never a signal path.

The signal expression follows on the page as the optional re-run check.

``guidance(signal, op, value)`` builds the wording from the criterion's own
operator and value, so a caller's maturity model that reuses a signal with another
threshold gets that threshold. It returns ``None`` for a signal it has no
wording for, or an operator/value shape the wording does not fit; the page
then states the signal expression alone. ``measure_hint(signal)`` says why a
signal can be unavailable and how to get it measured, so an ``unknown`` level
reads as a measurement gap, not a setback.

The wording is keyed by signal alone. Why a step matters is keyed by the criterion's row
and level in the check manifest, so the page reads it from ``lib.fleet.fleet_why.criterion_why``
(#1128), not from here.

Every signal in the shipped ``levels/default.toml`` has wording here
(``tests/test_fleet_next_steps.py`` checks it).

Repository-native wording for a maturity model criterion. `guidance(signal, op, value)` gives
the one change and a "done when" a maintainer checks without the plugin (a file
state, a command, a platform setting), templated on the criterion's own operator and
value. A compound check (`agent_environment.layer5_cap.applies`, no longer read by the
default model since #786 but kept for models that still use it) is worded on the
parts actually unmet: `parts` reads a repository's `layer5_cap.unmet` tokens, the page
passes their union across the repositories a step lists and annotates each repository
with its own. `guidance` returns `None` for a signal or shape it has no wording for, and the page
then states the signal expression alone. `measure_hint(signal)` says why a signal can
be unavailable (a full `/assess` run only, a network read, an opt-in pass, a repostate
permission; for the `structure`, `stats_summary` and `promissory_markers` blocks a missing
grimp, networkx, lizard or `rg`, and for `structure_drift` no ownership map). The hint texts are
`next_step_guidance_measure`'s.
Every signal of `levels/default.toml` has wording (tested).
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypedDict

from lib.scoring.levels import Scalar
from lib.scoring.next_step_guidance_backlog import BACKLOG_FLAGS
from lib.scoring.next_step_guidance_contracts import CONTRACT_FLAGS
from lib.scoring.next_step_guidance_guards import GUARD_FLAGS
from lib.scoring.next_step_guidance_hooks import HOOK_FLAGS
from lib.scoring.next_step_guidance_measure import MEASURE_HINTS, SETTING_HINT

# The guardrail deny rule the permissions wording names (#1153); ``/assess --fix`` writes it,
# with the repository's default branch in place of ``main`` (``lib/starter_templates.py``, #1154).
DENY_RULE_EXAMPLE = "Bash(git push origin main)"


class Guidance(TypedDict):
    change: str
    done_when: str


Operand = Scalar | list[Scalar]
Wording = Callable[[str, Operand], Guidance | None]
PartsWording = Callable[[str, Operand, Sequence[str]], Guidance | None]

# The setting names repostate reports, as a maintainer reads them.
SETTING_NAMES = {
    "two_factor": "two-factor authentication requirement",
    "push_rules": "push rules",
    "default_branch_protection": "default branch protection",
    "rulesets": "rulesets",
}

_INSTRUCTION_TEXT = ("the always-loaded Claude Code instructions (root `CLAUDE.md`, the files it "
                     "imports, unscoped `.claude/rules/*.md`)")


def _is_true(op: str, value: Operand) -> bool:
    return (op == "eq" and value is True) or (op == "ne" and value is False)


def _is_false(op: str, value: Operand) -> bool:
    return (op == "eq" and value is False) or (op == "ne" and value is True)


def _number(value: Operand) -> int | float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value


def _percent(value: int | float) -> str:
    return f"{value * 100:g}%"


def _at_least(op: str, value: Operand) -> int | float | None:
    """The lower bound ``gte N`` / ``gt N`` sets, or None for any other shape."""
    number = _number(value)
    return number if number is not None and op in ("gte", "gt") else None


def _share(op: str, bound: int | float) -> str:
    """``gte N`` as "at least N%", strict ``gt N`` as "more than N%"."""
    return f"{'more than' if op == 'gt' else 'at least'} {_percent(bound)}"


def _flag(change: str, done_when: str) -> Wording:
    def wording(op: str, value: Operand) -> Guidance | None:
        return {"change": change, "done_when": done_when} if _is_true(op, value) else None
    return wording


def _flag_count(change: str, done_when: str) -> Wording:
    """Wording for a ``gt 0`` / ``gte 1`` count criterion."""
    def wording(op: str, value: Operand) -> Guidance | None:
        fits = op == "gt" and value == 0 or op == "gte" and value == 1
        return {"change": change, "done_when": done_when} if fits else None
    return wording


def _none_left(change: str, done_when: str) -> Wording:
    """Wording for an ``eq 0`` / ``lt 1`` / ``lte 0`` count criterion."""
    def wording(op: str, value: Operand) -> Guidance | None:
        fits = op == "eq" and value == 0 or op == "lt" and value == 1 or op == "lte" and value == 0
        return {"change": change, "done_when": done_when} if fits else None
    return wording


def _instructions_present(op: str, value: Operand) -> Guidance | None:
    if not (op == "gt" and value == 0 or op == "gte" and value == 1):
        return None
    return {"change": "Add agent instructions in a root `CLAUDE.md` (a one-line `CLAUDE.md` holding "
                      "`@AGENTS.md` counts).",
            "done_when": "A non-empty `CLAUDE.md` is committed at the repository root."}


def _instructions_lines(op: str, value: Operand) -> Guidance | None:
    number = _number(value)
    if number is None or op not in ("lte", "lt"):
        return None
    bound = f"{number:g} lines or fewer" if op == "lte" else f"fewer than {number:g} lines"
    return {"change": f"Cut {_INSTRUCTION_TEXT} to {bound}.",
            "done_when": f"`wc -l` over those files totals {bound}."}


def _check_named(op: str, value: Operand) -> Guidance | None:
    if not (op == "gt" and value == 0 or op == "gte" and value == 1):
        return None
    return {"change": "Name the command an agent runs to check its work (for example `make check` "
                      "or `npm test`) in the agent instruction file.",
            "done_when": "`CLAUDE.md` or `AGENTS.md` names a check command that exists in the "
                         "repository (a Makefile target, a package script or a committed script)."}


def _claims_hold(op: str, value: Operand) -> Guidance | None:
    if not (op == "eq" and value == 0 or op == "lt" and value == 1 or op == "lte" and value == 0):
        return None
    return {"change": "Correct the instruction-file sentences that no longer match the repository. "
                      "One may name a script for CI that CI does not call. Another may name a pin "
                      "a file does not hold, or a file count that is out of date.",
            "done_when": "Each script the instruction files say CI runs appears in the CI "
                         "configuration, and each pin and count they state matches the files."}


_CHECK_NAMED = "check_named"
_SETUP = "setup_or_lockfile"
_LAYER5_PARTS = {
    _CHECK_NAMED: ("name a check command that resolves (a Makefile target, a package script or a "
                   "committed script) in the agent instruction file",
                   "`CLAUDE.md` or `AGENTS.md` names a check command that exists in the repository"),
    _SETUP: ("commit a lockfile for every dependency manifest, or a setup (`.devcontainer/`, a "
             "setup script, `copilot-setup-steps`)",
             "every dependency manifest has its lockfile committed, or a devcontainer or setup "
             "script is committed"),
}


def _layer5_cap(op: str, value: Operand, parts: Sequence[str] = ()) -> Guidance | None:
    """Worded on the cap's ``unmet`` tokens when known; both halves when not."""
    if not _is_false(op, value):
        return None
    known = [p for p in (_CHECK_NAMED, _SETUP) if p in parts]
    chosen = known or [_CHECK_NAMED, _SETUP]
    change = " and ".join(_LAYER5_PARTS[p][0] for p in chosen)
    done = ", and ".join(_LAYER5_PARTS[p][1] for p in chosen)
    return {"change": change[0].upper() + change[1:] + ".", "done_when": done[0].upper() + done[1:] + "."}


_RUNGS = {
    1: ("Emit runtime telemetry (OpenTelemetry, Prometheus, an APM agent or structured logging).",
        "The service's code or configuration initialises a telemetry library or structured logger."),
    2: ("Tell the agent where runtime truth lives in an `OBSERVABILITY.md` or runbook.",
        "An `OBSERVABILITY.md` or runbook is committed and names the dashboards, logs and traces."),
    3: ("Give the agent a path it can call to runtime state. Use an MCP server or repository "
        "skill over logs and metrics, or a documented, runnable query command.",
        "The repository commits an MCP server entry, a skill or a documented command that "
        "returns live logs or metrics."),
}


def _observability(op: str, value: Operand) -> Guidance | None:
    bound = _at_least(op, value)
    if bound is None:
        return None
    rung = int(bound) + (1 if op == "gt" else 0)
    if rung not in _RUNGS:
        return None
    change, done_when = _RUNGS[rung]
    return {"change": change, "done_when": done_when}


def _reviewed(op: str, value: Operand) -> Guidance | None:
    bound = _at_least(op, value)
    if bound is None:
        return None
    share = "some" if op == "gt" and bound == 0 else f"{_share(op, bound)} of the"
    return {"change": f"Have {share} merged pull requests reviewed by someone other than the "
                      "author before merge.",
            "done_when": "Branch protection or a ruleset on the default branch requires a pull "
                         "request review. The merged pull requests show a review by a "
                         "second account."}


def _approved(op: str, value: Operand) -> Guidance | None:
    bound = _at_least(op, value)
    if bound is None:
        return None
    return {"change": f"Require an approving review before merge ({_share(op, bound)} of "
                      "merged pull requests approved by someone other than the author).",
            "done_when": "Branch protection or a ruleset on the default branch requires at least "
                         "one approving review."}


def _modularity(op: str, value: Operand) -> Guidance | None:
    bound = _at_least(op, value)
    if bound is None:
        return None
    return {"change": "Group the code into modules that import mostly within themselves, so the "
                      "import graph splits into clear communities.",
            "done_when": f"The import graph's modularity (Newman Q) is {'above' if op == 'gt' else 'at least'} "
                         f"{bound:g} on the next run."}


def _front_doors(op: str, value: Operand) -> Guidance | None:
    bound = _at_least(op, value)
    if bound is None:
        return None
    return {"change": "Import other packages through their public entry point (the package "
                      "itself), not their internal submodules.",
            "done_when": f"{_share(op, bound)[0].upper()}{_share(op, bound)[1:]} of imports that "
                         "cross a package boundary name the package, not one of its submodules."}


def _suppressions_present(op: str, value: Operand) -> Guidance | None:
    if not (op == "gt" and value == 0 or op == "gte" and value == 1):
        return None
    return {"change": "Run a linter over the code in CI and the agent's check command.",
            "done_when": "A linter (ruff, ESLint, golangci-lint or similar) is configured and run "
                         "by CI; its suppressions (`noqa`, `eslint-disable`, `nolint`) appear "
                         "where a finding is accepted."}


def _suppressions_stale(op: str, value: Operand) -> Guidance | None:
    number = _number(value)
    if number is None or op not in ("lte", "lt"):
        return None
    bound = f"{number:g} or fewer" if op == "lte" else f"fewer than {number:g}"
    return {"change": "Fix the findings behind long-lived bare lint suppressions, or give each "
                      "kept one an inline reason.",
            "done_when": f"{bound[0].upper()}{bound[1:]} suppressions without a reason have "
                         "survived repeated edits to their file."}


def _ownership_map(op: str, value: Operand) -> Guidance | None:
    if not (op == "gt" and value == 0 or op == "gte" and value == 1):
        return None
    return {"change": "Declare module ownership and boundaries in a `CODEOWNERS` file or an "
                      "`ARCHITECTURE.md`.",
            "done_when": "A committed `CODEOWNERS` or `ARCHITECTURE.md` names paths that exist in "
                         "the repository."}


def _boundary_map(op: str, value: Operand) -> Guidance | None:
    if not (op == "gt" and value == 0 or op == "gte" and value == 1):
        return None
    return {"change": "Declare module boundaries: a `CODEOWNERS` line per module path, or an "
                      "`ARCHITECTURE.md` that names two or more module paths.",
            "done_when": "A committed `CODEOWNERS` line, or two or more `ARCHITECTURE.md` "
                         "references, name a module path that matches a tracked, non-excluded "
                         "source file. A catch-all such as `*` or `/**`, an extension glob such "
                         "as `*.py`, `.github/` or a docs-only path does not count."}


def _file_size(op: str, value: Operand) -> Guidance | None:
    number = _number(value)
    if number is None or op not in ("lte", "lt"):
        return None
    bound = f"{number:g} lines or fewer" if op == "lte" else f"fewer than {number:g} lines"
    return {"change": f"Split large source files and enforce a file-size limit in CI, so 95% of "
                      f"production source files stay at {bound}.",
            "done_when": f"A CI check turns the job red for a file over the limit, and 95% of source files are "
                         f"{bound}."}


def _stale_docs(op: str, value: Operand) -> Guidance | None:
    number = _number(value)
    if number is None or op not in ("lte", "lt"):
        return None
    bound = f"{number:g}% or fewer" if op == "lte" else f"fewer than {number:g}%"
    return {"change": "Update each doc whose code has changed since the doc last changed. "
                      "Regenerate each generated doc whose source has changed. Keep docs current "
                      "in the same pull request as the code they describe.",
            "done_when": f"{bound[0].upper()}{bound[1:]} of the docs that describe a part of "
                         "the code are stale. A doc is stale when its code had more than two "
                         "changes since the doc last changed (the `/assess` staleness ratio "
                         "above 2). A generated doc is stale when its declared source changed "
                         "after the doc was generated."}


def _guardrails_stated(op: str, value: Operand) -> Guidance | None:
    number = _at_least(op, value)
    if number is None:
        return None
    share = "every gate" if number >= 100 else f"at least {number:g}% of the gates"
    return {"change": "Add the one-line snippet `/assess` gives to `CLAUDE.md` or `AGENTS.md` for "
                      "each configured gate they do not state yet. Such gates are a complexity "
                      "limit, a coverage floor, pre-commit hooks or mypy strict. The next session "
                      "then knows the rule before it runs into it.",
            "done_when": f"A graded instruction file states {share} the repository configures. "
                         "Each states the rule and its threshold on one line, for example "
                         "\"Functions stay under complexity 15 (ruff C901): run `ruff check .`\"."}


def _agents_agree(op: str, value: Operand) -> Guidance | None:
    if not (op == "eq" and value == 0):
        return None
    return {"change": "Make each agent's instruction file name the same test and lint commands, "
                      "and the same coverage, complexity and line-length numbers. The simplest way "
                      "is to keep them in `AGENTS.md` only.",
            "done_when": "No check command or threshold is named in one tool's instruction file "
                         "and absent from, or different in, another's."}


def _agents_linked(op: str, value: Operand) -> Guidance | None:
    if not (op == "eq" and value == 0):
        return None
    return {"change": "Keep `AGENTS.md` as the one canonical source. Replace each other tool's "
                      "file with the pointer line `/assess` gives for it, or make it a symlink to "
                      "`AGENTS.md`. The pointer is `@AGENTS.md` for Claude Code and Gemini CLI, "
                      "`#[[file:AGENTS.md]]` for Kiro, and `read: AGENTS.md` in "
                      "`.aider.conf.yml`.",
            "done_when": "Every agent system's root instruction file is `AGENTS.md`, a symlink to "
                         "it, an `@AGENTS.md` import or a line pointing to it."}


def _setting(name: str) -> Wording:
    label = SETTING_NAMES.get(name, f"`{name}` setting")

    def wording(op: str, value: Operand) -> Guidance | None:
        if op == "eq" and isinstance(value, str):
            return {"change": f"Set the group's {label} to `{value}`.",
                    "done_when": f"The group settings page shows the {label} as `{value}`."}
        if op == "in" and isinstance(value, list):
            options = ", ".join(f"`{v}`" for v in value)
            return {"change": f"Set the group's {label} to one of {options}.",
                    "done_when": f"The group settings page shows the {label} as one of {options}."}
        if op == "ne" and isinstance(value, str):
            return {"change": f"Change the group's {label} from `{value}`.",
                    "done_when": f"The group settings page no longer shows the {label} as `{value}`."}
        return None
    return wording


_WORDING: dict[str, Wording] = {
    "nested_instructions.budget.claude_code.bytes": _instructions_present,
    "layer_grades.instruction_file_present": _flag(
        "Commit a `CLAUDE.md` or `AGENTS.md` at the repository root. It says how to build, test "
        "and find the code. If one holds only headings, fill it in.",
        "`git ls-files` lists a `CLAUDE.md`, `AGENTS.md` or `.github/copilot-instructions.md` "
        "with more than headings in it."),
    "nested_instructions.budget.claude_code.lines": _instructions_lines,
    "agent_environment.check.named_total": _check_named,
    "agent_environment.pinning.unlocked_total": _none_left(
        "Commit a lockfile beside every dependency manifest (`uv.lock`, `package-lock.json`, "
        "`go.sum`, `Cargo.lock` or similar), or pin every requirement with `==`.",
        "Every dependency manifest has its lockfile committed in its directory or a parent."),
    "ci_checks.test_or_lint_configured": _flag(
        "Run the test suite or linter in CI: a GitHub Actions workflow or `.gitlab-ci.yml` job "
        "whose script runs it (`make test`, `pytest`, `npm test`, `uv run ruff check`).",
        "A workflow in `.github/workflows/` or `.gitlab-ci.yml` has a step that runs a test or "
        "lint command."),
    "ci_checks.enforced_check_runs": _flag(
        "Run the test suite or linter in CI on pull requests or pushes, so an error stops the "
        "job. Examples are `make test`, `pytest`, `npm test` and `uv run ruff check`. Remove "
        "`|| true` / `continue-on-error` / `allow_failure` from the step that runs the check, or "
        "re-raise the status after `set +e`.",
        "A workflow in `.github/workflows/` or `.gitlab-ci.yml` has a step that runs a test or "
        "lint command. The step is not masked and runs on ordinary changes. "
        "`ci_checks.masked_check_commands` and `off_trigger_check_commands` count the others."),
    "ci_checks.enforced_test_runs": _flag(
        "Run the test suite in CI on pull requests or pushes, so a broken test stops the job. "
        "Examples are `pytest`, `npm test`, `go test ./...` and `make test`. A linter alone does "
        "not count. Remove `|| true` and `continue-on-error` from the step that runs the tests. "
        "Remove `allow_failure` too. After `set +e`, re-raise the status.",
        "A workflow in `.github/workflows/` or `.gitlab-ci.yml` has a step that runs a test "
        "command. The step is not masked and runs on ordinary changes."),
    "ci_checks.lint_runs": _flag(
        "Run a linter or type checker in CI on pull requests or pushes, so a finding stops the "
        "job. Call it from a GitHub Actions or `.gitlab-ci.yml` step, such as `ruff check .`, "
        "`npx eslint .`, `mypy src`, `golangci-lint run` or `make lint`. The step uses no "
        "`|| true`, `continue-on-error` or `allow_failure`.",
        "A workflow in `.github/workflows/` or `.gitlab-ci.yml` has a step that runs a linter "
        "command (`ruff check .`, `eslint`, `mypy`, `make lint`), not only `--version`."),
    "instruction_claims.failed": _claims_hold,
    "observability.rung": _observability,
    "structure.modularity_q": _modularity,
    "structure.front_door_ratio": _front_doors,
    "structure.cross_package_edges": _flag_count(
        "Split the code into more than one top-level package, with imports between them.",
        "At least one module imports from a different top-level package of the repository."),
    "promissory_markers.families.suppression.total": _suppressions_present,
    "promissory_markers.families.suppression.stale": _suppressions_stale,
    "structure_drift.tier_0.boundary_patterns": _boundary_map,
    "structure_drift.tier_0.matched_patterns": _ownership_map,
    "promissory_markers.aging_reliable": _flag(
        "Assess a full-history clone, not a shallow or squashed one, so lint suppressions can "
        "be aged.",
        "`git rev-parse --is-shallow-repository` prints `false` and most changed files have "
        "more than one commit in the history."),
    "stats_summary.loc_by_class.source.p95": _file_size,
    "doc_staleness.summary.stale_pct": _stale_docs,
    "guardrails.stated_pct": _guardrails_stated,
    "agent_consistency.conflicts": _agents_agree,
    "agent_consistency.unlinked": _agents_linked,
    "contributor_files.guide.present": _flag(
        "Commit a `CONTRIBUTING.md` at the root, in `.github/` or in `docs/`. It says how to "
        "build, test and shape a change.",
        "`git ls-files` lists a `CONTRIBUTING` file at the root, in `.github/` or in `docs/`."),
    "skill_library.present": _flag(
        "Commit a `skills/<name>/SKILL.md` (or `.claude/skills/<name>/SKILL.md`) for a procedure "
        "the team repeats. Give it frontmatter with a `name` and a `description` of when to use it.",
        "`git ls-tree -r HEAD --name-only` lists a committed `SKILL.md` with a `name` and a `description` under `skills/`, a harness "
        "folder's `skills/` or `plugins/<name>/skills/`, outside `node_modules`, vendored and fixture folders."),
    "contributor_files.policy.present": _flag(
        "Commit a `SECURITY.md` at the root, in `.github/` or in `docs/`. In it, say how to report "
        "a vulnerability privately, or link GitHub private vulnerability reporting.",
        "`git ls-files` lists a `SECURITY` file at the root, in `.github/` or in `docs/`, or the "
        "owner's public `.github` repository holds one."),
    "ci_model_jobs.ungated": _none_left(
        "Gate each CI job the report names that calls a model. Run it only when prompts, skills or "
        "instruction files change (a `paths:` filter), or nightly, or on a label. Cancel "
        "superseded runs. Sample the eval cases or cache results by content hash. Use the cheapest "
        "model that still tells a good result from a bad one. Move rule-checkable assertions into "
        "ordinary tests.",
        "No CI job that calls a model API runs on every default-branch push or pull request "
        "update without a limit. A limit is a `paths:` filter, a schedule or manual trigger, a "
        "label, or GitLab `rules:changes:`."),
    "ci_model_jobs.agent_evals.present": _flag(
        "Keep the agent's eval cases in an `evals/` folder. Commit a baseline beside them: a "
        "snapshot, recorded model responses or a tool-budget file. Run the folder in a CI job.",
        "A CI command names an eval folder that calls a model, and that folder holds a committed "
        "baseline the run compares against."),
    "agent_ops.summary.agent_jobs_least_privilege": _flag(
        "Give each workflow job that runs an agent `permissions:` with no write scope, such as "
        "`contents: read` or `read-all`. Move writes into a separate job that `needs:` the agent "
        "job, or into GitHub Agentic Workflows `safe-outputs:`.",
        "Every job that runs an agent has its own or its workflow's `permissions:` with no `write` "
        "value (`id-token: write` aside). No job-level override sets it back to `write`."),
    # A hazard (polarity hazard): its criterion reads the harm, so the wording says how to clear it.
    "agent_ops.summary.agent_job_write_access": _flag_count(
        "Drop the write scopes from each agent job's `permissions:` and do the writes in a job "
        "that `needs:` it, or in GitHub Agentic Workflows `safe-outputs:`. A `max-turns` cap "
        "limits cost, not what the token can do.",
        "No job that runs an agent has a `write` scope, unless the writes happen in another job "
        "that `needs:` it, or in `safe-outputs:`."),
    "agent_ops.summary.agent_instruction_rewrite": _flag_count(
        "Add CODEOWNERS lines that give an owner to each of these files. They are `AGENTS.md`, "
        "`CLAUDE.md`, other instruction files, agent workflows, their gh-aw `.lock.yml` files and "
        "the CODEOWNERS file. Do the same for local workflows and actions an agent workflow "
        "runs. Also give an owner to each committed file a gh-aw "
        "source's frontmatter `imports:` names, and to each file those import. "
        "Require code-owner review on the default branch. Make each gh-aw file in "
        "`agent_instruction_rewrite_unread_files` readable: a closing `---`, `imports:` a YAML list.",
        "No agent job that can write files runs while a protected file has no owner or an "
        "unreadable import list. Protected files are instruction files, the job's workflow, its "
        "`.lock.yml`, files it imports and the CODEOWNERS file."),
    "ci_hazards.skip_labels": _flag_count(
        "Drop the label condition from the jobs' `if:` lines, or keep it only on jobs that check "
        "nothing; scope a skip with a `paths` filter so the checks still run on code changes.",
        "No pull request label skips every check job of the workflows that run checks on pull requests."),
    "ci_hazards.test_failures_ignored": _flag_count(
        "Remove `-Dmaven.test.failure.ignore=true` and `testFailureIgnore` from the CI command, the "
        "Jenkinsfile and the poms; quarantine a flaky test by name instead.",
        "No CI file, Jenkinsfile, `.mvn/maven.config`, reactor pom or followed CI step sets "
        "`maven.test.failure.ignore` or `testFailureIgnore` to true."),
    "ci_hazards.instructions_unchecked": _flag_count(
        "In one or more workflows that check pull requests, remove the instruction files from "
        "`paths-ignore`, or add them to the `paths` filter.",
        "Every instruction file is on the paths of a workflow that runs checks on pull requests."),
    "ai_governance.enforced": _flag(
        "Add a workflow on `pull_request` that looks for the AI disclosure your policy asks for. "
        "It reads the pull request body or the commit trailers. It turns the check red, or adds a "
        "label.",
        "A workflow on pull requests reads the pull request body or the commit trailers for an AI "
        "disclosure or attribution marker. It turns the check red or labels on it."),
    "ai_governance.policy_declared": _flag(
        "Commit an `AI_POLICY.md` at the root, in `.github/` or in `docs/`. A pull request "
        "template checkbox that asks the author to disclose AI assistance also counts.",
        "An `AI_POLICY.md` is committed at a fixed path, or a pull request template checkbox asks for AI disclosure."),
    "secrets_guard.configured": _flag(
        "Add a secrets hook to `.pre-commit-config.yaml` (gitleaks or detect-secrets), or a secrets "
        "scan step to CI.",
        "`.pre-commit-config.yaml` names a secrets hook, or a CI file runs a secrets scan."),
    "secrets_guard.enforcement.present": _flag(
        "Add a secrets scan step to CI that runs on each push or pull request. Examples are "
        "`gitleaks/gitleaks-action`, `trufflesecurity/trufflehog` and GitLab's `Secret-Detection` "
        "template. A pre-commit hook alone is not enough: `--no-verify` skips it.",
        "A workflow in `.github/workflows/`, or a plain job in `.gitlab-ci.yml`, runs a secrets "
        "scan. The workflow runs on a push or pull request. The scan can stop the run when it "
        "finds a secret."),
    "skill_personal_data.files_with_personal_data": _none_left(
        "In each skill or agent file the report names, remove the kind of data it lists. The kinds "
        "are email, phone number, home path, IP address, SSH login and key. A placeholder such as "
        "`user@example.com` or `/home/user/` may replace it. Rotate any committed key.",
        "No `SKILL.md`, agent definition or skill `references/` file holds personal data. That is "
        "an email, phone number, personal home path, IP address, SSH login or key. The scan does "
        "not check personal names. It counts credential-shaped assignments for information only."),
    "skill_script_tests.skills_untested": _none_left(
        "Add tests for each named skill's scripts in that skill's own folder (`tests/` or "
        "`test_*.py` beside them). Where the report finds them elsewhere, move or copy them in: "
        "tests outside the folder do not ship with the skill. This checks that tests exist, not "
        "how much they cover.",
        "Every skill folder that holds a script also holds a test file (`tests/`, `test_*.py`, "
        "`*_test.py`, `*.test.ts` or similar)."),
    "skill_disclosure.files_breaking": _none_left(
        # #1845: progressive disclosure, not only moving detail out. A split that leaves
        # SKILL.md long can still drop instructions (#1841), so a body over the limit gets a router.
        "In each `SKILL.md` or agent definition the report names, fix the rule it breaks. Give "
        "each a `name` and a `description` of at most 1024 characters. Keep a skill's `name` to 64 "
        "lowercase letters, digits or hyphens. Write its `description` in the third person. "
        "Write paths with forward slashes. Move an instruction tied to a date under an \"Old "
        "patterns\" heading. Link each reference from "
        "`SKILL.md` to a file that exists. For a body over the limit, make the file a router: "
        "the steps, decisions, triggers and refusals, and at each step the reference to read. "
        "Move data, tables, examples and long detail into `references/` files linked straight "
        "from `SKILL.md`, one level deep. Give a long reference a contents list. Then run the same "
        "tasks several times on the old and new versions, not once.",
        "Every `SKILL.md` and agent definition has a body of 500 lines or fewer and about 5,000 "
        "tokens (20,000 characters) or fewer. Each has a `name` and a `description` of 1024 "
        "characters or fewer. Every `references/` link resolves straight from it. No path uses a "
        "backslash and no instruction outside an \"Old patterns\" section is tied to a date."),
    "coverage_gate.configured": _flag(
        "Make the test run exit non-zero when line coverage drops below a floor.",
        "The test command CI runs enforces a coverage threshold (`fail_under` in `pyproject.toml`, "
        "`--cov-fail-under`, Jest `coverageThreshold` or similar), and a run below it exits non-zero."),
    "coverage_gate.threshold_meets_minimum": _flag(
        "Make the test run exit non-zero when line coverage drops below a threshold of at least 50 "
        "percent (a JaCoCo ratio of at least `0.50`).",
        "A committed coverage threshold of at least 50 percent (`fail_under = 50` in "
        "`pyproject.toml`, `--cov-fail-under=50`, Jest `coverageThreshold`, JaCoCo `<minimum>0.50"
        "</minimum>`, go-test-coverage `threshold: total: 50`, `cargo tarpaulin --fail-under 50`, "
        "or similar) is in the repository as a number, not a variable. A threshold "
        "below 50 does not count, even when measured coverage is higher."),
    "coverage_gate.enforced_meets_minimum": _flag(
        "Run the coverage check in CI on pull requests or pushes, with a threshold of at least 50 "
        "percent. A drop below it then stops the job. Examples are "
        "`pytest --cov --cov-fail-under=80`, or `pytest --cov` with `fail_under = 80` in "
        "`pyproject.toml`.",
        "A coverage threshold of at least 50 percent is committed. A CI step passes it, or runs "
        "the tool that reads it (`pytest --cov`, `coverage report`, `jest --coverage`, "
        "`mvn verify`). The step is not masked and runs on ordinary changes. A threshold no "
        "CI step runs does not count (`coverage_gate.enforced_basis` names the reason)."),
    "test_pressure.mutation_run": _flag(
        "Run mutation testing against the test suite.",
        "A mutation tool (mutmut, Stryker, PIT or similar) is configured in the repository and a "
        "run of it completes."),
    "review_evidence.present": _flag(
        "Commit an AI review step to CI, or have someone other than the author review merged "
        "changes. A step can be a workflow step that runs `anthropics/claude-code-action`, or a "
        "GitLab AI review component. An AI review app's config file, such as `.coderabbit.yaml`, "
        "also counts.",
        "A tracked CI file or review config runs an AI review on each change, or the merged "
        "changes show a review by a second account."),
    "review_reality.reviewed_share": _reviewed,
    "review_reality.approved_share": _approved,
    "agent_ops.summary.permissions_encoded": _flag(
        "Commit a guardrail as a deny rule, such as `\"permissions\": {\"deny\": "
        f"[\"{DENY_RULE_EXAMPLE}\"]}}` in `.claude/settings.json`. Deny rules hold in every "
        "permission mode, auto mode included. If your organisation sets this centrally, run with "
        "`--managed-settings`.",
        "A tracked `.claude/settings.json` lists a scoped `permissions` entry. An allow of every "
        "command, such as `Bash(*)`, does not count. Or a tracked `.vscode/settings.json` lists a "
        "scoped `chat.tools.terminal.autoApprove` rule. There, `\"rm\": false` refuses a command "
        "and `\"*\"` does not count. Or, with `--managed-settings`, a managed settings source on "
        "the machine lists one."),
    "agent_ops.summary.agent_work_present": _flag(
        "Commit the agent work the repository runs on a schedule or trigger. One form is a "
        "workflow with a `schedule`, `issues`, `issue_comment` or `pull_request` trigger whose "
        "steps run an agent. Such steps use `anthropics/claude-code-action`, `claude -p`, "
        "`codex exec` or a named model. A GitHub Agentic Workflows source in "
        "`.github/workflows/*.md`, or a file under `.claude/routines/`, also counts.",
        "A tracked routine file, or a tracked scheduled or issue or pull request workflow that runs "
        "an agent, directly or through a local reusable workflow."),
    **{signal: _flag(change, done) for signal, (change, done) in BACKLOG_FLAGS.items()},  # #1324
    **{signal: _flag(change, done) for signal, (change, done) in GUARD_FLAGS.items()},  # #854
    **{signal: _flag(change, done) for signal, (change, done) in CONTRACT_FLAGS.items()},  # #852, #853
    **{signal: _flag(change, done) for signal, (change, done) in HOOK_FLAGS.items()},  # #846
}
_WORDING.update({f"{name}.value": _setting(name) for name in SETTING_NAMES})


# Signals whose wording depends on which part of a compound check is unmet,
# read from the repository's own block by ``parts``.
_PARTS_WORDING: dict[str, PartsWording] = {"agent_environment.layer5_cap.applies": _layer5_cap}
_PARTS_PATH = {"agent_environment.layer5_cap.applies": ("agent_environment", "layer5_cap", "unmet")}


def parts(signal: str, scans: Mapping[str, Any]) -> list[str]:
    """The unmet-part tokens a repository's block reports for ``signal`` (empty when none)."""
    node: Any = scans
    for key in _PARTS_PATH.get(signal, ()):
        node = node.get(key) if isinstance(node, dict) else None
    if isinstance(node, str):
        return [node]
    return sorted(str(p) for p in node) if isinstance(node, list) and signal in _PARTS_PATH else []


def guidance(signal: str, op: str, value: Operand, unmet_parts: Sequence[str] = ()) -> Guidance | None:
    """The repository-native change and done-when for one criterion, or None.

    ``unmet_parts`` (from ``parts``, across the repositories the step lists)
    narrows the wording of a compound check to the parts actually unmet."""
    if signal in _PARTS_WORDING:
        return _PARTS_WORDING[signal](op, value, unmet_parts)
    wording = _WORDING.get(signal)
    return wording(op, value) if wording else None


def measure_hint(signal: str) -> str:
    """Why ``signal`` can be unavailable and how to get it measured."""
    block = signal.split(".", 1)[0]
    if block in SETTING_NAMES or block in ("scope", "provider"):
        return SETTING_HINT
    return MEASURE_HINTS.get(
        block,
        f"The `{block}` scan reported it unavailable or did not run: check the fleet run's "
        "`--scans` and its `logs/` directory.")
