"""
Per-skill configuration for the standalone skill ZIP build pipeline.

Each entry in SKILLS maps a skill name to:
  standalone_name        — name field written into the ZIP's SKILL.md frontmatter
  standalone_description — description field (trigger-phrased for description-based
                           auto-matching; no plugin namespacing). The current
                           plugin version + release URL are appended automatically
                           at build time so users see which version they installed
                           in the Skills UI and know where to check for updates.
  source_dir             — path relative to repo root
  replacements           — dict mapping chat-replace:KEY → replacement text
  exclude_dirs           — subdirectories (or file names) omitted from the ZIP
  bundle_files           — optional dict mapping ZIP-relative dest paths → source
                           paths (relative to repo root). Markdown files have their
                           YAML frontmatter stripped during bundling.
  generated_files        — optional dict mapping ZIP-relative dest paths → text the
                           build writes there (assess: plugin-version.json, #1166).
"""

import json
from typing import Any
from pathlib import Path


def _plugin_version() -> str:
    """Read the canonical version from .claude-plugin/plugin.json.

    Standalone descriptions append this so users see the installed version
    in the Skills UI and can compare against the latest release. Single
    source of truth — drift impossible.
    """
    plugin_json = Path(__file__).parent.parent / ".claude-plugin" / "plugin.json"
    version: str = json.loads(plugin_json.read_text("utf-8"))["version"]
    return version


_REPO = Path(__file__).parent.parent
VERSION = _plugin_version()


def _sub_skill_references(subs: tuple[str, ...], host: str, reserved: tuple[str, ...] = ()) -> dict[str, str]:
    """Map each sub-skill's references/*.md to references/<name> in the host's ZIP.

    The files share one folder in the ZIP, so a name that two sub-skills use, or that
    the host skill's own references/ already holds, or that another bundle entry
    writes (``reserved``, the vendored sub-skill bodies), would overwrite a file without
    a word. Refuse it at config load instead.
    """
    taken = {p.name for p in (_REPO / "skills" / host / "references").glob("*.md")} | set(reserved)
    out: dict[str, str] = {}
    for sub in subs:
        for ref in sorted((_REPO / "skills" / sub / "references").glob("*.md")):
            if ref.name in taken:
                raise ValueError(f"{sub} reference {ref.name} clashes with another file in {host}/references/")
            taken.add(ref.name)
            out[f"references/{ref.name}"] = ref.relative_to(_REPO).as_posix()
    return out
RELEASES_URL = "https://github.com/bjcoombs/ai-native-toolkit/releases"
VERSION_SUFFIX = (
    f" Standalone build v{VERSION} — check {RELEASES_URL} for updates and "
    "use the Skills UI's Replace option to upgrade in place."
)


# Per-skill build config. Each skill sets a different subset of keys (names,
# descriptions, dirs, replacement maps, bundled files), so the values stay Any.
SKILLS: dict[str, dict[str, Any]] = {
    "assess": {
        "standalone_name": "assess",
        "standalone_description": (
            "Assess a codebase's AI-agent readiness (autonomy Steps held by named gates, and a "
            "scorecard by practice from navigability to coverage gates) and generate a complexity "
            "hotspot SVG and a doc-navigability graph SVG. TRIGGER when asked for an AI-readiness "
            "review, codebase assessment, complexity heatmap, doc navigability/connectivity map, "
            "migration risk triage, or 'how ready is this code for agents?'. Full script "
            "automation (SVGs, deterministic core) requires terminal access; the practice "
            "assessment works in any context."
            + VERSION_SUFFIX
        ),
        "source_dir": "skills/assess",
        # The standalone copy has no .claude-plugin/plugin.json, so the build writes the
        # version beside the skill for lib/plugin_version.py to read (#1166).
        "generated_files": {"plugin-version.json": json.dumps({"version": VERSION}) + "\n"},
        # changes/ holds the release-time version notes (#1011), not skill content.
        "exclude_dirs": {"tests", "__pycache__", ".pytest_cache", ".venv", "changes"},
        "replacements": {
            # /assess --tour (#1102, #1149): the sample ships in tour/, so the tour runs from
            # the ZIP too. The arguments line drops the Claude Code-only $ARGUMENTS.
            "tour-arguments": (
                "**`--tour` (the guided first run):** when the request asks for the tour, skip "
                "every step below. Do not assess the current repository. Follow "
                "`references/tour.md` (relative to this skill dir) instead: it builds a small "
                "sample repository in a temporary directory, walks the report one section at a "
                "time, has the newcomer make one fix and re-runs so they see the Step move."
            ),
            "tour-build": 'uv run scripts/assess_tour.py build "$(mktemp -d)/tally"',
            "tour-run": 'uv run scripts/assess_tour.py run "<sample>"',
            "tour-fix": 'uv run scripts/assess_tour.py fix "<sample>"',
            "uv-treemap": (
                'uv run scripts/complexity-treemap.py "$REPO_ROOT" '
                '-o "$REPO_ROOT/.assess/complexity-heatmap.svg" '
                '--stats "$REPO_ROOT/.assess/complexity-stats.json"'
            ),
            "uv-doc-graph": (
                'uv run scripts/doc-graph-svg.py "$REPO_ROOT" '
                '-o "$REPO_ROOT/.assess/doc-graph.svg"'
            ),
            "uv-treemap-overlay": (
                'uv run scripts/complexity-treemap.py "$REPO_ROOT" '
                '-o "$REPO_ROOT/.assess/complexity-heatmap.svg" '
                '--stats "$REPO_ROOT/.assess/complexity-stats.json" '
                '--test-pressure "$REPO_ROOT/.assess/run-context.json"'
            ),
            "uv-core": 'uv run scripts/assess_core.py "$REPO_ROOT"',
            "uv-core-mutation": (
                'uv run scripts/assess_core.py "$REPO_ROOT" --opt-in-mutation'
                "  # plus the run's --profile NAME or --levels FILE and every --pack FILE, if it had them"
            ),
            # The opt-in mutation pass is offered via AskUserQuestion in plugin
            # mode (stripped here). Standalone keeps the capability as a manual
            # step: if a mutation tool is installed and test_focus has entries,
            # run the commands below; otherwise the cheap heuristics stand as the
            # Layer 1 read and the report should say the deep pass was not run.
            "mutation-offer-intro": (
                "When `test_focus.entries` holds an entry with test evidence "
                "(`covered_but_hollow` or `sibling_test_only`; files with no "
                "test stay out of the mutation scope), you can deepen the "
                "Layer 1 read manually: install a mutation tool (`mutmut` for "
                "Python, `stryker` for TS/JS) and run the `--test-pressure` step "
                "manually using the commands below - the bounded mutation pass "
                "over the focus files, then the heatmap overlay regeneration. "
                "Without a tool, the cheap hollow-test heuristics already in "
                "`test_pressure` stand as the Layer 1 read; note in the report "
                "that the deep mutation pass was not run."
            ),
            "uv-finalize": 'uv run scripts/assess_finalize.py "$REPO_ROOT"',
            # The Step 4 evidence check: same paragraph as the plugin text, with
            # the script path relative to the unpacked skill instead of SKILL_DIR.
            "evidence-check": (
                "**Verify the scorecard's evidence first** - the only point where a "
                "false claim can still be kept out of the report. Write the scorecard's "
                "`evidence` list to `$REPO_ROOT/.assess/.cache/evidence.json` (after "
                '`mkdir -p "$REPO_ROOT/.assess/.cache"`), then run '
                '`uv run scripts/lib/report/evidence_check.py "$REPO_ROOT" '
                '"$REPO_ROOT/.assess/.cache/evidence.json" --json '
                '"$REPO_ROOT/.assess/.cache/evidence-checked.json"`. '
                "It prints `verified N, rejected M` and exits 0 (all hold) or 1 (some "
                "rejected); without that line, or with no `evidence-checked.json`, the "
                "check did not run - fix it before writing, never read it as a pass. "
                "The output's `evidence` replaces the scorecard's list; entries under "
                "`evidence_rejected` (each with a `reason`) are handed on beside it as "
                "the record of refuted claims, never cited as fact. When every entry a layer cited was rejected, re-score that layer "
                "from `run-context.json` and its remaining verified entries, not from "
                "the earlier prose. Delete both files once read. Assembling "
                "`.assess/assess-report.md` - the scorecard, the snapshots, the verbatim "
                "cross-practice findings, the findings where the repository says one thing and does another, and the mandatory Top 3 "
                "Actions - is a reusable, mostly-deterministic procedure."
            ),
            "uv-emit-workflow": 'uv run scripts/assess_emit_workflow.py "$REPO_ROOT"',
            # assess-followup Steps 5 and 6 render the Top 3 from actions.json (#1251).
            "uv-actions-render": 'RENDER="scripts/assess_actions_render.py"',
            # The bundled layer scorer points plugin users at /doc-contradictions,
            # a plugin-only skill; the standalone ZIP keeps the generic advice.
            "contradictions-handoff": (
                "- **Contradictions are out of deterministic scope - hand them to an "
                "LLM.** The remaining lint check - contradictions between pages - "
                "can't be detected structurally. When the doc set is non-trivial, add "
                "a Top-3 / Additional action telling the user to have *their* agent "
                "read the doc set for contradictions and stale claims (e.g. \"run your "
                "LLM over `docs/` to flag pages that contradict each other or the "
                "code\"). State plainly that `/assess` does not check this."
            ),
            "treemap-exclude-example": (
                'uv run scripts/complexity-treemap.py "$REPO_ROOT" '
                "--exclude regulatory-raw --exclude vetted-context "
                "--exclude '*.csv'"
            ),
            "report-footer": (
                "_Report generated by "
                "[assess](https://github.com/bjcoombs/ai-native-toolkit)._"
            ),
            "pr-footer": (
                "_Generated by "
                "[assess](https://github.com/bjcoombs/ai-native-toolkit)._"
            ),
            # The orchestrator delegates layer-scoring, report-writing, and the
            # end-of-run offers to an agent + two sub-skills in plugin mode. This
            # standalone build has no sub-agents or sub-skills, so each delegation
            # line is swapped for a "read the bundled methodology and apply it
            # inline" instruction; the unit bodies ride along under references/.
            "layer-scorer-delegate": (
                "Read the bundled methodology at `references/assess-layer-scorer.md` "
                "and apply it yourself to produce the per-layer "
                "verdicts with evidence and the structured "
                "`evidence` list the report step re-checks - this context has "
                "no separate agent. Hold that scorecard for the report step."
            ),
            "findings-delegate": (
                "Read the bundled `references/assess-findings.md` and follow it "
                "inline, using the scorecard from the layer-scoring step, to "
                "assemble `.assess/assess-report.md` from the data bus: the verbatim "
                "findings section, the findings where the repository says one thing and does another, and the mandatory Top 3 Actions."
            ),
            "pr-delegate": (
                "Read the bundled `references/assess-followup.md` and follow it inline for "
                "the end-of-run offers (PR, issue tracking, freeze-into-CI) and the "
                "tool-feedback prompt, reading the written `.assess/assess-report.md`."
            ),
        },
        # Bundle the decomposed units inside the ZIP so standalone-mode runs can
        # Read them via relative paths. In plugin mode these are a real agent
        # (agents/) and two sub-skills (skills/); standalone has neither, so the
        # bodies travel with the skill and the delegation lines (above) point at
        # them. Bundled markdown is frontmatter-stripped and marker-transformed,
        # so their own chat-skip/chat-replace blocks resolve like the main SKILL.
        "bundle_files": {
            "references/assess-layer-scorer.md": "agents/assess-layer-scorer.md",
            "references/assess-findings.md": "skills/assess-findings/SKILL.md",
            "references/assess-followup.md": "skills/assess-followup/SKILL.md",
            # lib/plain_language.py reads the rules beside this skill first (#1735).
            "references/plain-language-rules.yaml": "skills/deslop/references/plain-language-rules.yaml",
            # The two sub-skills point at their own references/ files (#1408). Each
            # lands beside its sub-skill body, so the pointer resolves unchanged.
            **_sub_skill_references(
                ("assess-findings", "assess-followup"), host="assess",
                reserved=("assess-layer-scorer.md", "assess-findings.md", "assess-followup.md"),
            ),
        },
    },
    "huddle": {
        "standalone_name": "huddle",
        "standalone_description": (
            "Structured multi-perspective analysis using Six Thinking Hats. TRIGGER when asked "
            "to run a huddle, wanting multi-perspective or red-team/blue-team analysis, needing "
            "to weigh a hard decision from several angles, or wanting panel/board deliberation. "
            "Scales from solo gut-check (1) to board-level deliberation (8+) using Fibonacci "
            "team sizing. Team mode with persistent agents requires the Claude Code CLI."
            + VERSION_SUFFIX
        ),
        "source_dir": "skills/huddle",
        # The team-mode member prompt (#1410) is read only from a chat-skip block of
        # SKILL.md, and team mode does not exist in this build, so it stays out of
        # the ZIP. The build matches every path part, so a file name works here.
        "exclude_dirs": {"member-prompt.md"},
        "replacements": {
            "hat-source": (
                "**Hat methodologies** (`white-hat`, `red-hat`, `black-hat`, "
                "`yellow-hat`, `green-hat`, `blue-hat`) are bundled inside this "
                "skill at `hats/<hat>-hat.md`. Spawn prompts instruct sub-agents "
                "to `Read('hats/<hat>-hat.md')` before applying the methodology "
                "— this is how a fresh-context sub-agent learns the hat without "
                "depending on Claude-Code-only agent infrastructure."
            ),
            "phased-spawn-instructions": (
                "   - The hat methodology for this phase: instruct the sub-agent "
                "to call `Read('hats/<hat>-hat.md')` (relative to the skill root) "
                "and apply that methodology"
            ),
            "capability-detection": (
                "**This standalone build runs phased sub-agent mode for size 2+.** "
                "Team mode (persistent agents with cross-talk) is only available "
                "in the Claude Code CLI and is not reachable from here. Tell the "
                "user one line: \"Running in phased sub-agent mode (N lenses, M "
                "phases — standalone build, team mode not available).\""
            ),
            "branch-phased-row": "| Size 2+ | **Phased Sub-Agent Mode** (below) |",
            "execution-mode-rule": (
                "Two execution modes are reachable in this standalone build. "
                "Pick one deterministically: team size = 1 → solo flat-parallel; "
                "team size ≥ 2 → phased sub-agent mode. Team mode (persistent "
                "agents with cross-talk) is only available in the Claude Code CLI "
                "and is not reachable from here."
            ),
            "team-mode-row": (
                "| **Team mode** | Size 2+, Claude Code only | Persistent agents "
                "with cross-talk — not available in standalone context | — |"
            ),
        },
        # Bundle the hat methodology files inside the ZIP so standalone-mode
        # sub-agents can read them via relative paths. Without this they'd
        # depend on `~/.claude/agents/*-hat.md` which only exists in plugin
        # installs.
        "bundle_files": {
            "hats/white-hat.md": "agents/white-hat.md",
            "hats/red-hat.md": "agents/red-hat.md",
            "hats/black-hat.md": "agents/black-hat.md",
            "hats/yellow-hat.md": "agents/yellow-hat.md",
            "hats/green-hat.md": "agents/green-hat.md",
            "hats/blue-hat.md": "agents/blue-hat.md",
        },
    },
    "skill-forge": {
        "standalone_name": "skill-forge",
        "standalone_description": (
            "Harden a skill or any agent instruction file (CLAUDE.md, AGENTS.md, GEMINI.md, "
            ".cursor/rules, .github/copilot-instructions.md) through judge-panel refinement "
            "rounds until it clears a 3-tier promotion gate, then promote it. A quality gate "
            "that runs after authoring, not an authoring tool. TRIGGER when asked to "
            "test/harden/forge/prove a skill or an instruction file, wanting a skill or a "
            "CLAUDE.md driven through adversarial rounds before shipping, asking 'is this skill "
            "ready?' or 'is this CLAUDE.md safe for a cold-start agent?', or wanting a skill or "
            "instruction file quality-gated by a judge panel. Team mode with persistent judges "
            "requires the Claude Code CLI; this build runs solo."
            + VERSION_SUFFIX
        ),
        "source_dir": "skills/skill-forge",
        "exclude_dirs": {"tests", "__pycache__", ".pytest_cache", ".venv"},
        "replacements": {
            "execution-mode-rule": (
                "Run in solo mode: a single agent plays all three roles - runner, panel, "
                "and lead - in one context, applying the draft to each test case, judging "
                "every transcript through each lens, then amending one thing, round by round "
                "until the gate promotes or the budget ceiling stops it."
            ),
        },
        # skill-forge composes ab-equivalence's runner: solo mode fills the
        # pure-wrapper template verbatim per runner per test case. In the plugin
        # that template lives in the sibling ab-equivalence skill; a standalone
        # ZIP has no siblings, so vendor the one file skill-forge actually uses.
        # The build's link localizer rewrites `../ab-equivalence/.../runner-prompt.md`
        # references to this local copy; the other ab-equivalence files (the
        # contract and the equivalence judge) are not used by the forge loop, so
        # they are not vendored.
        "bundle_files": {
            "references/runner-prompt.md": "skills/ab-equivalence/references/runner-prompt.md",
        },
    },
    "deslop": {
        "standalone_name": "deslop",
        "standalone_description": (
            "Detect and remove the telltale signs of AI-generated 'slop' from any written "
            "text — articles, reports, emails, essays, bios, marketing copy, documentation, "
            "or anything meant to read as if a thoughtful human wrote it. TRIGGER when asked "
            "to 'make this sound less like AI', 'remove the AI tells', 'de-slop this', 'check "
            "if this reads as AI-written', 'make it sound human', 'edit out the ChatGPT voice', "
            "or when a draft is critiqued as generic, puffy, or robotic, or when plain-language "
            "English is asked for, for second-language readers or machine translation. "
            "Also apply as a silent "
            "quality gate before finalizing substantial prose. Based on Wikipedia's 'Signs of "
            "AI writing' field guide."
            + VERSION_SUFFIX
        ),
        "source_dir": "skills/deslop",
        # Pure-markdown skill, portable as-is: no plugin path resolution,
        # $ARGUMENTS, namespaced slash commands, or Claude-Code-only tools to
        # strip, so no chat-skip/chat-replace markers and no replacements.
        "exclude_dirs": set(),
        "replacements": {},
    },
    # ab-equivalence is a library skill: it is composed by skill-forge and
    # semantic-compress, never invoked directly by a user, so it ships no
    # standalone ZIP of its own. The one file a standalone consumer actually uses
    # (the runner-prompt wrapper, by skill-forge solo mode) is vendored into that
    # consumer's ZIP via bundle_files above. semantic-compress's standalone build
    # disables Distill mode (the only other ab-equivalence consumer), so it needs
    # nothing vendored; the build's link localizer degrades its ab-equivalence
    # references to bare mentions.
    "semantic-compress": {
        "standalone_name": "semantic-compress",
        "standalone_description": (
            "Make an LLM-directed document smaller while preserving what it does. Point at core "
            "knowledge the model already holds (a concept name activates it) and keep "
            "project-specific detail explicit and verbatim. TRIGGER when asked to compress, "
            "tighten, shorten, or strip a prompt or instruction meant for an LLM, when an "
            "instruction set explains concepts the model already knows from training, or when "
            "reducing token cost of an LLM-directed prompt without losing meaning. Not for "
            "human-facing prose. This standalone build runs Local Mode (span-level core->pointer) "
            "only; Distill Mode (A/B-validated whole-document compression) requires the runner "
            "harness available in the Claude Code CLI."
            + VERSION_SUFFIX
        ),
        "source_dir": "skills/semantic-compress",
        # Distill mode references the runner harness + ab-equivalence's runner
        # and judge (plugin-only). The chat-replace swaps the
        # distill-availability line for an honest degrade note so the ZIP states
        # distill mode needs the Claude Code CLI; Local Mode ships unchanged. The
        # distill reference docs (distill-loop, transfer-set-design,
        # distillation-report-template) ride along under references/; their
        # team/subagent spawn mechanics are wrapped in chat-skip so only the
        # methodology survives, never a Claude-Code-only tool.
        "exclude_dirs": {"tests", "__pycache__", ".pytest_cache", ".venv"},
        "replacements": {
            "distill-availability": (
                "**Distill mode is not available in this standalone build.** It requires the "
                "runner harness - subagents plus `ab-equivalence`'s runner and judge - "
                "reachable only in the Claude Code CLI plugin. This build runs **Local Mode** "
                "only. To distill a whole document or skill against an A/B "
                "behavioural-equivalence gate, run `semantic-compress` from the Claude Code "
                "plugin."
            ),
        },
    },
}
