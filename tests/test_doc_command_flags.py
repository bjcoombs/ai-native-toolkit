"""Fenced shell commands in agent and skill docs use only options the tools accept (#1787).

An agent copies a fenced command and runs it. A flag the tool rejects makes the
command exit with an error, and an agent can read that empty output as "nothing
found". `rg --head-limit` is one such flag: ripgrep has no `--head-limit` and exits
with "unrecognized flag". Limit rg output by piping to `head` instead.

The table below names each rejected option per tool. The scan reads every fenced
block in `agents/` and `skills/`, joins backslash-continued lines, finds each command that starts with the tool
(at a line start, or after `|`, `;`, `&&`, `||` or `$(`), and fails on any listed
option in that command.
"""
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

# tool -> options that tool rejects
REJECTED = {
    "rg": ("--head-limit",),
}

_FENCE = re.compile(r"^\s*(```|~~~)")
_SPLIT = re.compile(r"\|\||&&|[|;]|\$\(")
_QUOTED = re.compile(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"")


def _docs() -> list:
    found = sorted((REPO / "agents").rglob("*.md")) + sorted((REPO / "skills").rglob("*.md"))
    return [p for p in found if p.is_file()]


def _fenced_lines(path: Path) -> list:
    """Each fenced shell line with its line number; a line ending in `\\` joins the next."""
    out = []
    inside = False
    start, held = 0, ""
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if _FENCE.match(line):
            inside = not inside
            if held:
                out.append((start, held))
            start, held = 0, ""
            continue
        if not inside:
            continue
        if not held:
            start = n
        if line.rstrip().endswith("\\"):
            held += line.rstrip()[:-1] + " "
            continue
        out.append((start, held + line))
        held = ""
    return out


def _commands(line: str) -> list:
    # Blank out quoted text first, so a `|` inside a quoted pattern does not split.
    bare = _QUOTED.sub("Q", line)
    return [part.strip() for part in _SPLIT.split(bare) if part.strip()]


def _scan(path: Path) -> list:
    hits = []
    for n, line in _fenced_lines(path):
        for cmd in _commands(line):
            words = cmd.split()
            tool = words[0] if words else ""
            for flag in REJECTED.get(tool, ()):
                if any(w == flag or w.startswith(flag + "=") for w in words[1:]):
                    hits.append(f"{n}: {tool} {flag}")
    return hits


def test_docs_found():
    paths = {p.relative_to(REPO).as_posix() for p in _docs()}
    assert "agents/assess-layer-scorer.md" in paths
    assert "skills/assess/SKILL.md" in paths


def test_no_fenced_command_uses_a_rejected_option():
    hits = [f"{p.relative_to(REPO).as_posix()}:{h}" for p in _docs() for h in _scan(p)]
    assert not hits, "options the tool rejects:\n" + "\n".join(hits)


@pytest.mark.parametrize("line", [
    "rg 'x' \"$REPO_ROOT\" --type go --head-limit 5",
    "cat f | rg 'x' --head-limit=3",
    "N=$(rg -c 'x' . --head-limit 2)",
    "rg 'sealed\\s+(class|interface)' \"$REPO_ROOT\" --type java --head-limit 5",
])
def test_scan_catches_the_flag(tmp_path, line):
    doc = tmp_path / "doc.md"
    doc.write_text(f"intro\n```bash\n{line}\n```\n", encoding="utf-8")
    assert len(_scan(doc)) == 1


def test_scan_joins_continuation_lines(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "```bash\nrg --files --hidden \\\n  -g '!.git/**' \\\n  --head-limit 5\n```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == ["2: rg --head-limit"]


def test_scan_ignores_prose_and_head_pipes(tmp_path):
    doc = tmp_path / "doc.md"
    doc.write_text(
        "rg --head-limit is named in prose here\n"
        "```bash\nrg 'x' \"$REPO_ROOT\" --type go | head -5\n```\n",
        encoding="utf-8",
    )
    assert _scan(doc) == []

