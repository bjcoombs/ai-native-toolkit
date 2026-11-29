# Confirming bot and agent accounts (issue #765)

Loaded by `/assess` after the deterministic core, on the first interactive run and whenever `ai_usage.identities_awaiting_confirmation` is above 0.

Pinned lists count only the unambiguous agent accounts (a `[bot]`-suffix agent app such as `claude[bot]`) and AI co-author trailers. A name-only pinned match, such as the `noreply@anthropic.com` address or the `copilot` login, is a hint (#883): a person can commit under one, so it is listed with the `pinned_agent_hint` evidence and counts only once confirmed as an agent. Every other account that looks automated is **awaiting confirmation**: it counts as nothing until the human classifies it, and `ai_usage.identities_awaiting_confirmation` gives the number (a count, never a name). The answers live in a committed `[identities]` section of `.assess/config.toml`, so the level stays a function of the commit:

```toml
[identities]  # literal e-mails or logins, matched case-insensitively; never patterns
agents = ["cursor@example.com"]                 # AI agents: their commits count as agent-authored
bots = ["codecov[bot]", "renovate[bot]"]        # automation (dependency, coverage, release bots)
people = ["ann@example.com"]                    # people: never counted as agents
```

An entry matches the author e-mail, the login a noreply address carries (`22429695+codecov[bot]@users.noreply.github.com` is `codecov[bot]`) or a `[bot]` display name. A confirmed class wins over every pinned agent rule, so a person named "Cursor" never counts unless confirmed as an agent. The one exception is a dependency bot (Renovate, Dependabot: `dependency_bot_hint`): it stays in `ai_usage.dependency_bot_commits` whatever the answer, so an agent answer for one changes no count. It is still listed so the answer clears it from the awaiting count; offer **Automation bot** as the expected answer for it. The same section in a `--fleet-config` file extends each repository's (lists append, #706). The listing reads git history only, so an account that reviews but never commits (a GitLab AI review app, whose name alone is a hint there, #883) is never listed: add it to `agents` by hand to count its notes as AI review. A `--platform` run counts such accounts in `delivery.unconfirmed_ai_accounts` and reads the share they would decide (and the first-human-comment percentiles when one posts before the first person) as null until they are confirmed; state that count as a next step too.

List the accounts awaiting confirmation (deterministic, never prompts, prints to the terminal only):

<!-- chat-skip:start -->
```bash
uv run "${CLAUDE_SKILL_DIR}/scripts/identity_candidates.py" "$REPO_ROOT"            # add --json for a machine-readable list
```

`--window` (default `6mo`, the headless default; `all-time` for full history) should match the run's `ai_usage.window` when it differs, so the listing covers the commits the count covered.

Each line names the account, its commits and its evidence (`bot_suffix`, `gitlab_token_user`, `dependency_bot_hint`, `pinned_agent_hint`, `agent_name_hint`, `automation_name_hint`, with `co_author_trailer`, `noreply_address` and `uniform_subjects` as supporting evidence). In an interactive run with at least one candidate, ask **one round of AskUserQuestion calls**, at most four questions per call and one question per candidate, showing the evidence, with the options **AI agent**, **Automation bot** and **Person**. Record the answers (quote each `--confirm` value: `[bot]` is a shell glob), then re-run the core so `ai_usage` reads them:

```bash
uv run "${CLAUDE_SKILL_DIR}/scripts/identity_candidates.py" "$REPO_ROOT" --confirm agent=cursor@example.com --confirm 'bot=codecov[bot]'
```

`--confirm` rewrites only the `[identities]` section of `.assess/config.toml`, regenerated at the end of the file (comments inside that section are not kept; the rest of the file is). Later runs list only accounts not yet classified. A headless or `--non-interactive` run never asks: state "N accounts awaiting confirmation" in the report as a next step, never as a score. Never copy a candidate's name or e-mail into the report, run-context, counts-only output or any other artifact; the listing is for the terminal and the config only. The config is committed, so a confirmed account's e-mail or login is in the repository: it is an identity the history already carries, but record a person by their noreply login where one exists, and tell the user that confirming a person writes their account into a committed file. Leaving a person unconfirmed is fine; they count as nothing either way.
<!-- chat-skip:end -->

## The evidence export

The change-management evidence export (`scripts/assess_evidence.py <repo> --period A..B --out DIR`, #1669) follows the same rule: no login or name anywhere in it. One exception is stated: `manifest.json` records the repository as `owner/name` in `source_system.repository`, the subject of the evidence, so an auditor can re-run the queries (which write it as `<repository>`). The owner there names the repository, not a person who acted on a change, and it appears in no other field. `changes.jsonl` holds each change's commit SHAs (`head_sha`, `merge_sha`) and boolean flags only (independent approval, self-approved, bot-only approval, stale approval, approved after merge, merged by its author, self-merged unapproved, bot-authored, linked issue). The `[identities]` answers decide those flags in memory, and the manifest records the section only as a SHA-256 digest, so an auditor can tell two exports apart by their configuration without reading an account. The auditor re-performs a row from its SHA on the platform. `unlinked_commits.jsonl` (#1672) lists each default-branch commit no change carried by its SHA and one flag, `bot_identity`, never the author's address or name. `tests/test_assess_evidence.py` and `tests/test_change_evidence_e2e.py` fail if a login-shaped field or a fixture account appears in any of the export's files.
