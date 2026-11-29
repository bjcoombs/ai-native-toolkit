# Single-item mode: `/issues <number>`

What the issues skill does when its argument is a bare issue number (`/issues 1234`) instead of a scope label. It works one issue, not a queue: no triage pass, no team, no marathon. Paths are relative to the plugin root unless stated.

The worktree layout is the GitHub Work-Source Adapter's: branch `issue-<N>--<slug>`, worktree `worktree/issues/<N>--<slug>` under the repository's container directory (`~/dev/github.com/<org>/<repo>/`), cut from `$BASE_BRANCH` in the Marathon Configuration.

## Pick the mode

The mode comes from the issue's pull requests, read by a script rather than by eye. `<skill-dir>` is the directory the skill's pointer line names (its `${CLAUDE_SKILL_DIR}` path), and `<N>` the issue number:

```bash
ORG=$(gh repo view --json owner | jq -r .owner.login | tr -d '\r')   # run from the repository checkout
REPO=$(gh repo view --json name | jq -r .name | tr -d '\r')
python3 "<skill-dir>/scripts/single_item.py" --repo "$ORG/$REPO" <N>
```

It reads only, and prints one JSON object with `mode`, `pr`, `branch`, `worktree` and `reason`. `worktree` is `null` when the PR's branch is outside the `issue-` convention (a hand-named or fork branch). Only the block above needs the repository checkout. The `gh` and `git -C` commands below may run from the container directory, which is not a checkout, so every `gh` call in them passes `--repo "$ORG/$REPO"`; review and implementation work happen in the named worktree. Exit 2 is a usage error (the argument is not an issue number) and exit 3 a failed `gh` read: report it and stop. A PR belongs to the issue when its head branch starts `issue-<N>--` or the issue's closing references name it, so a combined group's branch named after a lower issue number is found too. The branch lookup is a `head:issue-<N>--` search, not a window of recent PRs, and a closing reference from another repository is skipped. A closed, unmerged PR never counts.

| `mode` | Condition | Section |
|--------|-----------|---------|
| `review` | a PR for the issue is open (the newest wins over a merged one) | [Review](#review-pr-open) |
| `cleanup` | a PR for the issue has merged | [Cleanup](#cleanup-pr-merged) |
| `implement` | no open or merged PR, and the issue is open | [Implement](#implement-no-pr) |
| `stop` | a decomposed parent, or closed with no merged PR | [Stop](#stop) |

Run the section the script names. Never start a second issue from this mode: a new issue needs its own `/issues <number>`.

## Cleanup (PR merged)

1. Confirm the issue closed: `gh issue view <N> --repo "$ORG/$REPO" --json state` piped to `jq -r .state` reads `CLOSED`. If it still reads `OPEN`, the PR body lacked `Closes #<N>`: report it and leave the issue for the human to close, because closing it is a statement that the work is complete.
2. Remove the `in-progress` label: `gh issue edit <N> --repo "$ORG/$REPO" --remove-label "in-progress"`.
3. When `worktree` is `null`, the branch is not one this mode created, so no local branch is deleted: remove only the Review fallback worktree `worktree/issues/<N>--review` if it exists (`git -C <repo>-main worktree remove ../worktree/issues/<N>--review`), then go to step 4. Otherwise, and only when the worktree directory exists, run from the container directory, not from inside the worktree: `git -C <repo>-main worktree remove ../<worktree>`, then `git -C <repo>-main branch -D <branch>` only if the removal succeeded. A worktree with uncommitted changes is not removed: report it and stop.
4. Report the issue, the merged PR and what was removed, then stop.

## Review (PR open)

Use the pr-review-merge skill to drive the PR the script named to merge-ready across its six criteria, working in the worktree the script named (create it from the PR's head branch with `git worktree add` when it is missing; when `worktree` is `null`, use `worktree/issues/<N>--review`). It merges under the repository's merge rule; when the rule leaves the merge to a human, stop at ready and say so.

## Implement (no PR)

1. **Read the contract.** `gh issue view <N> --repo "$ORG/$REPO" --comments`: the body and every comment whose first line is `<!-- triage:clarified-scope -->` or `<!-- triage:decision -->`. Clarified scope overrides the body. An issue that is not `agent-ready` gets one line in the report saying so before work starts, because no triage pass has checked it against the definition of ready.
2. **Set up.** From the container directory, fetch `$BASE_BRANCH` and cut the branch and worktree the script proposed: `git -C <repo>-main fetch origin $BASE_BRANCH` then `git -C <repo>-main worktree add ../<worktree> -b <branch> origin/$BASE_BRANCH`. Mark it: `gh issue edit <N> --repo "$ORG/$REPO" --add-label "in-progress"`.
3. **Delegate.** Spawn one implementing subagent (the `Agent` tool, `general-purpose`) with the worktree path, the issue body and clarified scope, and these instructions: write the failing tests first, implement, run the repository's lint and touched tests, push, and open a PR whose body says `Closes #<N>`. A decomposed child's PR says `Part of #<parent>` beside it, never `Closes #<parent>`.
4. **Review.** When the PR exists, continue in [Review](#review-pr-open).

## Stop

Report the script's `reason` and stop without writing anything. A decomposed parent is a verification unit, never implementation work: run its children one at a time, or run `/issues` for the queue. A closed issue with no merged PR needs a human to say whether it should be reopened.
