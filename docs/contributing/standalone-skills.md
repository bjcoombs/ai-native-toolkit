# Standalone skill pipeline

`assess`, `huddle`, `deslop`, `skill-forge`, and `semantic-compress` also ship as standalone ZIPs for claude.ai, Claude Desktop, Cowork, and any other Agent-Skills assistant via `Settings → Customize → Skills → Upload Skill`. The set is whatever `SKILLS` in `scripts/standalone_skill_config.py` lists. Back to the [Map of Content](../index.md).

## Each ZIP must be self-contained

A standalone ZIP ships one skill with no siblings, so a plugin-time cross-skill link (`../<other-skill>/...` or `skills/<other-skill>/...`) cannot resolve. Two mechanisms keep ZIPs whole:

- `bundle_files` vendors a needed file from another skill into the ZIP (for example skill-forge vendors `ab-equivalence`'s `runner-prompt.md`, the wrapper its solo mode fills).
- The build's link localizer (`transform_skill.localize_cross_skill_links`) rewrites every cross-skill reference: to the local copy if vendored, otherwise degraded to a bare mention.

`ab-equivalence` is a **library skill** (composed by skill-forge and semantic-compress, never invoked directly), so it ships **no** standalone ZIP of its own; its files are vendored into the consumer that uses them. `scripts/tests/test_integration.py::test_no_dangling_cross_skill_references` fails the build if any shipped `.md` still carries a `../<skill>` or `skills/<skill>` path - the guardrail that was missing when the ab-equivalence extraction left skill-forge's runner reference dangling.

## Build locally

```bash
bash scripts/build-standalone-skills.sh            # all skills → dist/standalone-skills/
bash scripts/build-standalone-skills.sh assess     # one skill
bash scripts/build-standalone-skills.sh --dest ~/Desktop  # custom output dir
```

## How it works

HTML comment markers in source `SKILL.md` files flag plugin-only content. `scripts/transform_skill.py` strips `<!-- chat-skip:start/end -->` blocks and applies `<!-- chat-replace:key -->` substitutions defined in `scripts/standalone_skill_config.py`.

## Tests

- `scripts/tests/test_transform.py` - unit tests for transformer primitives.
- `scripts/tests/test_integration.py` - full-build ZIP content validation (forbidden strings, expected files).
- Run: `cd scripts && uv run --with pytest pytest -v`. `tests.yml` runs both the `skills/assess/` suite and the `scripts/` suite on every PR and push.

## CI

`.github/workflows/build-standalone-skills.yml` triggers on `plugin.json` version bumps and publishes a per-version immutable release tagged `standalone-skills-v<version>`: one create call, no delete. GitHub immutable releases permanently reserve a tag once it has backed a release, so the old rolling `standalone-skills-latest` delete-and-recreate pattern can never succeed again.

Users do not browse these directly. The per-marathon plugin release (`v<version>`, marked Latest) links to that version's `standalone-skills-v<version>` bundle in its notes, so the README points at `releases/latest` and the release page hands off to the ZIP tag (see [Releasing](./release.md)).

## Vendoring the skills

Two routes copy the skills into another repository; [Releasing](./release.md#what-each-tag-holds) says what each tag holds.

- **The skills alone:** download the skill's ZIP from the `standalone-skills-v<version>` release and unpack it. The ZIP carries the skill as it runs, without `tests/` or the `skills/assess/src` link, so nothing in it needs a symlink.
- **The full tree, tests included:** copy it from the `v<version>` tag with a tool that keeps symlinks, either `git clone --branch v<version>` or `git archive --format=tar v<version> skills/assess | tar -x -C <dest>`, on a host that can create symlinks. On Windows that needs the symlink privilege or Developer Mode, and `git clone -c core.symlinks=true`; without them both routes write the link as a file.

The full tree holds one symlink, `skills/assess/src -> scripts`. Only the mutation run reads it: mutmut 3 names a mutant after its file path with only a leading `src.` stripped, so it mutates `scripts/` through the link to match the tests' `lib.<module>` imports (the `[tool.mutmut]` comment in `skills/assess/pyproject.toml` explains). A copy tool that flattens symlinks, such as a Windows account without symlink privilege, writes `src` as a text file holding `scripts`. That breaks two things in the copy. A mutmut run stops before mutating, because the local command in that comment and `.github/workflows/mutation.yml` both check the link first. In a git checkout, `skills/assess/tests/test_symlink_walks.py::test_repo_src_link_points_at_scripts` fails, because it checks the link on disk. No other test reads the committed link.

## Marker rules

- `<!-- chat-skip:start/end -->` wraps content to remove entirely (plugin path resolution, `$ARGUMENTS`, agent-orchestration infrastructure, namespaced slash commands).
- `<!-- chat-replace:key -->` + next line replaces one line with the standalone text defined in `standalone_skill_config.py`.
- Apply markers to ALL `.md` files in the skill directory, not just `SKILL.md`: reference files with plugin-specific content leak into the ZIP if unmarked.
- Markers must be balanced. Keep them at line start (the transformer handles indented markers via `.strip()`, but line-start is cleaner).
- Run `cd scripts && uv run --with pytest pytest -v` to validate after any marker change.

**When to add markers:** any new skill content that references `${CLAUDE_SKILL_DIR}`, `$ARGUMENTS`, a namespaced slash command (`/ai-native-toolkit:*`), or a Claude Code-only tool (`Agent`, `SendMessage`, a `run_in_background` teammate spawn).
