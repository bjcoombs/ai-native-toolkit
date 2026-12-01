# The instruction-file map

The code heatmap scores Markdown as zero, so a 20,000-token `SKILL.md` looks as simple as a README. The instruction-file map (`instruction-map.svg`) draws the files agents load as a treemap of their own, from the `instruction_map` block the deterministic core writes into `run-context.json`.

| Channel | Reading |
|---|---|
| Size | `tokens`; the legend names the counter (`token_family`: ctok's family, `ctok_v4.8:<version>`, when it counted, else `estimate_chars_4`; a ctok that is installed but fails adds the reason, such as `estimate_chars_4:ctok_count_error`; `mixed` when the files differ). The skill's `uv run` core commands pass `--with` the pinned ctok, so on Python 3.12 or later they count with it; a run through plain `python` reads the estimate |
| Hue | `conditional_share`, the share of instruction units with `if`, `when` or `unless`, in five OrRd bands (`<5%`, `5-15%`, `15-25%`, `25-40%`, `40%+`); grey for a file with no instruction units |
| Saturation | commits in the block's `churn_window`, blended toward grey as the code heatmap does, but floored so a file with no recent commits keeps its band hue |
| Blue border | loaded every session (`load: always`); a block 4px or under on a side has no room for it, so the legend names those files instead |
| Dark corner | breaks a skill disclosure rule (`disclosure_breaks`) |

**Which files.** Instruction and rules files found by discovery, the files the root `CLAUDE.md` imports, skills, agents and the `references/` files each skill names, with references in prose formats only: a JSON schema or YAML data file under `references/` is left out, while an import loads whatever its name and stays. A `CLAUDE.md` that mirrors the `AGENTS.md` in its folder (a symlink, or a copy with the same lines below the header) is listed once, under the `AGENTS.md`, and its tooltip and `data-mirrors` name the mirror.

**A proxy, not a grade.** The ratios read instruction shape, not quality: a high conditional share says a file branches often, not that it is wrong. No Step, condition or grade reads the map, and the report never cites it as evidence for one. Its title and legend say so; keep that wording when describing it.

## Run it

After the deterministic core has written `run-context.json` (Step 2), render the map beside the code heatmap:

<!-- chat-skip:start -->
```bash
# <assess-skill-dir> is the directory SKILL.md's own `uv run` lines name. Do not
# assume a reference file gets the harness's path substitution.
uv run "<assess-skill-dir>/scripts/instruction-map-svg.py" "$REPO_ROOT/.assess/run-context.json"
```
<!-- chat-skip:end -->

It writes `instruction-map.svg` beside `run-context.json` (`-o` names another path), so a scoped run's map lands under `.assess/<slug>/`. When the block lists no files (no instruction file, or a profile run that skipped the scan), it prints one line, writes nothing and exits 0: say in the report that the map was skipped and why, in one line. Like the other SVGs it is additive: if it fails, record "could not be generated - <reason>" and continue.

Each block carries its readings in a `<title>` tooltip and as `data-*` attributes (`references/embedding-diagrams.md`); the SVG is themed for light and dark viewers.

`--calibrate` also prints the five largest and five most conditional files and any colour band holding over 80% of the files. A band that wide carries no signal; move its cut points (`BAND_EDGES` in `scripts/lib/instructions/instruction_map_view.py`) and record the run on the PR that does.
