"""The Task Master orchestration command stays removed (#1715).

Its skill was a floor-marked file, so the removal is a declared retirement:
FLOOR.md lists the path, the two queue-driving skills keep the marker and the
gate invocations, and the 5.0.0 release note names the replacement. No other
tracked file outside the dated records names the command.

The command's names are assembled at run time, so a repository search for them
does not match this file.
"""

import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

NAME = "t" + "m"
SKILL_PATH = f"skills/{NAME}/SKILL.md"
REFERENCE_RE = re.compile(rf"skills/{NAME}/|/{NAME}\b|task-{'master'}")
RELEASE_NOTE = "docs/release-notes/5.0.0.md"

# Dated records, written as the repository stood then. `.assess/` is this
# repository's own /assess output, rewritten by the next run.
RECORDS = ("docs/design/", "docs/superpowers/", ".assess/")
# The release note announces the removal; FLOOR.md declares the retirement.
NAMES_THE_REMOVAL = {RELEASE_NOTE, "FLOOR.md"}


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO,
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
    ).stdout
    return [path for path in listed.split("\0") if path]


def test_the_skill_is_gone_and_declared_retired() -> None:
    assert not (REPO / "skills" / NAME).exists()
    floor = (REPO / "FLOOR.md").read_text(encoding="utf-8")
    block = re.search(r"^```floor-retired\n(.*?)^```", floor, re.DOTALL | re.MULTILINE)
    assert block, "FLOOR.md has no floor-retired block"
    assert SKILL_PATH in block.group(1).split()


def test_the_queue_skills_keep_the_marker_and_the_gate_invocations() -> None:
    for skill in ("issues", "marathon"):
        text = (REPO / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
        assert "<!-- floor:cold-verify-completion -->" in text.splitlines(), skill
        for gate in ("start_gate.py", "spawn_verifier.py", "complete_gate.py"):
            assert gate in text, f"{skill} lost {gate}"


def test_no_tracked_file_names_the_removed_command() -> None:
    found = []
    for path in _tracked():
        if path in NAMES_THE_REMOVAL or path.startswith(RECORDS) or "/changes/history/" in path:
            continue
        file = REPO / path
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="ignore")
        found += [
            f"{path}:{number}"
            for number, line in enumerate(text.splitlines(), 1)
            if REFERENCE_RE.search(line)
        ]
    assert not found, "the removed command is still named at:\n" + "\n".join(found)


def test_the_release_note_names_the_removal_and_the_replacement() -> None:
    text = (REPO / RELEASE_NOTE).read_text(encoding="utf-8")
    assert f"`/{NAME}`" in text
    assert "`/issues <number>`" in text
