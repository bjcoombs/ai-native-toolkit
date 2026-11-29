"""The three host-neutral skill renames of 5.0.0 leave no old name behind (#1452).

No stub skill stays under an old name. The README table and the 5.0.0 release
note list each old name beside its new one, so a search for an old name finds
the new one. Elsewhere the old names survive only in dated records and in the
deprecated alias of the renamed root flag.

The old names are assembled at run time, so a repository search for them does
not match this file.
"""

import re
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

GH = "g" + "h"
OLD_SYNC = GH + "sync"
OLD_REPORT = GH + "report"
OLD_FOLLOWUP = "assess-" + "pr"
RENAMES = {OLD_SYNC: "reposync", OLD_REPORT: "repostate", OLD_FOLLOWUP: "assess-followup"}
ALIAS = f"--{OLD_SYNC}-root"

# The report name also matches inside identifiers and file names. The sync name
# stays a whole word: ids such as `core.<old>_root` appear in compatibility notes.
OLD_RE = re.compile(rf"\b{OLD_SYNC}\b|(?i:{OLD_REPORT})|{OLD_FOLLOWUP}\b")

# Dated records, written as the repository stood then. `.assess/` is this
# repository's own /assess output, rewritten by the next run.
RECORDS = ("docs/design/", "docs/superpowers/", ".assess/")
RELEASE_NOTE = "docs/release-notes/5.0.0.md"
TABLE_HEADING = "Renamed in 5.0.0"
# The alias, its warning, its test and its change notes may spell the old flag.
ALIAS_FILES = {
    "skills/assess/scripts/assess_signals.py",
    "skills/assess/tests/test_ci_includes.py",
}
ALIAS_NOTES = re.compile(r"skills/assess/changes/1717\.\w+\.md")


def _tracked() -> list[str]:
    listed = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=REPO,
        check=True,
        capture_output=True,
        encoding="utf-8",
        errors="surrogateescape",
    ).stdout
    return [
        path
        for path in listed.split("\0")
        if path and not path.startswith(RECORDS) and "/changes/history/" not in path
    ]


def _section(text: str) -> str:
    """The body under the rename heading, up to the next heading."""
    match = re.search(
        rf"^(#+) {re.escape(TABLE_HEADING)}\n(.*?)(?=^#+ |\Z)", text, re.DOTALL | re.MULTILINE
    )
    return match.group(2) if match else ""


@pytest.mark.parametrize(("old", "new"), RENAMES.items())
def test_the_skill_lives_only_under_its_new_name(old: str, new: str) -> None:
    assert not (REPO / "skills" / old).exists()
    text = (REPO / "skills" / new / "SKILL.md").read_text(encoding="utf-8")
    assert f"name: {new}" in text.splitlines()


def test_no_tracked_path_carries_an_old_name() -> None:
    found = [path for path in _tracked() if any(old in path for old in RENAMES)]
    assert not found, "paths still named for an old skill:\n" + "\n".join(found)


def test_no_tracked_file_names_an_old_skill() -> None:
    found = []
    for path in _tracked():
        if path == RELEASE_NOTE or ALIAS_NOTES.fullmatch(path):
            continue
        file = REPO / path
        if not file.is_file():
            continue
        text = file.read_text(encoding="utf-8", errors="ignore")
        if path == "README.md":
            text = text.replace(_section(text), "")
        if path in ALIAS_FILES:
            text = text.replace(ALIAS, "")
        found += [
            f"{path}: {line.strip()[:120]}" for line in text.splitlines() if OLD_RE.search(line)
        ]
    assert not found, "old names are still used at:\n" + "\n".join(found)


@pytest.mark.parametrize("path", ["README.md", RELEASE_NOTE])
def test_the_rename_table_lists_each_old_name_beside_its_new_one(path: str) -> None:
    section = _section((REPO / path).read_text(encoding="utf-8"))
    assert section, f"{path} has no '{TABLE_HEADING}' section"
    rows = [line for line in section.splitlines() if line.startswith("|")]
    for old, new in RENAMES.items():
        assert any(f"`/{old}`" in row and f"`/{new}`" in row for row in rows), (path, old)
    assert ALIAS in section
    assert "--reposync-root" in section
