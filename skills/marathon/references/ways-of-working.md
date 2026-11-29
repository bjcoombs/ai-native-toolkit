# Ways of working: the lead and its builders

How a marathon lead and its builders split the test, review and merge work. The review stop rule, the bot-reviewer rules, the closing keywords and flake handling are in the `pr-review-merge` skill; this page covers what only a marathon has: several builders, one lead and one merge step. [Flow control](flow-control.md) holds the sizing rules and their evidence.

## 1. Builder test scope

**Rule.** Put this line in every spawn prompt's Project Guidelines: run only the tests your change touches and the project's lint command (from its CLAUDE.md; `make lint` in this toolkit's own repository) before each push, then push. A builder never runs the full suite locally. CI runs it on every push; the lead's merge gate (section 3) sends a PR back through CI when the base has moved under it.

**Reason.** Builders share one machine. When each ran the full suite before pushing, test work tripled and machine load passed 50, so every builder's push waited on the CPU.

## 2. Team size by merge throughput

**Rule.** Size the number of concurrent builders by how many PRs the merge step clears, not by CPU count or the number of ready units: about 5. [Flow control](flow-control.md) rule 1 gives the formula (CI cycle divided by per-merge time, plus one) and recomputes it each wave from the measured wait between first green and merged.

**Reason.** A builder whose PR cannot merge adds no throughput. Its PR goes stale, merges the base again and restarts CI and review. On one run day, 6 to 8 builders produced fewer merges than 4 builders had the day before.

## 3. The lead's merge gate (no merge queue)

With a merge queue on the base branch, the queue runs the base plus the PR on the required checks and the lead enqueues (the Smart Merge section of the skill). Without one, the lead runs this gate before every merge. It does not run the full suite locally: CI is the suite, and the freshness check sends a PR back through CI when the base changed a file the PR touches after its green run. It does not prove CI ran on the latest base: a base change to any other file is not re-tested (see Reason below).

**Rule.** For each PR, in this order, stopping at the first failure:

1. **Freshness.** Find when the PR head's latest green run of the test workflow was created: the creation time of its first attempt, because a re-run attempt tests the same merge commit as the first. Where the required checks come from several workflows, take the earliest of those times. If any file the PR touches changed on the base after that time, update the PR branch (`gh pr update-branch`) so CI re-runs on the new base, and hold the PR. No green run on the head is also a hold.
2. **Clean merge.** Merge the PR head onto the current base in a throwaway worktree, never in the integration checkout. A conflict holds the PR.
3. **Lint.** Run the project's lint command in that worktree.
4. **Regeneration diff.** Run the project's regeneration command, if it has one (`make regen` in this toolkit's repository), and hold on any diff it leaves: a generated file the PR left stale.
<<<<<<< HEAD
5. **Review state.** Every `pr-review-merge` Auto-Merge Criterion holds: no review thread is open, no reviewer's last decisive review requests changes, the review gate has passed on the head (or settled on another conclusion, or its max wait expired: both pass with a warning, Ready Criterion 6), every required check is green, and `closingIssuesReferences` matches the PR's intent (`pr-review-merge` Auto-Merge Criterion 6).
=======
5. **Review state.** Every `pr-review-merge` Auto-Merge Criterion holds: no review thread is open, no changes-requested review stands, the review gate has passed on the head, or settled on a conclusion other than `success` or `skipped`, or its max wait expired (both of the last two go in the merge record as a warning, Ready Criterion 6), every required check is green, and `closingIssuesReferences` matches the PR's intent (`pr-review-merge` Auto-Merge Criterion 6).
>>>>>>> origin/issue-1737--ways-of-working
6. **Merge pinned to the gated head**, so a push after the gate cannot merge ungated. Read `GATED_SHA` (the PR's `headRefOid`) before step 1 and merge with `gh pr merge $PR --squash --admin --match-head-commit "$GATED_SHA"`; a head that moved since makes GitHub refuse, and the gate runs again. Delete the head branch only after the merge call confirms the merge: deleting the branch of an unmerged PR closes the PR.

`python3 "${CLAUDE_SKILL_DIR}/scripts/merge_gate.py" <pr> --closes <issue> --review-check <name> --review-wait <min> --merge` runs these steps from the integration checkout (`--no-closes` for a `Part of` PR; `--tests-workflow <name>` once per workflow behind a required check, `Tests` by default; `--review-check` and `--review-wait` take the review gate's `Re-review check name` and `Max wait for re-review` from the Marathon Configuration (`--no-review-check` when there is none); the gate holds while that run is in progress inside the wait, and passes with a `WARNING` line when it settles on a conclusion other than `success` or `skipped` or the wait expires, per Ready Criterion 6; `--allow-fork` gates a fork's PR, which runs its own lint and regen commands; `--help` lists the rest). It exits 0 when the gate passed (and the PR merged with `--merge`), 2 on a hold with the reason on its `HOLD` or `STALE` line, and 3 when GitHub refused the merge. Without `--merge` it only reports.

**Gates run one at a time.** Two concurrent gates each test the base without the other's PR, so a conflict between them passes both, and they compete for the CPU the builders use.

**A green PR merges without its builder's report.** When a PR's required checks are green and its threads are resolved, the lead runs the gate and merges, whether or not the builder has sent `REVIEW_CLEAR`. The report is a hint; the gate re-verifies everything it claims.

**A required check that fails in a test the PR does not touch** follows the flake rule in `pr-review-merge` (Smart Merge).

**Reason.** Two PRs that each pass CI can break the base together, because each PR's CI ran against an older base. The freshness check catches the case where that matters, a base change to a file the PR touches, at the cost of one CI cycle instead of a local full suite per merge. It does not catch a semantic conflict through a file the PR does not touch: for a PR in the same feature chain as a just-merged PR ([Flow control](flow-control.md) rule 5), run `gh pr update-branch` and wait for green CI even when the freshness step passes. This gate replaced a local full-suite re-check in the toolkit's own marathons on 2026-11-29; judge it by merges per day, base CI failures after a merge and the flaky-test count.
