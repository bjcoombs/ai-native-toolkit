# Review commands

The read-only `gh` calls the automated reviewer runs, read on demand from
`.github/claude-review-instructions.md`. The reviewer's token cannot write;
the review goes out as structured output. Placeholders (`{REPO}`, `{PR_NUMBER}`,
`{HEAD_SHA}`, `{REPO_OWNER}`, `{REPO_NAME}`) carry the values the workflow
prompt supplies.

`gh api` runs only as `gh api repos/{REPO}/...` (unquoted) or
`gh api graphql ...`. The workflow refuses any other endpoint, a quoted
endpoint, a URL, `--hostname`, `-R`/`--repo`, a `GH_*` variable, an `@file`
field and `--input`, so write each call in the forms below.

## Read a full file at the head commit

```bash
gh api repos/{REPO}/contents/{filepath} --method GET -f ref={HEAD_SHA} --jq '.content' | base64 -d
```

## Unresolved bot threads (CodeRabbit)

```bash
gh api graphql -f query='
query { repository(owner: "{REPO_OWNER}", name: "{REPO_NAME}") {
  pullRequest(number: {PR_NUMBER}) {
    reviewThreads(first: 100) { nodes {
      id isResolved path line
      comments(first: 5) { nodes { author { login } body } }
    } }
  } } }' --jq '
  .data.repository.pullRequest.reviewThreads.nodes[]
  | select(.isResolved == false)
  | select(.comments.nodes[0].author.login | test("\\[bot\\]$|coderabbitai"))
  | {id, path, line, author: .comments.nodes[0].author.login, body: .comments.nodes[0].body[0:300]}'
```

## Confirm a line is in the diff

```bash
gh pr diff {PR_NUMBER}
```

An inline comment's `line` (and `start_line`) must be a line of the new side
of a hunk.

## Your own open threads

Your threads were opened by `claude[bot]` (before the review was split into a
read-only job and a posting job) or by `github-actions[bot]` with the
`claude-review:finding` marker in the first comment. Put the ids of those you
want resolved in `resolve_threads`.

```bash
gh api graphql -f query='
query { repository(owner: "{REPO_OWNER}", name: "{REPO_NAME}") {
  pullRequest(number: {PR_NUMBER}) {
    reviewThreads(first: 100) { nodes {
      id isResolved path line
      comments(first: 5) { nodes { author { login } body } }
    } }
  } } }' --jq '
  .data.repository.pullRequest.reviewThreads.nodes[]
  | select(.isResolved == false)
  | select(.comments.nodes[0].author.login == "claude[bot]"
      or (.comments.nodes[0].author.login == "github-actions[bot]"
          and (.comments.nodes[0].body | contains("claude-review:finding"))))
  | {id, path, line, body: .comments.nodes[0].body[0:300]}'
```
