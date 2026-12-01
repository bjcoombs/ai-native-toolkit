# `ASSESS_METHOD_VERSION` history

The version history of `ASSESS_METHOD_VERSION` in `skills/assess/scripts/lib/assess_method.py`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

41 (5.1.0 release): 28 rule changes since 40.
- issue #1745, the doc graph treats docs a tool loads by path as entry points:
  `.agents/skills/*/SKILL.md`, `.github/skills/*/SKILL.md`, a `pull_request_template.md` at
  the root, in `.github/` or in `docs/` and the `PULL_REQUEST_TEMPLATE/*.md` folder in those
  places, `.github/ISSUE_TEMPLATE/*.md` and `.github/copilot-instructions.md`. None is an
  orphan or unreachable, the docs each links count as reachable, and the link-or-delete
  action no longer names one. Other files under `.agents/` and `.github/` read as before.
- issue #1748, the disabled-test marker scan counts only a test switched off. A
  conditional `@pytest.mark.skipif(...)`, `@unittest.skipIf(...)` or
  `@unittest.skipUnless(...)` and the word `xfail` in a sentence no longer
  count; `@pytest.mark.skip`, `@pytest.mark.xfail` and a `pytest.xfail(...)` call still
  do, and a `pytest.skip(...)` call stays uncounted as before. `.mdx` and `.asciidoc`
  files read as prose, like `.md` and `.adoc`: a todo or deprecation counts whole-line
  and no suppression or disabled-test marker is read from them. Fewer disabled-test and
  suppression markers can lift `disabled_test.stale` or `suppression.stale` below the
  Layer 5 or Layer 3 cap, so a repository's Step may move up.
- issue #1750, `change_controls` reads code owner review per branch and whether a CODEOWNERS
  file there names an owner (an uncached contents read for every branch, never the
  checkout). The deterministic report adds one line under the cross-practice
  findings naming each branch that requires code owner review while no CODEOWNERS file names
  an owner, since that rule asks no one. An unread setting or file gives no line. No Step
  effect.
- issue #1753, the agent-job-write-access hazard no longer says nothing stands between an
  outsider's text and the write: its why names the trusted-author guard (a job-level `if:`
  admitting only OWNER, MEMBER or COLLABORATOR), and its HAZARD line names a guarded job after
  the unguarded ones, marked `trusted-author guard`. The hazard count is unchanged
  (maintainer decision). The `core.agent_ops` collector revision moves from 7 to 8.
- lying_map is calibrated (issue #1754). A doc matched to a code directory by its name
  alone (`parallel-docs-tree` with a directory root) now reads confidence low, so the
  low-confidence guard keeps it out of lying_map and stale_hubs ranks it at half weight;
  a match to a module file keeps high. A page in an old version tree of a versioned docs
  tree (every `docs/vN/` beside unversioned pages, otherwise every `vN` but the highest,
  and Docusaurus `versioned_docs/`) is left out of lying_map only: it still counts in
  doc_staleness.summary (measured_docs, stale_docs, stale_pct).
- issue #1755, a dependency manifest under an example folder (a directory named
  example, examples, sample, samples, demo or demos; `lib.path_classes` reads
  `example`) reads note skipped_example and is left out of
  agent_environment.pinning manifests_total and unlocked_total, as a
  skipped_library row is. This loosens `layer-5-ci.2` (`unlocked_total eq 0`):
  a repository whose only unlocked manifests sit in example folders moves from
  unmet to met, or to not measured (`no_manifests`) when example manifests are
  all it has, so a Step can move up. No reading moves down.
- issue #1755, agent_environment.setup_ready and layer5_cap read the same counted
  rows, so they move the same way: a repository with no committed setup whose
  only unlocked manifests sit in example folders reads setup_ready true and no
  setup_or_lockfile cap part. When every listed manifest is skipped, the cap
  reason reads "no counted dependency manifest to install".
- issue #1756, a nested chain of `hidden_coupling` directories reports once, at its deepest
  level: a flagged directory whose crossing file pairs are all crossing pairs of one flagged
  descendant is dropped from `hidden_coupling_findings` and `static_history_disagreement`. A
  parent with a crossing pair no single descendant shares keeps its finding, and so does one
  with no recorded crossing pair. `containment_by_dir` keeps every level and `bleeding_module`
  rows are unchanged, so the finding count, the attention list and the Top 3 can change. No
  condition reads these rows.
- issue #1758, the accretion ratchet reads `reliable: false` with the reason `short_history`
  when the non-merge history it walks spans fewer than 30 days or holds fewer than 30 commits
  (both minimums uncalibrated). A few release snapshots over a few days no longer flag every
  extended file as only ever growing. A `reliable: false` block, for any cause, adds no
  attention rows and no Top 3 action; its files stay in `run-context.json` and the hotspot
  growth line, which reads "history too short to judge" for a short history.
- issue #1759, structure drift reads only drift candidates from a boundary doc's prose: a
  slash command (`/x:next`, or a leading `/` whose first segment the repository lacks), an
  excluded tree (`.git`, `tests/fixtures`), a URL, glob or placeholder, a git ref
  (`refs/notes/x`) and a slug placeholder (`owner/repo`) are no longer listed in
  `empty_ownership_patterns`. A stale path named under several headers of one doc is one row,
  its headers joined in `declared_in`. `total_patterns`, `matched_patterns`,
  `boundary_patterns` and `coverage_ratio` are unchanged. On this repository the Tier 0 list
  falls from 555 to 290 entries.
- issue #1761, when the mutmut 3 pass's uv runner fails because uv cannot obtain the
  `.python-version` interpreter, the pass asks `uv python find` (downloads off) for an
  installed interpreter inside `requires-python` and retries once with `--python` inside the
  same budget, so such a package can now yield mutant records and `mutation_run` can move to
  true. With none installed, the group's reason names the pin and says to update uv or
  install that version.
- issue #1762, the opt-in mutation pass's time budget is configurable: `[mutation]
  budget_seconds` in `.assess/config.toml` (a positive number of seconds, 300 when absent or
  malformed, held to one day at most). A group that runs out of it names the stage it was in (repository copy, git
  snapshot, environment build, or the last phase mutmut announced: mutant generation,
  type-check filter, baseline stats, baseline test run, mutant runs) and the setting that
  extends it, in place of `exceeded 300s timeout`; a partial group's reason names them too.
- issue #1776, the accretion ratchet follows renames. Its numstat walk detects renames with
  `-M -l1000` pinned on the command line, so a rename credits only the lines it changed, and
  folds each historical path into its current one through the shared rename map, so a moved
  file keeps its history and its deletions. A moved file is no longer read as one large
  addition with no history before it, and a file that only grows stays flagged under its
  current name. When rename history cannot be read the walk reads renames as delete plus add
  and the scan reports `reliable: false`, reason `rename history unreadable`; a walk with
  rename detection that git cannot finish is read again without it, reason
  `rename detection unavailable: <the git failure>`. A rename whose old name is reused later
  splits that file's history at the move, so the reused name never keeps the moved lines. The rename map
  and churn's per-commit file lists pin the same `-l1000`, so `diff.renameLimit` in git config
  no longer changes which renames they see.
- issue #1779, the Step ladder's sentence for each Step is the first sentence of that Step's
  `decides` line in the maturity model, the words the Step table reads; the ladder's own table
  (`STEP_MEANING`) is removed. A Step without `decides` reads its name only. The ladder's In
  place line reads "Step 3 of 4, Unattended agent changes." then that sentence. Each gate band
  ends with the gates its Step carries from the Steps below ("plus 1 gate carried from Step 2,
  1 in place"), so the drawn gates plus the carried ones equal the top card's Step gate count.
- issue #1779, a ladder gate whose conditions are all met reads "not yet", not "in place",
  when a met hazard names it in `blocks`, as the level engine blocks it, so the ladder's
  in-place gates equal the top card's Holding count.
- The doc staleness scan reads the doc graph's working-notes set (issue #1780): the docs in
  doc_graph.working_notes_docs (unlinked release-note fragments, session logs) leave
  doc_staleness.docs, association.doc_count and the drift map, so the graph and the drift
  section count one doc set. A fragment tree's README and a linked fragment stay in both.
  stale_pct counts subject-mapped docs only, so no Step moves. The doc_graph and
  doc_staleness collectors move to revisions 3 and 4.
- issue #1781, the skill-script-tests check counts a test-named file outside a `tests`/`test`
  folder (`test_*.py`, `*_test.go`, `*.test.ts`, `*.bats` and the like) as a test only when it
  defines one (`def test`, `func Test`, an `it(`/`test(`/`describe(` block, `@test`);
  otherwise it is a script. The same rule decides which outside test files `tested_elsewhere`
  and the sibling-test probe can name, so a library module such as
  `lib/testing/test_focus.py` no longer credits a script from a docstring. `tested_elsewhere`
  lists test files named for the script or the skill first and records how many it cut
  (`tested_elsewhere_cut`). `skills_untested` can move: a skill whose only "test" was such a
  module now reads untested.
- issue #1782, a hot file that is itself a test gives no `test_focus` row and stays in the
  hotspot list, so the test-focus table no longer asks to measure coverage of a test file. Any
  code file under a `tests`/`test` folder is a test whatever its name, so test helpers there
  (and code in a package named `test`) lose their row too. A test-named file elsewhere counts
  as a test only when it defines one, the skill-script-tests rule from #1781, so a library
  module such as `lib/testing/test_focus.py` keeps its row. The same body check decides any
  other test-shaped name in a language it covers (`test_utils.ts`, `foo_spec.ts`, a test name
  under a `data/` package), so a helper keeps its row in every such language; a Go `*_test.go`
  file, a name with no body pattern (`FooTest.java`) and anything under `__tests__/` are tests
  by name. A test-named source module is never credited as its own test file: it reads
  `sibling_test_only` only when a real test covers it, else `unsupported`. The other rows keep
  the risk band their hotspot position gives. The mutation scope needs no test filter of its
  own, and the SKILL.md Step 2d `jq` drops its copy.
- issue #1783, the behaviour block no longer measures the tool's own outputs: every path with
  an `.assess` component is dropped from the commit file-sets before co-change pairs,
  `containment_by_dir` and the static-vs-history disagreement rows are built, in whole-repo
  and scoped runs. A repository that commits `.assess/` no longer reports `.assess/hotspots`
  as a `bleeding_module` or lists `.assess` in containment, so the attention list and the
  Top 3 can change. The bulk-commit cap (`MAX_COMMIT_FILES_FOR_COUPLING`) now counts only the
  remaining files, so a commit over the cap only because of its `.assess/` files has its code
  files paired. No condition reads these rows.
- issue #1790, a HAZARD line names where the hazard was found after its id:
  `HAZARD: agent-job-write-access.1 (found in <workflow> job <job> (write scopes: ...)). Fix: ...`,
  capped at two sources with a count of the rest. The CI hazards name their own files
  (`ci_hazards.skip_label_files`, `test_failure_files`, `unchecked_instruction_files`) and the
  instruction-rewrite hazard its workflow files. A hazard with no located source reads as before.
- issue #1793, the since section and the top card say how many earlier Top 3 actions are
  still marked open and how many of them this run no longer flags (the named condition reads
  met, or the named finding names paths and none of the action's files), in place of a bare
  "Closed since last run: 0". Credit stays with status done and its commit: nothing is marked
  done or credited automatically.
- issue #1834, the test gate settles more `make` and `just` steps that #1819 left not
  measured or unmet. A GitHub step's `working-directory:` (or `defaults.run.working-directory`)
  picks the one build file the step reads, when every step with that line agrees and the
  directory holds tracked files. For a GitHub step line known to start at the root (no
  `working-directory:` key or default, no earlier `cd` in its block), a root Makefile with an
  explicit recipe for every asked target that runs a test is preferred over a candidate that
  supplies the target only through a pattern rule (a Sphinx `docs/Makefile`). A recipe's committed shell script is followed, and `python <script>` /
  `node <script>` in a recipe reads not measured, never unmet. A missing script on a CI line
  reads `script_not_found` only when that script would run the test. `dune runtest`,
  `dune test` and `dune build @runtest` run tests. A Makefile with `.SECONDEXPANSION` or
  `.DEFAULT:` reads its unnamed prerequisites as not measured. Commands before a `cd` the
  reader cannot settle are followed.
- issue #1845, the advice for `skill-disclosure.1` asks for progressive disclosure, not only
  moving detail out. The next-step wording gives the full list: fix the rule each file breaks;
  for a body over the limit, make the file a router (the steps, decisions, triggers and
  refusals, and at each step the reference to read); move data, tables, examples and long
  detail into `references/` files linked straight from `SKILL.md`, one level deep, a long one
  with a contents list; then run the same tasks several times on the old and new versions, not
  once. The manifest fix, at most 300 characters, names the router, one level deep, the
  repeated runs and the 500-line and 5,000-token limits. The why says a split works best when
  `SKILL.md` becomes a short router. What the condition measures is unchanged.
- issue #1859, the hotspot page's `Has test file` row no longer credits a test-named
  source module as its own test. A library module such as `lib/testing/test_focus.py` that
  defines no test needs a real test to read yes, as in the test-focus table, so the two pages
  agree. A hot file that is itself a test (by the same `hot_file_is_test` check the focus
  table uses) still credits itself.
- issue #1870, the accretion ratchet follows copy-and-stub moves. A module copied to a new
  path while its old path is rewritten into a stub is a copy, not a rename, so `-M` read the
  new path as one large addition with no history. The accretion walk now reads with
  `-B -M -l1000`, and a moved module's new path starts from the history its old path held
  before the move, deletions included. Files moved this way can now be flagged on their
  full history, or cleared by deletions made before the move. Only the accretion walk
  follows copies: the shared rename map keeps renames, so churn, hotspots and the cross-run
  diff are unchanged.
- issue #1882, the mutmut 3 pass places a focus file outside any Python package (no
  `pyproject.toml`, `setup.cfg` or `setup.py` on its path or at the root) under the package
  whose test suite imports it. A root-level suite keeps the repository-root run. A sibling
  package's suite gets a group rooted at that package, not run, whose reason says the file
  lies outside it (mutmut mutates only files under the directory it runs from). With no
  importing suite, the root group is not run and its reason says so. Either way the reason
  is stated, in place of the raw import error the root run stored.
- issue #1894, `skill_disclosure` lists four more breaks: `name_format` and
  `description_person` (skills only), `windows_path` and `dated_instruction`. A file that
  breaks only these is now counted in `files_breaking` and named in the skill disclosure
  finding, with each rule in words. The `core.skill_disclosure` collector revision moves to 2.
- issue #1895, the deterministic report adds one line under the cross-practice findings: the
  pairs of opposite rules in instruction files that load together, each side as `path:line`,
  or how many rules were compared when none pair, and in both cases `/doc-contradictions` as
  the pass for rules that disagree in other words, rules with no code span and documents
  against the code. Informational: no condition, Step or grade reads it, so no level moves.

40 (5.0.0 release): 107 rule changes since 39.
- `agent_ops` finds committed agent workflows (issues #815 and #847). A GitHub Actions
  workflow counts when its `on` names `schedule` or an issue, pull request, review or
  discussion event and it runs an agent: an agent action, a headless agent CLI (`claude -p`,
  `codex exec`, `gemini -p`, `copilot -p`, `opencode run`) or a named model, in its own
  lines, a repo-local action or a local reusable workflow it calls. A GitHub Agentic
  Workflows source (`.github/workflows/*.md` with an `on:` in its frontmatter) counts by
  construction, and its `.lock.yml` is not counted again. A provider secret alone is not a
  sign. `routines_present` is now also true on a scheduled agent workflow.
- issue #819, an instruction-file sentence makes an `enforcement` claim on the word "CI"
  only beside a verb that says CI acts on the script ("CI runs", "CI fails if", "run in
  CI", "executed by CI", "gates CI"). A sentence that names CI as a topic ("CI failure
  triage with `scripts/pr-status.js`", "CI reproduction guidance") makes no claim, so a
  helper script no workflow calls no longer fails `instruction_claims`.
- issue #822, doc staleness: a nearest-ancestor base doc is measured against the code files
  directly in its own directory, not its whole subtree, so commits deep in a large tree no
  longer make a root doc stale. A rename after the doc's last change of a direct child the doc
  still names makes it stale; a deeper rename does not. A base doc with no code beside it
  leaves `measured_docs`. Below 20 measured docs `stale_pct` is null with
  `stale_pct_reason` `too_few_measured_docs`, so doc freshness reads not measured.
- When no import-graph builder covers a repository's dominant source language, structure reads
  not measured with `no_builder:<language>` (issue #825), naming a tool that would build the
  graph where one is known (`jdeps` for Java, Kotlin, Scala and Groovy). No other language's
  graph stands in: a Java repository's vendored JavaScript was measured as its structure and
  could meet layer-2-design conditions. A covered language whose builder found nothing still
  falls back to the largest other graph, and still reads `no_import_graph_<language>` with none.
  The dominant-language count now skips vendored and test trees (`third_party/`, `deps/`,
  `__tests__/`, `spec/` and similar) and test or minified file names for every language, and
  shell counts only when no other language has a file, so a Go module beside vendored C or a
  Python package beside many shell scripts keeps its own graph.
- the empty instruction set (issue #827): layer-0-instructions.2 reads not measured
  (no_instruction_claims) when instruction_claims.total is 0, and (no_loaded_instructions)
  when nested_instructions.budget.claude_code.files is empty, where it read met. Fewer
  conditions count on repositories whose instruction files make no checkable claim or
  load nothing for Claude Code at launch.
- declared opt-outs and hazards (issue #828): `.assess/agents-declined.json` (who, when, plugin
  version, reason, optional condition ids) sets the conditions it covers to `declined`; listing
  none, it covers every positive `agent_context` or `agent_runtime` condition, so the
  instructions gate cannot hold while it stands. Absence never declines anything, and a
  `.no-<tool>` marker never does. A hazard level may name `blocks = "<gate id>"`; a met hazard
  then holds that gate. The headline opens with a DECLINED badge (owner and reason) and one
  HAZARD line per hazard present, with its fix.
- CI hazards (issue #828): `lib/ci/ci_hazards.py` reads a pull request label that skips every
  check job (a job `if:` with `!contains(github.event.pull_request.labels.*.name, '<label>')`
  and no `||`, or a `needs:` on such a job) and Maven told to ignore test failures
  (`maven.test.failure.ignore` or `testFailureIgnore` true in a CI file, a Jenkinsfile,
  `.mvn/maven.config`, a reactor pom, or a file a CI step leads to through the shared CI-step
  follower). The agent-level decline marker now covers a listed condition id only when that
  condition is tagged `agent_context` or `agent_runtime`.
- issue #840, the doc graph and doc freshness read reStructuredText: `.rst` files, and `.txt`
  files under a Sphinx root that uses `.txt` sources. `:doc:`, `:ref:`, `.. include::` and
  `.. toctree::` entries are link edges, and a Sphinx root's index is an entry point. A page
  of Sphinx autodoc directives (`.. automodule::`, `autoclass`) is a generator stub and leaves
  the stale share, as a mkdocstrings page does. A Markdown-only repository reads as before.
- issue #841, the doc graph and doc freshness read AsciiDoc: `.adoc` and `.asciidoc` files.
  `xref:` and `<<page.adoc#,...>>` page references, `include::` and `link:` to a doc are
  link edges; inside an Antora component an `xref` is an Antora page ID resolved against the
  module's `pages/` directory. An Antora nav file and a root `README.adoc` are entry points.
  A `README.adoc` is a directory's base doc after `README.md` and `SKILL.md`, and
  `CONTRIBUTING.adoc` is boilerplate. A repository without AsciiDoc reads as before.
- MAJOR: other harnesses' settings and hook files (issue #846): `lib/agents/harness_settings.py`
  reads `.gemini/settings.json`, `.cursor/hooks.json`, `.github/hooks/*.json` and the auto-approve
  rules of `.vscode/settings.json` beside the Claude settings files, so `hooks_present` and
  `permissions_encoded` can read true where they read false before. A tracked `.disabled` hook
  file is a decline record (source `hooks_disabled`) when no live hook counts and
  `agent_work_present` is not false. `agent_harness`
  reports a VS Code auto-approve of every terminal command or every tool as a
  `broad_auto_approve` finding, the twin of `broad_allow`.
- a new counted condition, `skill-library.1` (issue #848, tag `agent_context`): a committed
  `SKILL.md` with clean frontmatter naming a `name` and a `description`, in a `skills/` folder
  at the root, in a harness folder (`.claude`, `.agents`, `.gemini`, `.codex`, `.github`,
  `.cursor`, `.opencode`) or in `plugins/<name>/`, one or two folders deep. Files under
  `node_modules`, vendored or fixture folders, files outside a known location, invalid
  frontmatter and symlinks that resolve outside the repository do not count. A symlink sharing
  one skill tree across harnesses, a `skills-lock.json` and a hashed marketplace manifest are
  recorded as evidence.
- the agent job scope (issue #849): each committed workflow job that runs an agent (the signs
  the agent workflow detector reads, through local actions and reusable workflows; a gh-aw
  source is one job) is read for its effective token scope, `read_only`, `write`, `undeclared`
  or `unread`. A job-level `permissions:` replaces the workflow's, so a job-level write
  override fails; `id-token: write` is not a repository write. Writes are split when gh-aw
  `safe-outputs:` is set or another job that can write (`write` or undeclared scope) `needs:`
  the agent job. A job calling a local reusable workflow takes the called agent jobs' scope,
  capped by its own. A `max-turns` or budget cap is
  recorded as evidence and never counted. Any trigger counts; a `workflow_call`-only workflow
  is read through its caller's job. A workflow on any trigger that calls an agent-named
  reusable workflow in another repository leaves the scope not measured.
- agent eval suites (issue #850): a folder named `evals`, `eval`, `evaluations`, `llm_evals`,
  `agent-evals` and the like, or a test tier `agent`, `agents` or `llm` under a test root, is
  a suite when a file in it names a model provider, client or harness, or it holds a
  recorded-response fixture; an `eval` folder holding an expression evaluator is set aside.
  CI runs it when a `run:` or `script:` command (read without quoted arguments, `echo` or
  comments) or a `working-directory:`, `with:` or `args:` value in a CI file or repo-local
  action names its path, its dotted module or its folder as a `pytest -m` marker, directly or
  through one root `Makefile`, `justfile` or `package.json` target. A job id, a step name, a
  `paths:` or `changes:` filter, a never-true `if:`, an `--ignore` or `-k` path, a lint, move or
  install command (`ruff check evals`, `rm -rf evals`) and an `actions/` utility's `with:`
  inputs are not runs.
  Its baseline is a committed snapshot, cached responses, tool-budget, baseline or golden file
  inside the folder.
- AI governance (issue #851): `lib/ai_governance.py` reads a pull request workflow that
  enforces AI disclosure (counted), an `AI_POLICY.md` or a disclosure checkbox (listed), and a
  Copilot instruction file that declines Copilot review for the whole repository. The opt-out
  is a decline record (source `copilot_opt_out`) in `owner_exclusions.declines`, shown as a
  DECLINED badge; it declines no condition (`level_tally.SOURCE_TAGS` gives the source no tag).
  An enforcing workflow needs the read, the AI marker and the act in one step.
- docs kept true by CI (issue #852): `lib.ci.docs_kept_true` reads the GitHub Actions
  workflows and `.gitlab-ci.yml`, following steps through the shared CI-step follower (a
  committed script, a make recipe), for a regenerate-then-diff step, a verify and update
  script pair, or doc examples run as tests (`--doctest-modules`, `--doctest-glob`,
  `python -m doctest`, a Sphinx doctest builder, `cargo test --doc`, `--markdown-docs`,
  mdtest; or `pytest` with a doctest flag in the root pytest configuration). Masked lines
  (#775) never count.
- doc staleness: a doc in a subtree such a check names (the diff's or the doctest run's
  literal path arguments) carries `kept_true_by` and reads fresh, so `summary.stale_docs`
  and `stale_pct` can fall for repositories whose CI regenerates their docs.
- API compatibility checks CI runs (issue #853): `lib/ci/api_compat.py` reads the CI files
  through the shared CI-step follower and the #775 masking, GitLab idle and hidden jobs
  included, for a compatibility tool, and parses Python tests with `ast` for an `__all__` pin.
  The collector reads `ci_checks` for whether CI runs tests. The scorer's layer 4 section
  cites the block as architecture evidence.
- ratchets and repo-owned guards (issue #854): `lib.ci.repo_guards` reads the GitHub Actions
  workflows and `.gitlab-ci.yml` job by job through their unmasked lines (#775) and follows
  each step through the shared CI-step follower (#845) for lint baselines with an update
  command, boundary checkers and file-size caps, then joins each guard script to its own test
  files by name. Workflows only on `workflow_dispatch` or `schedule` are not read for guards.
- the shell-line helpers of `lib.ci.docs_kept_true` move to `lib.ci.ci_job_commands`, shared
  by both readers; docs-kept-true readings do not change.
- tests that pin behaviour beyond coverage (issue #855): `lib.testing.behaviour_pins` reads
  scheduled fuzz workflows (a workflow on `schedule` whose name, `uses:` action or followed
  command is a fuzz run) and dependency declarations parsed from `pyproject.toml`,
  `setup.cfg`, `requirements*.txt`, `Cargo.toml`, `package.json`, `pom.xml` and Gradle
  files, plus Go `func FuzzXxx(f *testing.F)` tests. Evidence only: it is attached to the
  tests-run-in-CI condition while that condition is met and moves no tally, Step or coverage
  gate. The scorer cites it under Layer 5.
- merge and review rules kept as code (issue #856): `lib.ci.review_rules` reads a merge queue
  (a `merge_group` workflow trigger or a Mergify `queue_rules`), a policy-bot `.policy.yml`
  that requires an approval, Prow `OWNERS` files with approvers, a committed ruleset or
  protection export that is active and requires review or a merge queue, and a review
  guide directory a pull request workflow names. Each file is parsed (JSON, or YAML through the new
  strict `lib.ci.yaml_tree` reader); anything unsettled reads not measured. OWNERS files that
  name one owner for everything are a catch-all and do not count, mirroring #785. Evidence
  only: the arms attach to the review condition while it is met and move no tally or Step.
  `review_reality.merge_queue` reads the rules' `merge_queue` rule, and a committed merge
  queue where the rules or the protection could not be read.
- instruction files skipped by pull request checks (issue #857): `lib/ci/ci_path_filters.py`
  reads the `paths` and `paths-ignore` filters of each pull request event of every GitHub
  Actions workflow that runs a check on pull requests, as GitHub matches them (`*` within a
  segment, `**` across, `!` re-includes, last match wins). An instruction file every such
  workflow filters out raises the `ci-instructions-unchecked` hazard, which holds the
  `instructions` gate. A filter it cannot read lets every file through.
- the agent instruction-rewrite reading (issue #858): an agent job can write files when its
  effective scope names `contents` or `write-all`, or a gh-aw source's `safe-outputs:` holds
  `create-pull-request` or `push-to-pull-request-branch`. Its paths at risk are the root
  `AGENTS.md` and `CLAUDE.md`, every committed instruction file at the known locations and the
  job's own workflow file (with a gh-aw source's committed `.lock.yml`), every local reusable
  workflow and local action that workflow runs, and the CODEOWNERS file in effect. It is guarded when that CODEOWNERS (`.github/`, then the root, then `docs/`)
  names an owner on the last line matching each path. That guard matches globs as GitHub
  does: a single `*` stays within one folder, so `/.github/*` does not own a workflow. An undeclared scope
  is not counted.
- CODEOWNERS globs (issue #858): a pattern that opens with `**/` also matches at the root, as
  GitHub reads it, so `**/AGENTS.md` owns the root `AGENTS.md`. This applies to the ownership
  map the structure-drift signals read as well.
- three hollow cases now read unmet or unknown (issue #922):
  - Layer 0 level 1: an instruction file holding nothing beyond headings and blank lines
    is a stub and does not count; `layer_grades.instruction_presence` reads `stub` and
    `instruction_file_present` false. An alias inherits its target's stub flag, and a
    stub root file with a nested file beside it reads by the nested file.
  - Layer 1 rung 1: a telemetry dependency in a manifest alone is declared, not counted.
    Rung 1 needs a logger or telemetry library import in production source, a launch
    line (`opentelemetry-instrument`, `ddtrace-run`, `newrelic-admin run-program`, a
    `node --require` auto-instrumentation entry point, a telemetry `-javaagent:` jar) or a
    committed collector config. Telemetry library imports are read for Python,
    JavaScript and TypeScript, Go, the JVM, C#, Rust, PHP, Ruby, Swift and Dart.
  - Layer 7 level 1: a review app's config file with no CI review step reads not measured
    while `review_reality` is unread, with `review_reality`'s reason (the `fleet
    --platform` hint), since the app may not be installed.
- issue #1179, the toolkit's GitLab gate is recognised by a known source only. A `component:`
  named `ai-native-toolkit/assess-gate` on any host or group no longer reads as the gate by its
  name, which let a lookalike that runs tests read `test_or_lint_configured` (`ci_runs_tests`)
  as a false 0. The exact `remote:` URL the template documents still settles. A component
  settles only when the file read from its reposync clone runs what `templates/assess-gate.yml`
  runs; without a clone, or at a pin the clone lacks, it is unread and the signal reads null,
  and a file that differs is read like any template. `ci_checks` revision 8, `secrets_guard`
  revision 4, `review_automation` revision 3, `ci_model_jobs` revision 2.
- issue #1180, three GitLab and Python lint readings. A lone `- mypy` (any lone linter) under a
  GitLab `script:` key now counts in `test_or_lint_configured` and `enforced_check_runs` as it
  already did in `lint_runs`. `tox -e <env>` and `nox -s <session>` read through to the commands
  the root `tox.ini`, `tox.toml` or `noxfile.py` gives that environment, so one that runs a
  linter reads `lint_runs` true; one not read whole stays null (`check_target`). GitLab jobs
  are read as GitLab merges them: a job defined in the root file and an include, a job using
  `extends:`, and a `before_script:` taken from `default:` are read once with their effective
  keys, so a root `when: manual`, `allow_failure: true` or replacement `script:` over an
  included lint job, or a template's `allow_failure: true`, no longer reads as an enforced
  check. A merge that cannot be settled (an include under `rules:`, an anchor merge, an
  `extends:` parent not read) reads not measured (`unknown_trigger`). `ci_checks` revision 7.
- issue #1194, a known lint action inside a local composite action. A step of a local
  composite that uses a known lint action (`astral-sh/ruff-action`, golangci-lint-action,
  reviewdog, super-linter, `pre-commit/action` and the rest `lint_runs` reads at the top
  level) is copied into the calling job with its `with:` block, its `${{ inputs.<name> }}`
  values taken from the caller's literal inputs or the action's defaults, so it reads exactly
  as the same step written in the workflow: credited by default, install only with
  `args: --version`, null with an unsettled input. A nested local composite
  (`uses: ./...` inside the action) is now followed, up to eight levels below the action
  the workflow calls and 64 nested reads per calling step, with the nested
  step's own `if:` and `continue-on-error` applied to its copies; one that cannot be read
  (missing, not a composite, a cycle back to an action on the path, or past the depth or
  read limit)
  stays null (`check_target`), never credited. A remote action inside a composite is still
  not read and never credited. Top-level readings are unchanged.
- issue #1196, credential in skill text is a finding. The skill-personal-data condition now
  counts `credential` as a kind that makes it unmet, read with a tighter rule for skill text: a
  known provider key at the provider's length anywhere in the text (GitHub, Anthropic, OpenAI,
  Slack, Stripe live, Google, GitLab, npm, Hugging Face, SendGrid, PyPI), or a credential
  assignment, its name prefixed, quoted or neither (`DB_PASSWORD=`, `"API_KEY":`), whose value
  is at least 20 characters with a letter, a digit or both cases, and 3.5 bits of entropy per
  character (2.8 for an all-hex value). Over 2,000 seeded random bodies per shape, recall is at
  least 0.97 for 20- to 40-character hex, alphanumeric and base64 values. Placeholders (`sk-...`, `<API_KEY>`, `YOUR_TOKEN`, runs of one
  character, ascending runs, placeholder words, URLs and paths, the jwt.io sample, and GitHub's,
  Slack's and Stripe's published example tokens on an exact match) are not findings. On the
  labelled fixture set in `tests/test_skill_credentials.py` precision is 1.0 and recall 1.0
  (gate: 0.95 and 0.8). The set is in-sample: the rule was tuned against it, so it bounds the
  known cases only; an out-of-sample false-positive count needs a fleet run over public skill
  repositories, not yet made. A low-entropy example such as `password: hunter2` stays information
  only, in `credential_candidates`.
- issue #1204, the secrets guard reads GitLab CI as GitLab merges it, through
  `lib.ci.ci_includes.merged_config`. A root `when: never`, `when: manual`, `script:` or
  `allow_failure: true` over an included scan job removes the scan; a visible job that runs a
  hidden template's scan through `extends:` counts; a merged job the resolver does not settle, or
  a job from an include under `rules:`, any job while an include that could override it is unread,
  and the template under an include with `rules:` (another include under `rules:`, such as
  SAST, leaves it as it is), read not measured (`gitlab_rules_unevaluated`). GitLab
  `rules:` are still not evaluated. `SECRET_DETECTION_DISABLED` is read only in the pipeline's
  `variables:` and the `secret_detection` job's own (which win); one under `workflow:` reads not
  measured. A pre-commit hook that runs only by hand (`stages: [manual]`) no longer meets level
  1, and CI running `pre-commit run --hook-stage manual` runs it. A GitLab scan held as
  unevaluated meets level 1. Shell quoting is read: a YAML-quoted command, a pipe or `||` inside
  quotes, and a scan last in a pipe now count, and a tool name inside a quoted argument does not.
  A scan sent to the background (`gitleaks detect &`, `pre-commit run --all-files &`) no longer
  counts. GitLab's template is read only from a `template:` or `component:` include item, so a
  `local:` file named `Secret-Detection.gitlab-ci.yml`, or the name in a script, no longer counts.
  `git secrets --scan`, GitGuardian's `ggshield/actions/secret` action, a quoted hook id, a step
  that opens with `env:`, local composite actions and `$NAME` commands set by a literal `env:`
  are read. Only git-tracked files are read, from the work tree as `ci_checks` reads them. `secrets_guard` revision 5.
- issues #1227, #1228 and #1229, three doc-graph reader false positives. A release-note
  fragment directory (towncrier-style `<issue>.<kind>.md` files beside a `README.md`) is a
  working-notes tree once it holds two or more fragments nothing links to, a `.base` hub
  included. The issue number has no leading zero, so `01.intro.md` chapter pages stay
  orphans. Those fragments leave the headline orphan rate and
  reachability and are reported under `excluded_working_notes_trees`; the README stays
  counted. An unresolved `[[key]]` whose line names a `.toml` file is a TOML
  array-of-tables header, not a broken wikilink. A filename several docs share (`SKILL.md`,
  `spec.md`) is a missing cross-reference only to the doc of that name in the naming doc's
  own directory, no longer to whichever of them the name index kept last. On this
  repository the snapshot moves from 2 broken links and 60 missing_xrefs to 0 and 0.
- issues #1230 and #1233. The deterministic report is titled with the repository's name from
  its `origin` remote, the name only, and falls back to the checkout directory's name when
  there is no remote, so a `<repo>-main` or worktree checkout no longer titles the report after
  the directory. A skill's script that a test outside the skill folder names, by the
  skill-script-tests check's `tested_elsewhere` matcher, now has a test file in the sibling-test
  probe, so `test_focus` reads it as `sibling_test_only` (test file present, coverage
  unmeasured) instead of `unsupported`, and the hotspot page's "Has test file" row agrees. On
  this repository `skills/reposync/scripts/reposync.sh` and `skills/repostate/scripts/repostate.sh`
  move from `unsupported` to `sibling_test_only`.
- issue #1231, structure drift resolves an architecture-doc `./` or `../` link from the doc
  that holds it, and a plain path falls back to the doc's directory when it names nothing
  from the repo root. A token opening with `-` (an option such as `--path-separator /`) is no
  longer read as a path. `empty_ownership_patterns` drops these false entries, and
  `matched_patterns`, `boundary_patterns`, `coverage_ratio` and `architecture_modules[].files`
  rise where a repo's docs use relative links. On this repository the Tier 0 list falls from
  730 to 549 entries.
- issue #1231, the two-distinct rule for architecture-doc boundaries (#922) compares a `./` or
  `../` link by the repo-relative path it names, so one module linked both ways counts once.
- Side effects of adding scc to the treemap (issues #1232, #1234, #1235). `*.svg` is a
  default treemap exclude, as scc scores a committed SVG as XML and a large diagram took the
  biggest blocks; `--include-artifacts` keeps it, so hotspot rows and findings move on a
  repository that commits SVGs. `self_referential_tests` reads the new `code_band` (the three
  top lists ranked over the files a per-function backend scored) instead of the lists over
  every scored file, so a run with scc lists the same paths as a lizard-only run of the
  same commit.
- issue #1249, model-ci-gated readings (`ci_model_jobs` revision 2). False credit: a job
  `if:` that negates an event test (`(github.event_name == 'push') == false`) no longer narrows
  the route to gated; a called workflow's job conditions apply to each caller route before the
  worst is taken; a `workflow_call` no local job calls reads unknown (`called_workflow`) even
  beside a `workflow_dispatch`; GitLab jobs read as GitLab merges them, so a root
  `- when: always` over an included schedule-only model job reads ungated, and a merge that is
  not settled reads unknown (`merge_unread`). False unmet: `paths: ['*']` and a `paths:` list
  ending in a `!` exclusion (`['**', '!docs/**']`) gate; sign steps under different recognised
  gates combine them; a caller job whose `if:` is never true registers no route. Recall: an
  install or add word counts only as a package manager's subcommand, so `claude -p 'add tests'` is an
  `agent_cli` sign; a GitLab job whose model `script:` comes from an `extends:` template is
  found; nested local reusable-workflow calls carry the outer route; a local reusable-workflow
  caller job is never a model job itself; `draft == false` beside a label test keeps the
  `label` gate; a step `name:` naming a provider key is not a sign; a quoted `"on":` reads its
  filters; a remote reusable workflow under a gated caller no longer counts in `unread`.
- issue #1249, model-ci-gated readings (`ci_model_jobs` revision 3). Recall: `claude plugin eval`
  is an `agent_cli` sign, with options before or after `plugin` and `eval`, as a quoted command and
  across the lines of a block `run:` or `script:`, and inside a `$(...)` or backtick span in
  double quotes (`OUT="$(claude plugin eval .)"`); an `echo`, a `#` comment or a quoted argument
  naming it is not. False unmet: an install line of a versioned pip (`pip3.11 install`), `pipenv`,
  `rye`, `pixi` or `hatch` is not a sign.
- issue #1249, model-ci-gated readings (`ci_model_jobs` revision 4). Recall: an apostrophe outside
  quotes (`don't` in a heredoc body) no longer opens a single-quoted span to the end of the text;
  an unclosed `'` ends at the end of its line, so a later `claude plugin eval` is an `agent_cli`
  sign. A closed single-quoted mention, on one line or over several, is still not read.
- issue #1252, the report's top card. Both report paths open with one card before any
  section heading: the Step, the gates held, the gate that blocks the next Step (with a
  monorepo unit that already holds it), what moved since the last run, and one Start here
  and one Done when. It replaces the executive summary, the Since Last Run section, the
  headline's Step and Next lines, the model-written summary paragraph and the "Agents start
  here" preamble, so a committed report changes in one diff on its first run after the
  upgrade. A run with no committed baseline reads "This run is your baseline; the next run
  reports what moved." once. The since line shows only what is non-zero, changed or unknown.
  The model-written report pastes the card as its only block above the fold; the catalogue
  coverage lines, the unit roll-up, the keyhole summary and the five later diagrams move into
  folds, and the actions.json pointer moves into the machine-readable fold. Finalize
  rewrites the card's Start here and Done when from the first open action of the Top 3 it
  has just written, in run-context.json and assess-report.md, so the card names this run's
  rank 1 rather than the previous run's; a scoped run reads only its own
  `.assess/<slug>/actions.json`. A `--levels` Step name that opens with an acronym keeps it
  ("CI-gated merges"). The headline's coverage line keeps the not-measured count and the
  model version; the met, measured and verified counts move to the card. The headline block
  keeps its keys; `summary_lines`, `call_to_action` and `summary_markdown` now hold the card.
  The log.md since-last-run bullets drop their Next blocker line, which the readiness line
  states. The badge message, the log.md readiness line and every measured value are
  unchanged.
- issue #1253, construction tests for the top card. Every first-screen line now carries a
  number, a link or a command: the first-run line reads "This run is your baseline; the next
  `/assess` run reports what moved.", the top-Step fallback reads "Done when: the next
  `/assess` run still holds every gate.", "not known" on the since line links to the
  glossary's Not measured entry, the no-Steps lead links "Steps", and a profile run's model
  lines link the profile file (a custom model's file name is in backticks). On a narrowed
  `--profile` run the "Cross-Practice Findings" and "Structure Drift" headings stay above
  their not-run line, and the findings section keeps its heading when it has no findings.
- issue #1254, the shared report vocabulary. The keyhole summary reads "N structural notes"
  where it read "N structural concerns". The deterministic report renders the generated-files
  disclosure after the cross-practice findings, so its fold never sits above a lying_map
  finding. The fleet pages name a maturity-model entry as a practice, not a row. The
  model-written template moves its "Says one thing, does another" section, which was the
  Lying Signals table, above the first fold.
- issue #1286, doc-graph reference edges resolve on Windows: a backticked repo-root path
  to a nested doc (`docs/sub/README.md`) is keyed as POSIX before the lookup, so
  `doc-graph-svg.py` and the doc-graph block no longer raise `KeyError` on a backslash
  path there. Linux and macOS readings are unchanged.
- issue #1300, the findings template asks for each Top 3 `done_when` in the top card's line
  form: a backticked command or path, a number or a Markdown link. `assess_finalize.py` warns,
  naming the action, for a `done_when` that holds none (`lib/card_lint.py`, the rule the card's
  construction test applies). No finding, signal or Step moves.
- the "How this was measured" section states a truncated issue-tracker read (issue #1324, #1323
  criterion 5): the `backlog_ready` line adds "the issue tracker read stopped at its page cap in
  k of n" where `outcomes.truncated` is true or a metric reads `window_truncated` or
  `open_truncated`, naming those codes. `scripts/calibration_corpus.py` gains `--platform`
  (reads `backlog_ready` through the fleet platform pass) and `report --row`.
- issue #1333, the Step one change away. When one unmet gate blocks the next Step and the
  Steps above it already hold their other gates (the level result's `ceiling_step`), the
  badge message and the log.md readiness line read "Step 1 · one change from Step 3:
  instruction file" instead of "Step 1 · next: instruction file", and the top card's Blocks
  line adds "; that one change reaches Step 3.". The Step ladder marks the Step that change
  reaches "One change away" (`data-one-change`), and each gate the level result lists in
  `held_above` reads "already in place" rather than "in place". A gate not measured or
  excluded by the owner never reads as one change. Every measured value is unchanged.
- issue #1334, strengths first. The badge message and the log.md readiness line lead with the
  practices fully in place: "Step 1 · 2 practices fully in place · next: instruction file"
  (left out at 0). The top card opens, after the Step, with an In place line naming the first
  three practices at their top level and counting the rest, before the Holding and Blocks lines,
  and deterministic-report.md gains an "In place" section ahead of Catalogue Coverage that gives
  every one its level and why. Each fleet team page opens with the practices at the top level
  in every repository of its group and those where it holds the highest level any group holds,
  in place of the counts line, and the fleet report.md gains a "What's working across the fleet"
  section ahead of the opportunities, whose In place line now points at it. Every measured value
  is unchanged.
- issue #1339: a GitLab include pinned by input (`@$[[ inputs.version ]]`, `ref: $[[ inputs.ref ]]`)
  is read at the value the including item passes in `inputs:`, else at the file's
  `spec: inputs: <name>: default:`, values travelling down a nested chain. Its jobs now count
  in `ci_checks` where it read `ref_missing` and not measured (`included_jobs`) before. With no
  value known it reads `input_ref` and stays not measured.
- CI content behind an unread GitLab include reads not measured, never 0 (issue #1350): the
  secrets guard's level 1 (reversing #1173) and the coverage gate with no gate in the checkout
  read `ci_includes_unresolved`, and the not-measured CI and coverage gate conditions carry their
  `enforced_basis` as the reason.
- issue #1357: under `--platform` (and in a full `/assess` run) a GitLab `project:` or
  `component:` include whose project was renamed reads from the clone at its new path, found
  through GitLab's API, so its CI jobs count in `ci_checks` instead of reading not measured
  (`included_jobs`). Offline readings are unchanged.
- issue #1405, dead_code candidate paths are repo-relative POSIX on every platform: a
  tool's backslashes and leading `./` are normalised before the exclude and scope
  filters, so vulture on Windows reports `pkg/mod.py` where it reported `pkg\mod.py`.
  Linux and macOS readings are unchanged.
- not applicable, apart from not measured (issue #1407): `agent-consistency.1` and `.2` read
  not applicable (`fewer_than_two_systems`) with fewer than two agent systems, and
  `guardrails-stated.1` and `.2` (`no_configured_gates`) with no configured gate, where both
  read not measured (`no_value`). Neither counts toward N, and neither holds a gate. The
  headline's catalogue coverage line counts them apart ("N not applicable here").
- issue #1419, stats_summary.loc_by_class (the layer-4-architecture.2 file-size percentile)
  reads each scored file: a file whose header marks it generated (Pigeon, a JNI generator) is
  classed generated whatever its name, which matters under `--include-artifacts`, and an Elixir
  file (`.ex`, `.exs`) loses the non-blank lines of its `@moduledoc`, `@doc`, `@typedoc` and `@shortdoc`
  heredocs. Hand-written code still counts, and the `loc` block and treemap sizes are unchanged.
- issue #1493, the ownership block (`codeowners_globs[].matched_files`, `architecture_modules[].files`)
  records forward-slash paths on Windows, as on Linux and macOS. It held backslash paths there,
  so one repository read differently by platform. Output on Linux and macOS is unchanged.
- issue #1505, a bare pointer file is delegation. A root instruction file is a bare pointer
  when, after an optional H1 and blank lines, its one line fully matches one of a fixed set of
  forms (`See X.`, `Read X.`, `Follow X.`, `The instructions for this repository live in X.`,
  `Instructions live in X.`, `Follow the project instructions in X.`), where X is the sibling
  file's name or `[name](name)`, optionally backticked, case-insensitive. A root `AGENTS.md`
  that is a bare pointer makes the file it names canonical in `agent_consistency` and links
  as `pointer`, and a third tool's symlink, import or pointer to that `AGENTS.md` still links
  (`GEMINI.md` = `@AGENTS.md` reads `import`); a bare-pointer `CLAUDE.md` naming `AGENTS.md` links as `pointer` for Claude
  Code too. `claude_shadows_agents` is not raised for the pointer file itself; any other
  `CLAUDE.md` in the directory (`.claude/CLAUDE.md`) is still compared. Two files that point
  at each other, or a pointer whose target imports it back, are no delegation. Any other
  wording, a second line, an HTML comment, a negation or a path such as `docs/CLAUDE.md` stays
  a separate file, as before. On a repository with that layout, `conflicts` and `unlinked`
  can fall and the `agent-consistency` row can rise.
- issue #1507, pointer chains and the `./` sibling link. A bare-pointer root `AGENTS.md` is
  followed through further bare pointers to the file with content: with `AGENTS.md` = `See
  CLAUDE.md.` and `CLAUDE.md` = `See GEMINI.md.`, `GEMINI.md` is canonical in
  `agent_consistency` and both pointers link as `pointer`, where before `CLAUDE.md` was
  canonical holding only a pointer and `GEMINI.md` read `independent`. A chain that reaches
  one of its files again, imports one back or is a symlink back is no delegation, and
  `AGENTS.md` stays canonical, as does a file that points at itself, and a last file that holds
  text beside an import back into the chain (as #1505 rules for the direct case). Aider counts as
  `config_read` when `.aider.conf.yml` reads any file of the chain. A pointer may also link the sibling as `[CLAUDE.md](./CLAUDE.md)`;
  every other form stays as #1505 fixed it. On a repository with that layout, `unlinked` can fall
  and the `agent-consistency` row can rise.
- skill_personal_data (#1522): a hand-typed value in a credential assignment (an ascending run in
  every other character, such as `1a2b3c...`, or one block repeated) and a dotted attribute path in
  code (`this.configService.anthropicKey`, `settings.openaiApiKey2`) are no longer credential
  findings, so a skill that only shows an example no longer reads unmet.
- skill-library edge cases (issue #1544): the frontmatter parser reads a key's whole scalar
  (`FmEntry.text`), so a `SKILL.md` whose `description` sits on the indented lines below the
  key now counts, and one with an empty `>` / `|` block is invalid. A symlinked `SKILL.md`
  takes its target's location and is listed in `shared_by_symlink`. Under `--scope`,
  `lock_files` and `hashed_manifests` list only files under the scope (manifests at each scope
  folder). `skill_disclosure.description_chars` no longer drops the first character of a
  description written below an empty `description:`. Other parser callers
  (`claude_config`, `agent_harness`, `instruction_placement`) read the same as before.
- the agent job scope inside local reusable workflows (issue #1562): a model named only in a
  called workflow's workflow-level `env:` reads the worst of the called jobs' scopes, each
  capped by the caller's, instead of `unread`, so a `read-all` caller now meets the
  least-privilege condition. A called workflow that also has its own trigger is counted once:
  each of its jobs appears under its own path at the worst of its own-trigger and caller-capped
  readings, and the caller's job is no longer a second entry. A caller whose called agent jobs
  have no write scope is no longer recorded `split: true`.
- Layer 7 level 1 (`review_evidence`, issue #1568): where a platform read leaves
  `review_reality.reviewed_share` null, a measured `bot_review_share` above 0 counts as a
  reviewed merged change, as `approved_share` above 0 already did. A review app's config
  file then reads met instead of unknown.
- agent eval suites read GitLab includes as GitLab merges them (issue #1573): a suite run only
  from a file the root `.gitlab-ci.yml` includes now reads as run by CI, where it read unmet
  before. A root `script:` that replaces the included one is not a run. A job the merge does
  not settle (a missing `extends:` parent, an include under `rules:`) is not a run and leaves a
  baselined suite not measured (`eval_ci_unread`), as an include that cannot be read does. A
  hidden job (`.evals:`) runs only as far as a job takes it: by an anchor, at any depth, that an alias in the same
  file uses, or by the key a `!reference` names. A job whose own `when:` is `never` or
  `manual` is not a run.
- agent eval suites read GitLab hidden templates only as far as a running job takes them
  (issue #1576). An anchor alias or a `!reference` counts only in a visible job that runs: one
  in a comment, a `when: manual` job or another hidden job no longer makes the template a run,
  and a job merging a template (`<<: *evals`) that sets its own `script:` runs its own. A job
  whose every `rules:` entry is `when: never` or `when: manual` is not a run. A template a
  merged job extends stays readable for another job that takes it by alias or `!reference`,
  which read unmet after #1573.
- a chain of anchored templates (`.mid: &mid {<<: *evals}` under `evals: {<<: *mid}`) is
  followed to the job that runs it.
- a `!reference` counts inside a template a running job takes, by anchor alias or by another
  `!reference`.
- issue #1580, `doc_graph.missing_xrefs` no longer reads AsciiDoc listing, literal,
  passthrough and comment blocks or `//` comment lines: a doc name there is a sample, not a
  missing cross-reference. A repository without AsciiDoc reads as before.
- `backlog_ready` reads four false unmets left by #1406 and #1323 (issue #1587). Level 1: a
  form-encoded `body=/label ~name` in a curl notes call adds the label; an unquoted label ends at
  the `]` of a flow list (`script: [glab issue update 1 -l needs-triage]`); a quoted one-word
  GitLab reference (`~"ready"`) names a ready label in documentation. Level 2: on GitLab, a close
  after the last note of a full notes page is no longer taken as the first response (an unread
  note on page 2 may come first), so the response reads unread; an unanswered issue closed by its
  own author is owed no response and no longer counts as overdue in `first_response_met`.
- docs kept true by CI (issue #1589): a wrapper's own options are skipped before the
  program it runs is read (`uv run --locked pytest`, `poetry -C . run pytest`,
  `npx --yes mdtest`), so a pytest step behind them with a doctest flag in the root pytest
  configuration now meets the condition, and an install behind them
  (`uv run --locked python -m pip install`, `uv --directory . sync`) is no longer read as a
  regeneration before a `git diff --exit-code`.
- check commands (issue #1589): the wrapper valued options are one set,
  `lib.ci.check_command.WRAPPER_FLAGS`, shared with docs kept true. It gains
  `--with-editable`, `--with-requirements`, `-P`, `--env-file`, `--index` and `--env`, so
  `uv run --env-file ci.env mypy` reads as a lint run and no test check, where it read as an
  unknown check before.
- CI hazards (issue #1590): the Jenkins `junit` step is read in a Jenkinsfile only, so a GitHub
  step named "Upload junit (XML) reports" no longer clears `test_failures_ignored`. A Maven
  command inside a followed script, make recipe, local action or called reusable workflow now
  adds the poms it reads; every CI step that runs the same file adds its commands, not only the
  first; and a setting inside a local composite action counts once, as the action, not also as
  the workflow that calls it. The action is read whole, so a setting in its `env:` or an input
  default still counts.
- issue #1599, AI-policy enforcement (`ai_governance` revision 2). The reader relates the read,
  the marker test and the act by structure instead of by line: shell through `shlex` with its
  `if`/`||`/`&&` structure, Python through `ast`, JavaScript through a small statement reader
  (`lib/ci/disclosure_reader.py`). Code it cannot settle (a `case`, a function definition, an
  unclosed quote, a Ruby script) reads as no check. False unmet: a raw or byte string pattern
  (`re.search(r"AI-assisted", body)`), a body passed through a second variable
  (`body = os.environ["BODY"]`, `B="$BODY"`), bash `[[ "$BODY" == *"Assisted-by"* ]]` and its
  `!=` form, a guard clause (`then exit 0; fi` then `exit 1`), `&& echo ok || { ...; exit 1; }`
  and a `python3 - <<'PY'` heredoc body now read met. False met: an
  act belonging to a command nested in the marker's branch (`then npm test || exit 1; fi`) no
  longer counts. Copilot opt-out: a `;` no longer ends a sentence, so "Do not comment on code;
  focus only on security issues." is not a whole refusal, and `Don’t` with a typographic
  apostrophe is read.
- the agent instruction-rewrite reading (issue #1600): its paths at risk also hold every
  committed file a gh-aw source's frontmatter `imports:` names (usually
  `.github/workflows/shared/*.md`, resolved from the importing file's folder), followed to any
  depth through each imported file's own `imports:`. A list item may be a bare path or a
  mapping that names it under `path:` or `uses:`. A `#Section` suffix is dropped and a
  remote `owner/repo/path@ref` import is not read. An unowned imported file now raises the
  `agent-rewrites-instructions` hazard.
- the agent instruction-rewrite reading (issue #1602): a gh-aw frontmatter's `imports:` is
  read as YAML structure instead of by line matching. A mapping item whose `path:` is not its
  first key, a flow list that opens on the line after `imports:` and a quoted path holding a
  comma now read as imports. A remote import is `owner/repo/path@ref` with three or more path
  parts, so a local file name holding `@` stays local. A frontmatter on the way that does not
  parse, or opens with `---` and never closes, raises the `agent-rewrites-instructions` hazard
  for that job instead of reading as clear.
- the gh-aw `imports:` reader (issue #1608) accepts four forms GitHub accepts: `imports: null`
  (or `~`) as no imports, a `...` document-end line closing the frontmatter (any text after it
  still fails closed), a tab after a key's colon, and an imported shared `.md` that opens with
  a `---` rule and never closes it, read as one with no frontmatter when no line could declare
  `imports:` (otherwise the rest of the file is read as its frontmatter). The job's own gh-aw
  source with an unclosed `---` still fails closed. A tab-separated pair inside a flow list
  (`[a:<tab>b.md]`) now fails closed instead of reading as a path. Each file whose frontmatter
  does not parse is named in `agent_instruction_rewrite_unread_files`, and the reach is still
  followed past it; the hazard stays raised while any is named.
- issue #1609, AI-policy enforcement. Three false unmets in the structural reader from #1599 now
  read as they should: a `shell:` given as a path (`shell: /bin/bash -e {0}`, or
  `/usr/bin/env bash {0}`) is matched to its program by basename, so the step is read as bash
  or Python; a Python label command written as an f-string
  (`os.system(f"gh pr edit {pr} --add-label x")`) is read by its literal parts, with each value
  standing for one word and never for the program or the flag, and a command string's
  `--add-label=x` counts as the list form's does; and a step that runs Ruby (a `ruby` script a
  `run:` line names, or `shell: ruby`) whose code names an AI marker, in a repository where no
  step enforces, reads not measured (`ruby_unread`) rather than unmet, as no reader reads Ruby.
  Ruby that names no marker changes nothing.
- API compatibility gaps (issue #1612): a step that `uses: joelanford/go-apidiff` counts as an
  apidiff run; an inline `[ -n "$(apidiff a b)" ]` test that decides a re-raise, and a re-raise
  on apidiff's own line that reads its output, count; an output file another command on that line
  writes no longer counts as apidiff's, and a re-raise counts only when the command that reads
  apidiff's output decides it, with the right polarity (`cat out.txt; go build || exit 1` and
  `test -s out.txt || exit 1` no longer count). `npm test` / `t` / `tst` follow the `test` script, and
  `bun test` no longer does. griffe is declared only for `griffe check` or a `[tool.griffe]`
  table, and a shell glob no longer reads as a GitLab YAML alias.
- API compatibility, apidiff checks written in a workflow step (issue #1617): a step's own `run:`
  that pipes apidiff into a check (`apidiff a b | grep -q . && exit 1`) counts with pipefail off,
  as it does in a followed script. An inline `$(apidiff a b)` test whose `&&` chain or `||`
  fallback holds the re-raise (`[ -z "$(apidiff a b)" ] || { echo broke; exit 1; }`,
  `test -n "$(apidiff a b)" && echo broke && exit 1`) counts, and an `if` test of apidiff's
  output with `then` on the next line counts, in a script and in a CI step. A brace group
  rescued by a passing `||` (`{ echo broke; false; } || true`) and an `if` block closed by
  `fi || true` on a later line no longer count when the re-raise is `false`; an `exit N` still
  counts, since it ends the shell before the `|| true` runs.
- `layer-8-agent-ops.1` (permissions encoded) needs a scoped entry (issue #1618): a settings
  file whose only allow is a wildcard (Claude Code `Bash(*)` and its variants, a VS Code
  terminal auto-approve of `*`) no longer meets the condition, and still raises its
  `broad_allow` or `broad_auto_approve` finding. A broad entry beside a scoped one still meets.
- `layer-8-agent-ops.1` (permissions encoded) needs a scoped managed entry (issue #1621): under
  `--managed-settings`, a managed source whose only allow is a Claude Code `Bash(*)` (or `Bash`,
  `Bash(:*)`, `Bash(**)`, `Bash(*:*)`) no longer meets the condition. A broad managed allow
  beside a scoped one still meets.
- CI masking (issue #1622): a top-level `exit`, bare or with any status, ends its script
  body, so every later statement of that body is masked and earns no credit in any CI
  reader (`echo start; exit 0; pytest` no longer counts `pytest`). An `exit` inside an `if`,
  a loop, a `case`, a `{ }` group, a subshell or a function masks nothing after it.
- the "How this was measured" `backlog_ready` line says "a tracker read was cut short in k of n"
  where any of those reads was only a capped issue timeline, keeping "the issue tracker read
  stopped at its page cap" for an issue list that hit its cap (issue #1628).
  `scripts/calibration_corpus.py diff --platform` refuses a corpus seeded without `--platform`.
- API compatibility, a backgrounded apidiff re-raise (issue #1634): a re-raise sent to the
  background no longer counts, in a CI step or a followed script: a line with a bare `&` outside
  quotes (`apidiff a b | grep -q . && exit 1 &`, `[ -s o.txt ] && exit 1 &`,
  `test -n "$(apidiff a b)" && exit 1 &`), a `then`-branch line such as `exit 1 &`, or an `if`
  block closed by `fi &`. A background job's `exit 1` cannot fail the job.
- issue #1640, the next Step not measured. When every gate of the next Step that does not
  hold reads not measured, the badge message and the log.md readiness line read "Step 2,
  Step 3 not measured (needs a full run) · next: CI runs tests" instead of "Step 2 · next:
  CI runs tests", and the top card's lead reads "Step 2, Step 3 not measured · Step 2 of 4:
  supervised agent PRs.". A gate not measured is worded "the CI runs tests gate, not
  measured here (needs a full run)" on the card's gate line, never as a gate not held; when
  every blocking gate reads so the line opens "Step 3 not measured:" in place of "Blocks
  Step 3:". In `/fleet`, the Step funnel counts a repository under a gate not measured only
  when no open gate of its next Step was measured (one with an unmet gate counts under that
  gate), each bar gains `next_not_measured`, the hatched legend line reads "1 with Step 2
  not measured: <gate> (<reason>)", and the front screen in report.md and fleet-view.html
  states each Step's count with its next Step not measured. When an unmet gate stands beside
  one not measured, the badge's "next:" names the first gate that was measured, the gate the
  funnel counts the repository under. No gate, Step or measured value changes.
- the cumulative Step gates (issue #1641, part of #1351) are worded in one module,
  `lib/scoring/gate_words.py`: the Next line (`GATE_CHANGE`), the badge noun (`GATE_NOUN`),
  the card's task (`GATE_TASK`) and gap (`GATE_GAP`) for `instructions` (now "instruction
  file with a check command"), `ci_runs_tests`, `review`, `linters`, `secrets_guard`,
  `coverage_gate`, `wide_review`, `agent_permissions` and `boundaries`. The report, the
  Step ladder, the fleet pages and the docs name Step 2 and Step 3 "Supervised agent
  changes" and "Unattended agent changes"; the ladder's Step 2 and Step 3 meanings read "an
  agent makes changes, and a person reviews each one" and "agents make changes nobody has
  to watch". `assess_fix.py --fix` and `--starter` also run the scans the new gates read
  (`instruction_claims`, `nested_instructions`, `review_evidence`, `secrets_guard`,
  `structure_drift_block`); a gate with no starter file names its task as a manual step.
- the Step ladder (`step-ladder.svg`, issue #1641) draws each gate of a band on its own line
  and grows the band to fit (`assess_diagrams_ladder.band_height`), so a Step that adds four
  gates stays inside the drawing; a band of several gates opens "Gates:" or "Next gates:".
  The tour sample gains a lint workflow, an AI review step and a pre-commit secret scan, and
  its `AGENTS.md` names `python -m pytest` and one pin claim, so it still reads Step 2 with
  `ci_runs_tests` as its one gap, and Step 3 after its fix.
- the "not found in the repository" notes for agent permissions and the secrets guard (#1662)
  are one plain sentence each (issue #1641): both conditions now hold Step gates, so the top
  card's Blocks line prints them, and the shorter notes pass the 25-word plain-English rule.
- issue #1642, evidence classes in the header. The "Generated" line of deterministic-report.md,
  and of the assess-report.md that copies it, ends with sentences naming the evidence classes the
  run read and each one it did not, with why: "Evidence read: static (files and history in source
  control). Not read: runtime (needs a full run), practice (needs GitHub or GitLab access)."
  Every measured value is unchanged.
- issue #1644, decision first. deterministic-report.md gains a "Capability by Step and practice"
  section after "In place" (section id `capability` in the lens menu): every Step, then every
  practice the run has conditions for, with those fully in place first, each opening with its `decides` line, then its
  evidence classes and what the run read (gates held for a Step, conditions by state for a
  practice), then its `blind_to` line. A practice whose level 1 is not measured reads "level 1
  not measured", never level 0; a met condition that is only listed never raises the level; a
  row of hazards reads "hazard present" or "hazard absent"; a `--pack` row follows under its id. The assess-report.md scorecard and Step table take Decides and
  Limits columns copied from it, and the scorecard fold is titled "Capability scorecard". The
  fleet page gains the same section per unit, and its bundle carries each row's and Step's lines
  and evidence classes. The handover lens names the new section (`lens-handover-2`). Every
  measured value is unchanged.
- issue #1646, the next Step's blocker holds rank 1 of the Top 3. The first unmet gate of the
  next Step becomes a ready action worded from the check manifest's fix of its condition, with
  that `condition` set and a Done when that names the gate. With that action at rank 1 and its
  Done when copied, the card's Blocks, Start here and Done when lines name one gate after
  finalize. `assess_finalize.py` refuses a Top 3 whose rank 1
  does not carry that condition, unless a prescribed action already moves it. A gate not
  measured gives no action and never takes rank 1.
- issue #1646, a rank-1 blocker action carried as `done` from the previous `actions.json` is
  `reopened` while this run still reads its gate unmet. The shipped gate state is worded into
  `done_when` only when the run's model keeps that gate's shipped criteria.
- issue #1646, the blocker condition holds rank 1 only on the blocker action itself or on a
  prescribed action; finalize refuses it on any other action.
- issue #1647, at most the three leading attention rows are prescribed, and a row only when it is
  not tied with more than one other row at its score; no row ranked below such a tie is prescribed.
  This replaces the rule that capped the prescribed actions at rank 1 when the top score was 1.
  Held-back rows are listed under Additional Opportunities in the report. A two-way tie at score 1
  now prescribes both rows, and three or more rows tied at the top score prescribe none.
- a scoped run whose root coverage floor may not govern the scope (`unmeasured_reason`
  `root_unresolved`) keeps `coverage_gate.enforced_basis` `threshold_not_read` beside an unread
  GitLab include, where it read `ci_includes_unresolved` (issue #1683): the root gate was read in
  the checkout, so the include is not the nearer cause. The reading stays null.
  The not-measured `layer-6-coverage.1` condition carries the same reason.
- an instruction file with no checkable claim has none failed (issue #1695):
  layer-0-instructions.2 reads `instruction_claims.failed` 0 as met when
  `instruction_claims.total` and `instruction_claims.unchecked` are both 0, where it read not
  measured (#827). A claim found that the repository cannot settle, or an instruction file
  that could not be read, keeps it not measured (`unchecked_instruction_claims`, was
  `no_instruction_claims`). More conditions count on repositories whose instruction files
  make no checkable claim; `assess_fix.py --fix` lifts a Step 1 repository with tests to
  Step 2 again. The instructions gate words name the 200-line budget and no longer ask for
  a claim.
- issue #1697, the top card's headline kind. The default run is kind `step` and its card is
  unchanged. A profile run, and a `--levels` model with no Steps, is kind `readiness`: its bold
  headline is the readiness verdict ("Ready for handover (profile: handover).") rather than
  the Step line, which stays below it with its glossary link, and a model with no Steps no
  longer opens with "This maturity model defines no Steps.". Each kind ends the card with its
  disclosures, one paragraph each, worded only in `lib/headline_kinds.py`: `readiness` carries
  "Not measured is not met" and "Model scope"; `rollup` and `level`, which only a lens will
  choose (#1698), add "Not an attestation", "Token scope" and "Plan gates". `assess_finalize.py`
  stops the run before any write, naming the disclosure id, when `assess-report.md` does not
  carry one byte for byte, and on an unknown kind.
- issue #1698, the `rollup` headline's "not held" counts only a measured condition that does
  not hold. A condition not applicable, declined, or waiting on a `requires:` not met is named
  apart (`not applicable N`, `declined N`, `waiting on another condition N`), each only when some
  condition is in it. A lens may add disclosures to its headline kind's, in its own order,
  never drop one.
- issue #1717: the `/ghsync` skill is now `/reposync`, so the setup collector `core.ghsync_root`
  is `core.reposync_root`, and the run input it names, read by `ci_checks`,
  `ci_model_jobs`, `gitlab_include_renames`, `gitlab_merged_ci`, `review_automation` and
  `secrets_guard`, is `reposync_root`. `assess_signals.py --ghsync-root` is `--reposync-root`;
  the old flag still works and prints a deprecation warning. No measured value changes.
- issue #1744, the doc graph reads Mintlify sites (`mint.json`, or a Mintlify `docs.json`):
  the navigation file is a hub node and entry point linking every listed page, and `/route`
  links inside the site folder resolve against it. A route naming no page or file, and a listed
  page that does not exist, are broken links. A repository with no Mintlify navigation
  file reads as before.
- issue #1746, when the instructions gate is unmet the top card's Blocks and Start here lines and
  the blocker action name only the failing criteria, each with its measured value, in place of one
  fixed sentence for the gate. The Blocks line also says which criterion of the gate was not
  measured.
- issue #1747: the instruction-file check no longer reports `stale_path` for a span with
  box-drawing characters (a tree cell), for a missing leading-dot word that is neither a known
  dotfile name nor ends in a known extension (`.slug`, `.md`), or for a version-line suffix
  under a first segment the repository lacks (`release/2.x`). `stale_references` can
  fall. The placement check, which reads the same path references, no longer counts tree cells.
  An existing dotfile still earns path credit.
- issue #1749: a token without admin access gets 404 "Not Found" from the classic protection
  read. When the branch read then reports `protection.enabled` false (as on a branch protected
  by rulesets only), the branch reads as having no classic protection. `change_controls`
  reports the ruleset's approval and status-check counts instead of null, `review_reality`
  `review_required` can read false instead of null, and `config_drift` reports a protection
  snapshot of such a branch as drift instead of making the block unavailable.
- A pre-commit hook that discards its own failure no longer counts (#1751): an `entry` (with
  its `args`) ending in `|| true`, `|| :`, `|| echo`, `|| printf` or a trailing `exit 0`, read
  with the CI mask rules. The `pre_commit` guardrails gate needs at least one hook that can
  fail, and a masked secret-scanning hook is no secrets guard, in the config or in a CI
  `pre-commit run`.
- When a hazard or a declined condition blocks the first measured gate of the next Step, the top card keeps
  that blocker's Start here and Done when, in the run and after finalize, instead of the first
  open action of the Top 3 (#1757).
- A gate declined by disabled hook files says to remove their `.disabled` suffix, not the
  agent-level marker (#1757).
- In a git repository with tracked files, scc reads past `.gitignore` and keeps
  tracked files only, so tracked files an allowlist `.gitignore` hid are scored
  again and untracked files scc alone scored leave the treemap (#1772).
- the `ci_runs_tests` gate requires tests (issue #1775): `layer-5-ci.1` reads
  `ci_checks.enforced_test_runs`, so a CI step must run a test command and be able to fail
  its job. A linter or type checker alone no longer holds it. Repositories with lint-only
  CI drop: they lose this gate, so one that held Step 3 or above on it falls below Step 3. A command the scan
  cannot read as tests or not (`make check`, `npm run check`, `pre-commit run`, a test
  runner it does not recognise) reads not measured, never unmet. A pinning test counts for
  the API compatibility condition only when CI runs tests. A `--levels` condition that still
  reads `ci_checks.enforced_check_runs` is evaluated as before, so lint-only CI still meets
  it and holds its gate; it is listed and no longer counted. Change it to
  `ci_checks.enforced_test_runs`. A score is comparable only within a
  method version.
- issue #1815 (part of #1344): the capability section of deterministic-report.md and of the fleet
  page now reads a model's `lead_decisions`. The named rows and Steps open the section under
  "Decisions that lead", in the model's order, and are not repeated under Steps or Practices; the
  fleet page bundle carries them as `lead`. The shipped profiles name some, so their output
  changes; the default model names none, so a default run reads as before. No score, Step or
  measured value moves.
- a `make` or `just` CI step is judged on the recipe it runs (issue #1819): the committed
  Makefile or justfile is read as text and never run, with its prerequisites, variables,
  includes and `$(MAKE)` / `just` lines followed. `make check` whose recipes run pytest now
  holds the `ci_runs_tests` gate instead of reading not measured, and one whose recipes only
  lint reads unmet. `make test` whose recipe only lints reads unmet too. A recipe the scan
  cannot settle (an unset program variable, `.ONESHELL`, a conditional, a shebang recipe, a
  Makefile the step's directory leaves open that disagrees with another) reads not measured.
  PowerShell (`pwsh -c`, `powershell`, a `.ps1` script given arguments) and a one-word script
  path such as `run: scripts/ci` read not measured instead of no tests; a script path with a
  suffix (`scripts/run_tests.py`) reads by its name; `jest --init` runs no test.
- The written report opens with a "Decisions that lead" section when the run's maturity model names
  `lead_decisions` (the `citizen` and `handover` profiles), copied from `assess_report.py --stdout`,
  and `assess_finalize.py` refuses a report that does not. A model without the field is unchanged,
  and no score, Step or gate moves (#1825).

39 (4.0.0 release): one rule change, without a bump.
- secrets-guard level 2 is also met by GitHub push protection, read on the platform pass
  (`github_secret_scanning`); secret scanning alone meets level 1 only. Read and off on a
  github.com remote with no CI scan, level 2 reads unmet instead of `secret_scanning_not_read`.

39 (4.0.0 release): two rule changes, without a bump.
- issue #922, three hollow cases read unmet. A Makefile target with no prerequisite whose
  recipe runs only true, :, exit 0, or echo or printf lines with nothing chained after
  them (no ;, &&, ||, | or >) resolves unknown ("runs nothing"), so a named make test with
  recipe true no longer counts in agent_environment.check.named_total, and the target is
  not a check entry point. A settings hook event counts in agent_ops hook_events only when
  it holds a prompt, agent, http or mcp_tool hook, or a command other than true, : or exit 0; an empty
  event list or a hook with no type counts 0. Architecture-doc references count toward
  structure_drift boundary_patterns only when the docs name two or more distinct module
  paths, compared normalised (./src/a.py is src/a.py, src/core/ is src/core); CODEOWNERS is unchanged. The trade-off: a doc that names several components, of
  which only one is a module path (#874), now counts 0. In the local corpus,
  santifer/career-ops moved this way: its docs/ARCHITECTURE.md names dashboard/ beside
  root scripts and data directories.
- a new counted condition, `model-ci-gated.1` (issue #1242, tag `governance`): no CI job that
  calls a model API (an eval harness, an agent action or the Claude Code CLI, a model-provider
  secret, `pytest -m eval` or an `evals/` path) runs on every default-branch push or every pull
  request update without a gate (a paths filter, a schedule or manual trigger only, a label,
  pull request types without synchronize, GitLab `rules:changes:`). `cancel-in-progress` is
  recorded, not a gate. Not measured (`no_model_jobs`) with no such job, and
  (`trigger_unresolved`, `ci_jobs_unread`) when none is ungated but one could not be settled.
  It gates no Step.

39 (4.0.0 release): 53 rule changes since 38.
- issue #799, a CI command continued with a trailing backslash is joined onto its first
  line before it is read, so mvn ${MVN_ARGS} -T8 \ ... verify reads verify and credits
  test_or_lint_configured and enforced_check_runs (Layer 5 level 1), where it read
  no_check_command. A GitHub ${{ ... }} expression reads as one word, and a shell
  expansion before a make, mvn, gradle, go or cargo goal is not read as the goal.
- issue #799, a Maven run with -DskipTests or -Dmaven.test.skip and only lifecycle phases
  (mvn -DskipTests verify) reads enforced_basis check_target (null) on a CI line, where
  it read true. With no other check, test_or_lint_configured reads null with the new basis
  value check_target, since verify may still run a lint plugin. A plugin goal beside it
  (checkstyle:check) is read as before.
- issue #799, a run, script or command input under a uses: step's with: reads as a shell
  run only when the action runs it: a local action whose committed action.yml has a run:
  step of exactly ${{ inputs.<name> }}, or nick-fields/retry, reactivecircus/
  android-emulator-runner, coactions/setup-xvfb, gabrielbb/xvfb-action,
  uraimo/run-on-arch-action and the vmactions/<os>-vm family. An
  actions/github-script script is not read. Any other action's input still counts in
  test_or_lint_configured but reads check_target (null) for enforced_check_runs and
  lint_runs, where it read true.
- issue #799, xvfb-run [flags] and timeout [flags] DURATION are read through to the
  program they run, and a committed CI script reached through a tracked symlink that
  leaves the checkout is never read.
- Doc freshness leaves generator-directive pages out of the staleness share (issue #816):
  a mkdocstrings `::: pkg.mod` stub renders from code at build time, so it leaves
  doc_staleness.summary.measured_docs and no longer reads as a stale hand-written doc.
  A hand-written page that embeds one directive is still measured.
- A parallel docs/ page maps to one production module (issue #817): never to test or
  fixture code, by its stem (a module file or directory) before its parent directory's
  name, with ties broken by the longest shared path suffix, then depth, then path. A page
  that once mapped to a mirrored tests/ directory or to a whole parent-named sibling
  directory is now measured against the module it documents, or falls back to its
  explicit links or the repo baseline when only test code matches.
  A stem common to many modules (setup, config, main) matches only a directory, and a
  top-level docs/ page never maps to the docs/ directory itself.
  A module file that shares only its stem with the page yields to the page's explicit
  code links.
- Layer 4 level 2 measures file size over production source, not over every scored file
  (issue #820): stats_summary.loc_by_class.source.p95 replaces stats_summary.loc.p95, and
  the test set is reported apart in stats_summary.loc_by_class.test.
- observability.rung reads instrumentation from code as well as manifests, and the
  runbook name pattern no longer matches ordinary words (issue #823). A Python
  `logging.getLogger`, Go `log/slog`, `java.util.logging`, SLF4J, Android `Log`, Apple
  `OSLog`, Erlang/Elixir `:telemetry` or `ActiveSupport::Notifications` call in
  production source counts as instrumented, as do the Rust `tracing` and `log` crates in
  a Cargo.toml runtime dependency table and `mix.exs`, `Package.swift`, `pubspec.yaml`
  and `gradle/libs.versions.toml` manifests. Manifest names match whole (no letter or
  digit either side), so `hotel-booking` no longer reads as OpenTelemetry. A manifest,
  logger or config under a test, fixture, example, vendored or generated path
  (lib/path_classes.py) is not credited, and a doc under a test or fixture path is not a
  runbook. On-call in a doc name needs a word or path-segment boundary, so
  `function-call-in-default-argument.md` is not a runbook. The rung can move either way.
- Promissory markers set aside unambiguous fixture trees (issue #824): testdata/, test_data/,
  test-data/, __fixtures__/, __snapshots__/, mdtest/ and resources/test/ at any depth, and
  fixture/, fixtures/ or snapshots/ below a test directory, not only tests/fixtures/. A
  production tree named like one (core/snapshots/, a packages/fixtures package) still counts,
  and a scoped run reads the path relative to the unit. A linter's fixture noqa no longer
  counts toward promissory_markers.families.suppression.total or .stale (Layer 3 levels 1
  and 2), so both can fall on a repository with fixtures outside tests/fixtures/.
- issue #859, GitLab `project:` and `component:` includes match the ghsync clone ignoring
  case, as GitLab paths do. `project: Grp/CI-Templates` reads the clone `grp/ci-templates`
  on Linux too, where it read `not_cloned` (and `test_or_lint_configured` null); macOS and
  Windows already found it. Two clones differing only in case are ambiguous and read
  `not_cloned`.
- A monorepo run with two or more units shows the unit roll-up under the headline (issue
  #865): the lowest unit's Step with the measured units at the next Step, then the change
  that moves the most units to their next Step, a change at the root ranked first on a tie.
  The repository's Step and headline are unchanged; a single-unit run renders as before.
- coverage_gate reads Codecov status targets (issue #882, lib/testing/coverage_codecov.py): each
  coverage.status.project / .patch status in the first codecov.yml Codecov reads is a gate
  with tool codecov. A project `target: auto` (or no target) makes
  threshold_meets_minimum null with unmeasured_reason `codecov_target_not_read` where it
  read false; a numeric project target counts (80% is a gate at 80) and
  enforced_meets_minimum reads null with enforced_basis `status_check_unconfirmed` where
  it read false, since whether branch protection requires the status is not read. A
  patch status is left out of threshold_meets_minimum and of the CI-run reading (an
  `auto` target is left out of the CI-run reading too, so neither nulls an unrun floor's
  false), so the
  other gates decide (project 20% beside patch 100% reads false); when patch statuses
  are the only gates, the reading is null with `codecov_patch_only` where it read false.
  Repositories with no Codecov status section are unchanged.
- Name-only pinned agent matches are hints that need confirmation (issue #883, decision on
  #883 of 2026-11-22). A pinned match with no `[bot]` suffix or verified app identity
  (`noreply@anthropic.com`, `copilot@` addresses, the `copilot` login, `cursoragent@cursor.com`,
  OpenHands' address and `openhands-agent`) no longer counts as an agent author until it is
  confirmed in `[identities]` or matched by an `[[ai_usage.agent_identities]]` rule:
  - `ai_usage.agent_authored_*` and `agent_either_*` can fall, and
    `identities_awaiting_confirmation` can rise (new `pinned_agent_hint` evidence);
    `covered_author_agents` names only the `[bot]` apps, and `limits` gains one line.
  - `delivery.agent_authored_share` reads null while a sampled change author is an
    unconfirmed name-only login (such as `copilot`); `delivery.unconfirmed_ai_accounts`
    counts those accounts.
  - GitLab notes: a note by a `delivery.AI_REVIEWERS` username or a hinted login leaves AI
    review undecided (and a human comment it precedes), so `delivery.ai_review_share`,
    the human comment figures and `review_reality`'s GitLab shares read null until the
    account is confirmed, where they read a number. A note by an account confirmed as a
    bot is no longer a human comment (#765 semantics).
  - Unchanged: `[bot]`-suffix apps, AI co-author trailers, GitHub AI review (a bot-gated
    `AI_REVIEWERS` login) and the Copilot coding agent's commit address
    `198982749+Copilot@users.noreply.github.com`, now pinned by its GitHub id in
    `AGENT_RULES` (it counted before through the `copilot` login rule).
- Under a caller's own maturity model whose Step 1 has a gate the repository does not meet,
  the headline now carries the Next line naming Step 1 and its gates (#889). The default model
  is unchanged: its Step 1 has no gate.
- Below the first Step of a caller's own model whose Step 1 has a gate, the executive summary
  reads `Not yet at Step 1 of M.` with a Next line and a call to action, instead of nothing (#889).
- Under a caller's own model, a Step whose name differs from the default model's now reads
  the model's own Step name in the executive summary, not the default ladder sentence (#889).
- The badge of a measured repository below Step 1 takes Step 1's colour, not the not-measured
  grey (#889).
- issue #893, a known lint action step whose literal with: input makes it install only is
  no lint run: astral-sh/ruff-action and chartboost/ruff-action with args: --version (or
  -V, --help, version, help), and golangci/golangci-lint-action at v9 or later with
  install-only: true, read lint_runs false (no_lint_command) where they read true. A ruff
  args or golangci install-only value set but not settled (a ${{ }} expression, an empty
  args, an install-only value other than true or false, install-only: true on a SHA or
  branch ref) reads check_target (null). A value whose only expression is one
  ${{ matrix.<key> }} is read per value of the job's literal matrix axis: any leg that
  lints keeps the credit, all legs install only read false. install-only: false,
  install-mode, only-new-issues, a golangci ref before v9 (where install-only is not an
  input) and a with: the reader cannot read (a merge key, a quoted key, an alias) keep the
  credit. Layer 5 and test_or_lint_configured do not move.
- issue #893, a reviewdog/action-* step reads lint_runs null (check_may_pass) where it read
  true: every listed action defaults to fail_level none and fail_on_error false, so the step
  never fails its job. Only a literal fail_level of any, info, warning or error keeps the
  credit; fail_on_error: true alone reads null (reviewdog ignores it when a fail level is
  passed), apart from action-tfsec, which passes only -fail-on-error. An expression or
  another casing (Error) reads null.
- issue #893, a folded (- >, run: >) or plain multi-line CI scalar is read as the one
  command YAML makes of it: a GitLab item - > / ruff / --version runs ruff --version and
  is no lint run. A literal block (run: |) still reads one command per line.
- issue #923, a GitHub step that uses a local composite action (uses: ./.github/actions/x)
  is read through the action's run: steps, one level and repo-local only, never executed:
  a composite that runs ruff check . and pytest credits test_or_lint_configured,
  enforced_check_runs and lint_runs, where it read no_check_command. The caller's
  continue-on-error and if: false mask every copied step, and each step keeps its own
  shell:, continue-on-error and || true masking. ${{ inputs.<name> }} in a copied run: takes
  the caller's literal with: value or the action's literal default; one left in command
  position, and a nested local action (not followed), read check_target (null). A run: whose command is
  ${{ matrix.<key> }} is read once per literal matrix value (include and exclude applied),
  so cmd: ['ruff check .', 'pytest'] is credited; a matrix command that cannot be expanded
  (a fromJSON matrix, an unset key) reads check_target (null) on all three signals where
  it read false. A block-list matrix value such as - ruff check . that a step runs is no
  longer counted again outside that step.
- Shell, make and hatch commands are parsed per program (issue #955, `lib.command_flags`), at
  Layer 3 (`lint_runs`) and Layer 5 (`enforced_check_runs`):
  - A shell's `-e` takes no value, so `sh -e ./ci/run.sh` and `bash -e scripts/test.sh` run
    their script (false before; now null and true). `-o`, `--rcfile` and `--init-file` take one.
    `--norc` is not `-c`.
  - `bash -c "<cmd>"` reads its string as the command when it is one plain command (`bash -c
    "make test"` reads true). A list, pipeline, redirection or substitution in the string, or
    a string that cannot be split, reads null rather than false.
  - make's `-j N`, `-l N`, `-o` and `-W` values are no longer targets, for checks and lint
    alike, so `make -j 4 build` reads false (was null) and `make -j 4 lint` is a lint run.
  - A make run whose recipes cannot fail it runs no check and no linter: a dry run (`-n`,
    `--dry-run`, `--just-print`, `--recon`, `-t`, `-q`, or a cluster such as `-kn`) or
    `-i` / `--ignore-errors`. Real make exits 0 with a failing recipe, so `make -n test` moves
    from met to false. `-k` still exits 2 and still counts.
  - `hatch run lint` has the name trust of `make lint`: it is a lint command and a lint run
    (Layer 3 true, was null).
- Layer 0: instruction files are read by the same classifier, so a CLAUDE.md that names
  `bash -e scripts/test.sh`, `bash -c "make test"` or `bash --rcfile rc ./test.sh` now names
  a check (`agent_environment.check.named_total` can move from 0 to 1), as CI reads it.
- issue #1008, a check whose failure the step may hide reads not measured. On a CI
  line the scan reads as a check, a || fallback that can pass (pytest || echo failed),
  a check before && with more of the step after it, and a check inside a multi-line
  { } group or function body called before && or in a condition read
  enforced_check_runs and lint_runs (Layer 5 and Layer 3 level 1) null with the new
  basis check_may_pass, where they read true, and the coverage gate's CI run reads
  enforced_meets_minimum null with enforced_basis check_may_pass. || false, || exit 1,
  a check as the last statement and a plain group or function call keep their credit.
  The masking rules also cover if, while and until conditions and one-line groups and
  functions, but the scan reads no check on a line that opens with if, while, until,
  { or f(), so those read as before.
- issue #1008, a GitHub ${{ ... }} expression on a run line holds no shell operator:
  pytest -n ${{ matrix.workers || 'auto' }} is no longer split at its ||, so the new
  fallback rule does not read it as pytest || 'auto' (it stays credited).
- A scoped coverage_gate run reads the root coverage.py config (issue #1032): a Python
  scope with no coverage.py config of its own counts the root `fail_under` when CI runs
  coverage from the repository root (or names the root config with `--rcfile` /
  `--cov-config`), so coverage_gate.threshold_meets_minimum and enforced_meets_minimum
  can move from false to true. When where CI runs coverage is not resolved and the root
  floor would change the reading, threshold_meets_minimum reads null with
  unmeasured_reason `root_coverage_config_unresolved`, where it read false. Whole-repo
  runs are unchanged.
- `instruction_placement.loaded_in_full` lists an agent or `SKILL.md` file over 200 lines
  or over 5000 estimated tokens, most tokens first (issue #1045); it was over 200 lines,
  longest first, so a long-line file under 200 lines (about 20k tokens in this repository)
  was left out. Informational: no condition or Step reads it.
- a new counted condition, `skill-disclosure.1` (issue #1045): every SKILL.md and agent
  definition within 500 body lines and 5000 estimated tokens, with a name, a description
  of 1024 characters or fewer, and references that resolve one level deep. Not measured
  (`no_skill_files`) with none. It gates no Step, so no Step moves; "Practices in place"
  can.
- a new counted condition, `contributor-files.1` (issue #1045, tag `docs`): a CONTRIBUTING
  guide and a SECURITY policy (or a link to GitHub private vulnerability reporting) at the
  root, in `.github/` or in `docs/`, or the owner's shared policy in its `.github` repository
  (read with gh); with none in the tree and the owner's not read, the policy is not measured
  (`org_policy_not_read`), never missing. Not measured (`knowledge_base`) for a knowledge base.
  It gates no Step.
- a new counted condition, `skill-script-tests.1` (issue #1045, tag `behaviour`): every skill
  that holds scripts has tests beside them in its own folder (presence, not coverage; tests
  only outside the folder are named but do not count). Not measured (`no_skill_scripts`)
  with no skill holding a script. It gates no Step.
- a new counted condition, `skill-personal-data.1` (issue #1045, tag `governance`): no skill
  or agent file holds an email, phone number, home path, IP address, SSH login or key (names
  are not detected; a credential-shaped assignment is counted for information only). Not measured (`no_skill_files`) with none. It gates no
  Step.
- issue #1046, Gradle dry runs and exclusions and pdm / poe read-through on the CI reader.
  ./gradlew -m check (and -qm, --dry-run, --task-graph) runs nothing: it reads no check and
  no lint run where it read enforced_check_runs true and may_lint. -Pm and -Dmode=x are no
  dry run. A task named after -x / --exclude-task is not run (check -x check, test -x test
  and ktlintCheck -x ktlintCheck read false), and check -x test reads null (check_target),
  as mvn -DskipTests verify does. pdm run <program>, pdm [run] <script> and poe <task> are
  read like hatch run: pdm run ruff check . is a lint run and pdm run pytest a check, where
  both read nothing. A [tool.pdm.scripts] entry that shadows the program reads null in
  ci_checks and indirect_run in coverage_gate, and a bare pdm <word> with no such script
  reads false (pdm exits 2). The Gradle and pdm parsing is one module, lib.runner_args,
  shared with the coverage gate.
  pdm scripts are read from every tracked pyproject.toml; with none tracked, pdm run <word>
  and poe <word> read null (check_target), since pdm run test falls back to the shell's test.
- issue #1061, the CI-line reader reads five forms by what the shell runs. A line that
  opens a compound command is read from the command it runs: (pytest), if ! pytest; then
  exit 1; fi, { pytest; } and f() { pytest; }; f read enforced_check_runs true where they
  read no check, and if pytest; then echo ok; fi, while and until loops that break and
  groups called before && read null (check_may_pass), as the #1008 masking rules say.
  In a GitHub bash or sh run: body with pipefail off (the default bash -e {0}, shell: sh),
  a check piped into another command (pytest | tee log), or inside a { } or ( ) group piped
  on ({ pytest; } 2>&1 | tee log), is masked, since the step takes
  the last command's status: it reads false (not_enforced) where it read true, or null
  (check_may_pass) when a later statement reads PIPESTATUS or re-raises a status.
  shell: bash, set -o pipefail and GitLab keep the credit. A function no statement of
  its run: body calls (f() { pytest; } alone, or named only in echo f) is masked too;
  one named only as another command's argument (retry 3 f) reads null. dash ci.sh runs a script
  as sh ci.sh does. A || fallback is judged by the commands that run, not its words:
  pytest || echo false, pytest || echo exit and pytest || echo failed || exit 1 read
  null (check_may_pass) where they read true.
- The headline and badge name gates, never a count (issue #1083): `headline.summary`, the
  badge message and the log.md readiness line read "Step N · next: <gate>" or "Step N · all
  gates held"; the Next line names blocking gates only; the tally line is relabelled
  "Catalogue coverage". `HEADLINE_VERSION` is 3.
- The report and the log.md entry open with "Since last run" (issue #1083): the actions
  closed since the previous run, each with its commit (a done action in the committed
  actions.json whose completed_sha is on HEAD's history and not an ancestor of the previous
  run's measured commit),
  the gates gained or lost, and the next blocker; a first run says it is the first run.
- /assess proposes removals (issue #1084): an instruction file whose always-on text
  `instruction_placement` flags (over 200 lines and over half the file, the scan's own
  thresholds) gets a `remove` gap action with its measured always-on line count. It is
  advice only; the number of practices is never scored.
- The pruning ledger (issue #1084): "since last run" credits a done `remove` action as
  "Pruned: always-on text in <file>, saved N always-on lines" (the measured drop) once the
  file has stayed unflagged and no gate lost for two runs on new commits; a flag or a
  lost gate resets the count. Nothing is scored.
- Each skill folder and each plugin `agents/` and `commands/` folder is a unit (issue
  #1098), with its own readings, Step and place in the unit roll-up. A repository without
  `SKILL.md` files or a `.claude-plugin/plugin.json` finds the same units as before.
- The report opens with a three-line executive summary and one call to action (issue
  #1102): "Step N of M: <what an agent can do here>.", "Next: <the blocking gate as a
  task>. Then you reach Step N+1: <what it allows>.", "Since last run: ..." (or "First
  run." / "not known"), then "Start here:" with the gate's task linked to its catalog
  entry. Plain words: no layer, no condition id and no count of practices.
- issues #1124 and #1126, Gradle option values, build and project-path tasks.
  A Gradle option that takes a separate value (--warning-mode all, --console plain,
  --max-workers 2, -I init.gradle, -F off, -M sha256 and the rest of Gradle 9.4's list,
  plus -b, -c and the --tests filter) no longer has its value read as the task, so
  ./gradlew --warning-mode all check credits Layer 5 where it read false. Every task a
  Gradle line names counts (./gradlew clean check), not only the first.
  ./gradlew build reads as a check where a tracked build file applies a JVM or Android
  plugin (java, java-library, application, Kotlin JVM, Android), and null (check_target)
  where none is read; build -x check, -m build and --dry-run build read false.
  In the coverage gate, a project-path task (./gradlew :app:jacocoTestCoverageVerification,
  :app:check) credits only a gate in that project's build file (app/build.gradle[.kts]);
  a gate in another project's or the root build file reads null (indirect_run). The project
  path is read under the Gradle root, the nearest tracked settings.gradle[.kts] at or above
  the -p start or the gate (cd android && ./gradlew :app:... credits android/app/build.gradle);
  -b / -c read null.
- `assess_core.py` takes `--profile NAME` or `--levels FILE` (issue #1150): the `level` and
  `headline` blocks evaluate that maturity model instead of the default. Two profiles ship
  under `levels/profiles/`: `handover` (every gate plus linters in CI, review evidence and
  documentation freshness at level 1) and `citizen` (instructions and CI running the
  tests); each row is a default row, unchanged. Under a profile or a custom model the
  executive summary opens with the model's name and "Ready for handover (profile:
  handover)" or the practices still missing, and marks any practice the default model does
  not define. The Step ladder and the evidence waffle draw the run's model (neither is
  drawn for a custom file), the since-last-run section compares no gate across two models
  ("Model changed since last run (default → handover); gates not compared"), and the unit
  roll-up line says it reads the default model. A default run is unchanged.
  `/fleet --profile NAME` passes the profile's file as `--levels`.
- ci_checks reads the toolkit's own regression gate include as running no project tests
  (issue #1152): a `remote:` of exactly
  `https://raw.githubusercontent.com/bjcoombs/ai-native-toolkit/<ref>/templates/assess-gate.yml`,
  or a `component:` ending `/ai-native-toolkit/assess-gate@<version>`, is the include status
  `toolkit_gate` and counts as read, so a GitLab project whose only include is the gate reads
  `test_or_lint_configured` false when no job runs a check, where it read null. Every other
  `remote:` include stays `not_offline`.
- issue #1153: under the opt-in `--managed-settings` (`assess_core.py`, `assess_signals.py`,
  `fleet.py`) or a single repository's `[agent_ops] managed_settings = true`,
  `agent_ops.summary.permissions_encoded` also reads true when a managed settings source on
  the machine running the check (managed-settings.json, managed-settings.d/, the macOS
  com.anthropic.claudecode plist, the Windows Policies\ClaudeCode registry value) lists a
  permission entry, and null (not measured, `managed_settings_unreadable`) when the
  repository has none and a managed source exists but cannot be read. Without the option the
  reading is unchanged: the repository alone.
- A monorepo run with two or more units adds a "Learn from:" line to the unit roll-up for
  each unit whose next gate a sibling unit already holds (issue #1155), naming up to three
  such siblings. Counts-only output drops the lines. The Steps and the headline are unchanged.
- A run whose level result is unavailable leaves `prior-level.json` untouched (issue #1158),
  where it used to delete it: the previous good run's baseline and pruning ledger survive,
  and "since last run" says the baseline was kept, naming that run.
- issues #1162 and #1163, a Gradle run's working directory selects the project it runs in.
  In the coverage gate, an unqualified task run from a known directory (-p app,
  --project-dir app, cd app && ../gradlew ..., or the step's working-directory: app)
  credits only a gate at or under app (app/build.gradle, app/sub/build.gradle). A gate in
  another project (lib/build.gradle) reads null (indirect_run) where it read true, since
  allprojects {} or a projectDir override can still reach it. A -p value that is a shell
  expansion, an absolute path or above the root, or a -p in a directory that is not
  resolved (a defaults: working-directory), also reads null. With no -p and no
  cd, at the repository root, the reading is unchanged.
  The Gradle root is now the nearest tracked settings.gradle[.kts] at or above that
  working directory, falling back to the gate's own directory only when the directory is
  not resolved. In a repository with two Gradle builds (a root settings.gradle and
  android/settings.gradle), ./gradlew :app:jacocoTestCoverageVerification at the root no
  longer credits a gate only in android/app/build.gradle: it reads null (indirect_run).
  cd android && ./gradlew :app:... and ./gradlew -p android :app:... keep their credit.
  The working directory is left unresolved (today's reading) where a cd sits on a line
  that runs Gradle twice, or after a quote (bash -c "cd app && ../gradlew ...").
- issue #1164, a GitHub step whose command is an expression or a shell variable
  (run: ${{ inputs.cmd }} in a reusable workflow, ${{ env.CMD }}, $CMD, ${CMD}) reads
  check_target (null) on test_or_lint_configured, enforced_check_runs and lint_runs where it
  read no_check_command (false), unless another line settles them; masked, it reads false.
  A literal env: value of the step, job or workflow is read in its place, so env CMD set to
  ruff check . with run: $CMD is credited. A variable only as an argument (pytest $ARGS) or
  part of a word ($GITHUB_WORKSPACE/ci.sh) reads as before. A shell $NAME is not read
  from env: when the run value assigns NAME itself, when an earlier step writes NAME to
  $GITHUB_ENV (either form), or when its value holds ;&|()<> (word splitting runs no
  operator). A composite action's env: values
  take the caller's literal with: inputs too.
- issue #1165, a job- or step-level continue-on-error given as an expression reads
  check_may_pass (null) for the checks it covers where it read enforced_check (true).
  ${{ matrix.<key> }} is resolved from a literal matrix: on a step copied per value each copy
  takes its own value; on the job, or a step not copied, any true value masks (not_enforced)
  and all false keeps the credit. ${{ true }} and ${{ false }} read as the literals.
- The pruning ledger credits a file trimmed in several removal rounds once, for the whole
  drop from the first round's starting size (issue #1168), where it credited each round from
  its own starting size and double-counted the overlap.
- a new `secrets-guard` row (issue #1173, tag `governance`): level 1, a secrets hook or CI
  scan (graded config_only, listed, not counted); level 2, a CI scan an agent cannot skip
  (graded measured, counted), not measured (`secret_scanning_not_read`) on a GitHub
  repository with no CI scan. It gates no Step.
- The finding actions read in plain English (issue #1174): "investigate the seam" reads
  "check why these files change together", and so on for nine of the eleven actions. An
  action matched to an earlier run only by its directive text (no `finding`) starts again as
  pending once; one with a `finding` and files keeps its status.
- A `--profile` run keeps its own committed since-last-run baseline in `prior-level.json`
  (issue #1184) and compares gates on its own Steps, so `citizen` and `handover` show gates
  gained and lost on a fresh clone or in CI. A profile run writes only its own record; a
  default run keeps every profile record; a custom `--levels` run keeps none. The CI gate's
  `fail_on_gate_loss` reads the run's own record, so a profile run with no record yet reads
  "no baseline yet" instead of failing.
- Manifest text reads in plain English (issue #1186): 33 condition fixes, reason-code
  meanings and next steps, and scan summaries are split into sentences of 25 words or fewer,
  and the plain-English lint now runs over every manifest prose field except the whys. The
  whys are unchanged; shorter versions await the maintainer's approval.

38 (3.0.0 release): 22 rule changes since 37.
- the displayed headline changes (issue #844): the tally line reads "Practices in
  place: N of M measured, V verified" instead of "Verified practices", the Next
  line's shortfall reads "N more practices are in place", a per-tag strip line
  follows the tally with NOT MEASURED, HAZARD and DECLINED badges, and the badge
  and log.md summary read "Step S · N in place of M measured".
- structure_drift.tier_0.boundary_patterns counts an architecture-doc reference
  only when its resolved files hold module source under a non-dot directory, the
  CODEOWNERS predicate ownership_parser.is_boundary_pattern (issue #874). An
  ARCHITECTURE.md naming only `CONTRIBUTING.md`, `docs/` or `.github/workflows/ci.yml`
  no longer meets Layer 4 level 1, which can move from met to unmet.
- GitLab `rules:` are read as GitLab runs them (issue #884): the first matching rule
  decides, `if:` expressions are evaluated per merge request and branch push pipeline,
  and a top-level `workflow: rules:` gates every job of its file. A job gated by
  `$CI_PIPELINE_SOURCE == "schedule" && $CI_COMMIT_BRANCH == $CI_DEFAULT_BRANCH` or
  `$CI_COMMIT_TAG && ...` no longer runs a check (enforced_check_runs can move from
  true to false); a custom variable, inline, anchored or multi-line rules and `exists:`
  read unknown. Layer 5 level 1 can move from met to unmet or unknown.
- the empty lockfile set (issue #927): layer-5-ci.2 reads not measured
  (no_manifests) when agent_environment.pinning.manifests_total is 0, where it
  read met. Fewer conditions count on repositories with no dependency manifest.
- the lockfile check reads Mix, Pub, SwiftPM, .NET, Gradle, vcpkg and Conan
  manifests (issue #927 part B). Libraries that by convention commit no lock
  (Composer type library, a published Pub package, a SwiftPM library) are
  left out of the count; a Gradle version catalog or NuGet central package
  management reads unlocked. layer-5-ci.2 can move from met to unmet on
  repositories with those manifests, and from unmet to not measured on
  library-only ones.
- ci_checks masks a check in an errexit-exempt position before a top-level `exit 0`
  under the default `bash -e` (issue #936): `pytest && echo ok; exit 0`, `pytest | tee
  log; exit 0` without pipefail, an `if` / `while` condition or a `!` pipeline.
  `ruff check . --exit-zero || pytest` drops `pytest`, a folded `run: >` block is read
  folded, a quoted `{` or `<<EOF` no longer hides a later `exit 0`, and `hatch run
  pytest -V` / `--co` are info calls. Layer 3 and Layer 5 level 1 can move from met to
  unmet; a folded pwsh `pytest` / `exit 0` can move from unmet to met.
- issue #937, two false readings. A coverage gate below 50 percent beside a
  go.mod or Cargo.toml with no gate read for that language reads
  threshold_meets_minimum null (go_rust_gate_form_not_read) where it read
  false, so Layer 6 level 1 and the Step 4 coverage_gate gate read unknown,
  not unmet. A CI check or lint step that runs a committed script no tracked
  file matches (run: ./ci.sh with no ci.sh) reads enforced_check_runs and
  lint_runs null (script_not_found) where it read true: Layer 3 and Layer 5
  level 1 can move from met to unknown.
- `ci` is no longer a trusted check word (issue #951): `make ci`, `npm run ci`, `pnpm ci`,
  `yarn ci` and `./ci.sh` can run a build, a deploy or a test suite, and the recipe is not
  read, so a CI line naming only one reads null with basis `check_target`, like `make foo`;
  so does a `ci` name behind `python`, `source`, `cargo`, Gradle, Maven or `go`
  (`python ci.py`, `cargo ci`, `./gradlew ci`), never a false 0.
  Layer 5 level 1 (`enforced_check_runs`, the Step 3 `ci_runs_tests` gate) and Layer 3
  level 1 (`lint_runs`) can move from met to not measured. `bun ci` and `npm ci` stay
  installs, and a name that also carries a check word (`make ci-test`, `npm run test:ci`)
  still counts. Instruction files keep `ci` (`lib.named_check`): a CLAUDE.md that names
  `make ci` still counts at Layer 0 (`agent_environment.check.named_total`), unchanged.
  A committed `./ci.sh` was credited by its name (`lib.ci_scripts` checks that the file
  is there and never reads its body), so it now reads null `check_target` too; a missing
  one keeps `script_not_found` (#937), and a masked one keeps `not_enforced`.
- issue #954, coverage-gate CI credit edge cases. enforced_meets_minimum (Layer 6
  level 1, the Step 4 coverage_gate gate) no longer credits a CI run that does not
  enforce the gate: a threshold named only in echo or printf text beside a run with
  another threshold, pytest with --no-cov (on the line or in addopts), a Gradle run
  that excludes jacocoTestCoverageVerification (or test, leaving it no execution data)
  with -x or --exclude-task, and a Gradle dry run (-m, also in a cluster such as -qm,
  --dry-run, --task-graph) now read false. pytest -c FILE reads FILE's addopts as the
  run's own, and reads null when FILE was not read. A pytest addopts --cov or Jest
  collectCoverage: true switches on only the gates in its own directory or below, so a
  sibling package's config gate reads false or null where it read true. A threshold
  outside a pytest section of pyproject.toml or setup.cfg (a hatch, pdm or poe script, a
  tox command) is a task-runner gate: indirect_run when CI runs hatch run, pdm, poe (also
  through uv run or poetry run) or tox, and not_run_in_ci when it runs none, where it
  read unread_ci_system. pdm run is read through to the program it runs, so pdm run
  pytest --cov credits a coverage.py gate where it read not_run_in_ci. A second
  --cov-fail-under on one CI line is read as its own gate.
- guardrails reads the run scope (issue #956): a scoped run walks the scope
  only, as coverage_gate does, and a scope root with no ruff, flake8 or mypy
  config is gated by the tool's nearest config at or above it, as each tool
  resolves it (ruff from each file, mypy and flake8 from the directory they
  run in). Ruff's C901 selection resolves select and ignore by specificity (C9
  ranks with C90, an ignore wins a tie), so `select = ["C901"]` beside
  `ignore = ["C"]` is a complexity gate. A threshold states a gate only as a
  standalone number (no letter, digit or underscore on either side, no dot
  before it, so "80th" and "15x" state nothing), and a
  coverage floor's ratio form needs a decimal point, so "step 1" and "v1.0" no
  longer state a floor of 100.
- CI reader edge cases (issue #958): a GitHub workflow whose `on:` block list sits at
  the key's own column (`on:` then `- push`) is read, so ci_checks.enforced_check_runs
  can move from null (`unknown_trigger`) to true or false. A top-level GitLab job named
  `trigger` after a blank line is no longer read as a child pipeline, so a merged
  configuration with no check can move test_or_lint_configured from null
  (`merged_config_partial`) to false. A lint-API include source with surrounding
  whitespace is recorded once.
- agent_consistency drops a leading heading or list ordinal before reading
  threshold numbers (issue #960): `## 2. Coverage` beside a stated 90 is no
  conflict, so agent-consistency level 1 can move from unmet to met. A
  next step for an unlinked system names its primary file (CLAUDE.md) before
  a supplementary rule file.
- The two 2.1.0 signal paths renamed in 2.2.0 load again (issue #970):
  a `--levels` model naming `ci_checks.test_or_lint_runs` or
  `coverage_gate.enforced` reads `ci_checks.test_or_lint_configured` or
  `coverage_gate.configured` and scores the same, with one deprecation line
  on stderr per old path, where it exited 2. Fleet compare reads both sides
  under the new paths, so a 2.1.0 run against a 2.2.0 run lists no added or
  removed leaf for them. `SIGNAL_ALIASES` moves to `lib/signal_aliases.py`.
- issue #1008, a check inside a ( ) subshell that ends in a no-op is masked. A
  || true, || :, || /bin/true or || exit 0 inside a subshell masks the segments
  before it back to the subshell's start, as at top level, so (pytest || true) and
  (cd sub && pytest || true) read as masked, not enforced: enforced_check_runs and
  lint_runs (Layer 5 and Layer 3 level 1) and the coverage-gate CI run can move from
  met to unmet. (pytest && echo ok) and pytest && (echo x || true) keep their check.
- ci_checks.enforced_check_runs resolves a GitLab job's same-file `extends:` chain
  (a name or a list, multi-level, the last parent winning and the job's own keys
  overriding) before it reads `rules:`, `when:`, `only:` and `except:`, and reads
  `except:` with `only:` semantics (issue #1021). A job inheriting schedule-only or
  tag-only rules from a hidden template no longer counts as running on ordinary
  changes, and a job whose `extends:` target is not in the file (an `include:`),
  a cycle, or a job given `rules:` beside `only:` / `except:` reads null. Layer 5
  can move from met to unmet or unknown; no reading moves to met.
- A flow-map `only:` or `except:` (`only: {refs: [tags]}`) reads null instead of
  having its map keys read as ref names (issue #1021); an `only: {refs: [tags]}` job
  moves from running on ordinary changes to unknown.
- three rare lockfile readings (issue #1025): a SwiftPM package with a
  `.library(` product and no `.executable(` product reads skipped_library even
  when it declares an `.executableTarget(` (as a library that ships a build-tool
  or command plugin does), where it read an unlocked app; a Kotlin
  Multiplatform `commonMain.dependencies { ... }` block counts the build, where
  it gave no row; a `package.json`, `composer.json` or `vcpkg.json` with a
  byte-order mark parses, where it gave no row. layer-5-ci.2 can move from unmet
  to not measured on such Swift packages, and from met or not measured to
  unmet on repositories with the other two.
- On a CI line the `.` builtin runs a script like `source` (issue #1033); instruction files
  (Layer 0) read `.` as before. `. ./test.sh` read as no check, a
  false 0; it now reads as `source ./test.sh` does, at Layer 5 (`enforced_check_runs`) and
  Layer 3 (`lint_runs`). A sourced script the tree does not hold reads `script_not_found`
  (null), as `./x` does since #937, where `source ./test.sh` with no file was credited.
  Any other sourced script whose body is not shown reads null (`check_target`), not false
  (`source ./scripts/common.sh`). Sourcing an environment (`. venv/bin/activate`, `source
  .env`, `. ./env.sh`, `. ~/.nvm/nvm.sh`) runs no check and stays false.
- A committed CI script's body is read where it is tracked at the exact path the line runs,
  and for a `./x` run only when git records it executable (mode 100755) (`lib.script_body`): a body that provably fails when its check fails (`set -e` before the
  check, the check as the last top-level statement, or `|| exit 1` after it) reads true,
  so an executable `./ci.sh` ending in `pytest` moves from not measured to met. A body the reader does not
  model, or one whose check cannot fail the script, keeps the name's reading. The only
  reading that moves down is the missing sourced script above.
- A target whose name pairs `ci` with a setup or build word (`make deploy-ci`, `npm run
  build:ci`, `make ci-deploy`, `./scripts/deploy-ci.sh`) reads false (no check), not null,
  unless its body shows a check.
- One `on:` reader for GitHub workflows (issue #1036): shared_tooling.workflow_events
  now reads through ci_triggers.workflow_events. A column-0 `on:` list (`on:` then
  `- issue_comment`) was unread and so credited as running on changes; it is now
  read, so review_automation can move from credited to not credited for a review
  action wired only to `issue_comment`, `issues` or `workflow_dispatch`. Nested list
  items (`branches: - main`, `types: - created`) are no longer read as events. A flow
  list or mapping that runs onto later lines (`on: [workflow_dispatch,` then
  `push]`) is joined in both readers, so ci_checks.enforced_check_runs can move from
  false to true and review_automation from not credited to credited.
- ci_triggers moves on flow collections (issue #1036): a flow list or mapping opened on
  the `on:` line and continued below (`on: {` then `issue_comment: {}` then `}`) reads
  its events where it read `unknown`, so ci_checks.enforced_check_runs can move from
  null to true or false; one that never closes (invalid YAML) reads `unknown`, where
  it read its first line's events, so enforced_check_runs can move to null. Such an
  unclosed `on:` is never credited by review_automation (`ci_triggers.unclosed_on`).

37 (2.2.0 release): four rule changes since 36.
- the empty-set rule and two requires (issue #906): a file-size condition
  reads not measured (no_scored_files) when no file is scored, layer-2-design.2
  requires layer-2-design.1 and layer-4-architecture.2 requires
  layer-4-architecture.1. Fewer conditions count on docs-only repositories
  and tangled import graphs; no shape changes. The default maturity model's
  version moves with it.
- ci_checks closes five false-credit holes (issue #919). A version or usage
  query (`ruff --version`) runs no check; an exit-zero flag (`--exit-zero`,
  `--issues-exit-code=0`), a later top-level `exit 0` in a GitHub run: body
  without errexit (pwsh, a Windows runner, set +e) and a literal `if: false`
  step or job are masked; a workflow in a subfolder of .github/workflows/ is
  not a CI file. Layer 3 level 1 and Layer 5 level 1 can move from met to unmet.
- Layer 6 level 1, and so the Step 4 coverage_gate gate, reads
  coverage_gate.enforced_meets_minimum (issue #921): a threshold of at least 50
  percent that no enforced CI line runs is level 0, where it read 1, and CI the
  scan cannot read is unknown. A JaCoCo MISSEDCOUNT maximum reads unknown, not 0.
- ci_checks recognises common test runners and reads unread targets as unknown
  (issue #920): dotnet test, swift test, mix test, deno test, bazel test, ctest,
  phpunit, pest, rspec, Gradle test tasks, xcodebuild test, php artisan test and
  check-named make, just, task, rake, turbo and nx targets run a check, and a
  wrapper (docker compose run, bundle exec, uv run, poetry run, npx, pnpm exec,
  hatch run) is read by the program it runs, for Layer 3 lint runs as well as
  Layer 5. A target whose recipe is not read (make foo, npm run foo,
  ./scripts/foo.sh, docker run img) reads enforced_check_runs null
  (check_target) where it read false; setup-named targets (make build) still
  read false. Layer 5 level 1 can move from 0 to met or unknown.

36: the agent_consistency block and its conflicts and unlinked signals (issue
    #768): the default maturity model gains the agent-consistency row (no
    conflict is level 1, every system linked to the canonical file level 2,
    fewer than two systems unknown). Existing rows are unchanged.

35: the guardrails block and its stated_pct signal (issue #767): the default
    maturity model gains the guardrails-stated row (half of the configured
    gates stated is level 1, all of them level 2, none found is unknown).
    Existing rows are unchanged.

34: the displayed headline changes (issue #747): the layered "X / 8" score and
    its band names are retired for the deterministic Step, its next unlock and
    "Verified practices: N of M measured"; the badge and the log.md entry carry
    the Step and the tally, and the scorer returns per-layer verdicts only.

33: a repository with no readable CI check whose tree tracks a CI file of a
    system the scan does not parse (Jenkins, CircleCI, Azure Pipelines,
    Bitbucket Pipelines, Travis CI, Buildkite) reads
    ``ci_checks.enforced_check_runs`` null (``basis: unread_ci_system``), so
    its Layer 5 row moves from level 0 to unknown (issue #787).

32: Layer 3 level 1 reads ``ci_checks.lint_runs`` (issue #782): a linter run
    in CI, not a suppression comment. One suppression comment no longer earns the row,
    and a clean repository that lints in CI reads at least 1 where it was
    unknown, so the Layer 3 row can move.

31: ``ai_usage`` buckets an account confirmed in the ``[identities]`` section of
    ``.assess/config.toml`` or ``--fleet-config`` (issue #765) before any pinned
    rule: a confirmed agent counts in ``agent_authored_commits``, a confirmed bot
    or person never does. The same matcher serves ``delivery`` and the GitLab
    note classifier (``gitlab_notes``) under --platform, so a confirmed account
    moves their agent counts too. Without the section nothing changes.

30: a self_referential_tests path whose done review is recorded in the committed
    .assess/actions.json (status done, completed_sha an ancestor of HEAD, the path
    in files) and untouched since that commit leaves the attention list,
    prescribed_actions and the keyhole summary (issue #721), so the Top 3 can move.
    It stays in derived_findings with a reviewed note; a later change re-flags it.

29: coverage_gate reads go-test-coverage's .testcoverage.yml, cargo tarpaulin
    --fail-under and cargo llvm-cov --fail-under-lines (issue #788), and a
    repository holding a go.mod or Cargo.toml with no gate found reads Layer 6
    level 1 as not measured (threshold_meets_minimum null) where it read 0.

28: a masked CI check (``|| true``, ``continue-on-error: true``,
    ``allow_failure: true``, ``set +e`` without a re-raise) or one that does
    not run on ordinary changes (a ``workflow_dispatch``-only workflow, a
    manual GitLab job) no longer meets Layer 5 level 1 (issue #775): it reads
    ``ci_checks.enforced_check_runs``, so the Layer 5 row and the scorer's
    Layer 5 evidence can move.

27: under --platform (and in a full /assess run) GitLab's CI lint API gives the
    merged CI configuration of a repository whose includes did not all resolve
    offline (issue #796): ``ci_checks.test_or_lint_runs`` reads true or false
    where it was null, and ``review_automation`` credits a review component the
    merge pulled in. Offline headless runs are unchanged.

26: Layer 4 level 1 reads structure_drift.tier_0.boundary_patterns instead of
    matched_patterns (issue #785), so a CODEOWNERS whose lines own no module
    source (`*`, `*.py`, `/.github/`, `README.md`, `docs/`) no longer credits a
    declared boundary.

25: ``agent_environment`` adds ``setup_ready`` (the setup half of ``layer5_cap``)
    and ``pinning.unlocked_total`` (issue #786). Layer 5 level 2 reads
    ``unlocked_total eq 0`` instead of the cap: a repository whose instruction
    file names no check can now read level 2, and one with committed setup
    but an unlocked manifest no longer can. ``layer5_cap`` is unchanged.

24: GitLab includes resolve offline (issue #766): ``ci_checks.test_or_lint_runs``
    reads a check in an included local file or a template cloned in the fleet root
    (true), or false when every include resolved without one, where it was null;
    ``review_automation`` credits a review component inside a resolved template;
    a workflow whose ``on`` key reads ``true:`` (YAML 1.1) has its events read, so
    an issue_comment-only review action is no longer credited.

23: ``ci_checks`` no longer counts a bare list item that only names an
    always-check program (``- pytest``, ``- tox``) unless its parent key is a
    GitLab ``script:`` / ``before_script:`` / ``after_script:`` (issue #725), so
    a workflow whose only mention is ``needs: - pytest`` or a ``matrix:`` axis
    ``- tox`` reads ``check_commands`` 0 and Layer 5 level 1 can drop to 0.

22: ``structure.front_door_ratio`` is null when no import crosses a package
    boundary (issue #760), so a single-package repository no longer reads as
    modular through a vacuous 1.0: ``hidden_coupling`` there rests on
    modularity alone, and a ``structure.front_door_ratio`` criterion is unknown.

21: every git-history window and day count is counted back from HEAD's committer
    time instead of today (issue #773): churn windows, ``doc_staleness`` ages and
    window ratios, instruction ``freshness_days`` (and so the grader's freshness
    penalty), ``ai_usage`` counts and the keyhole velocity clock. On a repository
    whose HEAD is old, ages shrink and windows cover the history before HEAD.

20: on a GitLab remote ``review_reality`` reads each sampled merge request's notes
    (issue #716), so ``reviewed_share`` and ``bot_review_share`` are measured
    instead of null and the L7 "hollow required review" row can now fire there.

19: TypeScript and JavaScript sources get an import graph (issue #709), and
    ``select_graph`` measures the dominant source language's graph: a builder
    that covers it decides with its graph or its failure reason, and another
    language's graph stands in when no builder covers it or that builder
    found nothing to graph. Files a builder
    skips (minified bundles, declarations, tests) do not count toward the
    dominant language. A TypeScript- or JavaScript-dominant repository now
    reports ``structure`` available instead of ``no_import_graph_typescript``,
    so keyhole static metrics, structure_drift tier 1, hidden_coupling and the
    scorer's Layer 2 evidence can move there.

18: a Go module (a go.mod with packages) is graphed from its import blocks
    (issue #710) instead of reporting no_import_graph_go, so structure, the
    Layer 2 evidence, and hidden_coupling / refactor_boundary on Go directories
    can move on Go repositories; structure_drift tier 1 empties its static-derived
    lists for a graph that maps no module to a file, and the behaviour block projects the
    static metrics only onto directories in the graphed language.

17: an import graph with no edges reports ``structure.modularity_q`` null with
    ``modularity_reason: no_import_edges`` instead of 0.0 (issue #682), so the
    scorer's Layer 2 evidence on such repositories can move.

16: a root ``agents/*.md`` shaped as an agent definition is reported in
    ``instruction_placement.loaded_in_full`` even without a plugin manifest
    (issue #662), so that list and the scorer evidence drawn from it can move.

15: a repository with no importable Python package reports ``structure``
    ``available: false`` instead of an empty graph (issue #663), so keyhole
    static metrics and structure_drift tier 1 skip it; findings that read the
    static graph can move on such repositories.

14: a tracked source's rival shell spelling no longer hides an untracked
    ``run.sh`` beside it, so the pair ties for ``run.bats`` (issue #648); and a
    GitLab exact protected-branch rule combines with every matching wildcard,
    so a config_drift snapshot of the exact rule can report the wildcards'
    looser levels as drift; and a rename-only commit (no content change) is
    no longer churn or a content change (contract I425-2), so doc and code
    churn, doc ages, staleness ratios and lying_map can move.

13: doc_claims compares pins per (pinned file, tool) (issue #610), so a Node pin
    no longer contradicts a Python pin in one ``.tool-versions``; the L0
    "conflicting doc claims" row and scorer evidence can move.

12: wording and padding inside an instruction-file section no longer lower its
    penalty (issue #619): command_reference is an absolute fenced count, a size
    signal beats always-on wording, fetch lines past the relocatable cap count
    as always-on, and the B cap reads the whole loaded file. Instruction grades
    can move.

11: a leading HTML comment only one of a CLAUDE.md / AGENTS.md pair carries is
    compared, not stripped, so it turns a mirrored_instruction_files into a
    claude_shadows_agents; text after a header comment's ``-->`` (an H1
    included) is body (issue #632).

10: a skill's SKILL.md is a base doc ranked after README.md (issue #614), so it
    owns its skill directory's code in doc staleness and the complexity join,
    and can move doc_staleness.modularity (base_doc_dir_ratio).

9: a parallel-tree ``run.bats`` equally close to a ``run.sh`` and an
   extensionless ``run`` credits neither (issue #635), so a test_focus signal or a
   hotspot "Has test file" row can move.

8: a bats suite is a test file and credits its shell script (issue #593), so a
   co-located ``<stem>.bats`` can now produce self_referential_tests (E2).

7: instruction files are graded on always-on size and share instead of the
   whole-file size curve (issue #560), which moves instruction grades.

6: on a shallow clone every doc-staleness row is confidence "low", which keeps
   it out of lying_map and halves its stale-hub priority (issue #544). A full
   clone's findings do not move.

5: a CLAUDE.md identical to its AGENTS.md below the header (H1 and leading
   HTML comments) is the informational mirrored_instruction_files, not the
   capping claude_shadows_agents (issue #589).

4: the complexity join takes doc ownership from the doc-staleness rule
   (lib.docs.doc_ownership, issue #555): a README beside a design doc owns the
   directory's code, and a non-base doc owns none by directory.

3: the doc-complexity join reads complexity-stats.json's uncapped `files` list,
   so a complex file outside every top-10 list can now produce lying_map,
   unexplained_complexity or good_contract (issue #556). The same list reaches
   candidate_dead_weight (keyhole_signals._high_complexity_paths) and
   orphaned_understanding (understanding_analysis._extract_file_ccn), which
   now also see every scored file.

2: churn counts follow renames, moving staleness ratios, lying_map and hotspot
ranks for files renamed inside the churn window (issue #425).

1: the baseline (issue #554).
