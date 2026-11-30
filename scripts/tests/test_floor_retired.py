"""The ``floor-retired`` declaration in FLOOR.md ("## Retired"), end to end.

A marked file deleted between the base and the head passes removal detection
only when the head side's FLOOR.md lists its exact path. Every other deletion
fails with the message it always had, and the list is floor core, so editing
it requests the maintainer's sign-off.

The script is driven through its CLI against a scratch repository holding the
shipped FLOOR.md, so the block the tests fill is the block that ships.
"""
import re
import subprocess
import sys
from pathlib import Path

import pytest

import test_floor_pin_exempt as pin
from test_floor_pin_exempt import _run_filter

REPO_ROOT = Path(__file__).resolve().parents[2]
FLOOR_TEXT = (REPO_ROOT / "FLOOR.md").read_text(encoding="utf-8")
SCRIPT = REPO_ROOT / "scripts" / "floor_check.py"
MARKER = "<!-- floor:cold-verify-completion -->"
RETIRED_RE = re.compile(r"(```floor-retired\n)(.*?)(```)", re.DOTALL)

COMPONENT = "skills/demo/SKILL.md"
OTHER = "skills/other/SKILL.md"
DELETED = re.compile(r"marked file deleted .*no rename maps it")

# The pin-exemption suite's `repo` fixture: a base holding the floor core.
repo = pin.repo


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, check=True, capture_output=True,
        text=True, encoding="utf-8", errors="strict",
    ).stdout


def _commit(root: Path, message: str) -> str:
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)
    return _git(root, "rev-parse", "HEAD").strip()


def _markers(root: Path, base: str) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "markers", "--base", base],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="strict",
    )
    return proc.returncode, proc.stdout + proc.stderr


def _floor_with(*entries: str) -> str:
    """The shipped FLOOR.md with its floor-retired block holding ``entries``."""
    assert RETIRED_RE.search(FLOOR_TEXT), "FLOOR.md no longer declares floor-retired"
    body = "".join(f"{entry}\n" for entry in entries)
    return RETIRED_RE.sub(lambda m: m.group(1) + body + m.group(3), FLOOR_TEXT, count=1)


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _marked() -> str:
    return f"# demo\n\n{MARKER}\n\nRun start_gate.py, spawn_verifier.py, complete_gate.py.\n"


@pytest.fixture()
def floor_repo(tmp_path):
    """The shipped FLOOR.md and two marked components, committed as the base."""
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.email", "t@t.t")
    _git(tmp_path, "config", "user.name", "t")
    _write(tmp_path, "FLOOR.md", FLOOR_TEXT)
    _write(tmp_path, COMPONENT, _marked())
    _write(tmp_path, OTHER, _marked())
    _commit(tmp_path, "base")
    return tmp_path


# ── The shipped list ─────────────────────────────────────────────────────────

def test_the_shipped_floor_declares_one_retired_block_under_its_own_heading():
    assert len(re.findall(r"^```floor-retired$", FLOOR_TEXT, re.MULTILINE)) == 1
    section = FLOOR_TEXT.split("## Retired\n", 1)[1].split("\n## ", 1)[0]
    assert "```floor-retired" in section


def test_every_shipped_entry_is_a_path_absent_from_the_repository():
    match = RETIRED_RE.search(FLOOR_TEXT)
    assert match
    entries = [line.strip() for line in match.group(2).splitlines() if line.strip()]
    assert len(entries) == len(set(entries))
    for entry in entries:
        assert not (REPO_ROOT / entry).exists(), f"{entry} is listed as retired but exists"


# ── Deletions ────────────────────────────────────────────────────────────────

def test_an_unlisted_deletion_still_fails_with_the_existing_message(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    _commit(floor_repo, "delete unlisted")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert DELETED.search(out)
    assert COMPONENT in out


def test_a_listed_deletion_passes(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "retire demo")
    code, out = _markers(floor_repo, base)
    assert code == 0, out
    assert f"ok   {COMPONENT}: retired" in out
    assert not DELETED.search(out)


def test_a_listing_covers_only_its_own_path(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    (floor_repo / OTHER).unlink()
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "retire one, delete two")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert f"FAIL {OTHER}: marked file deleted" in out
    assert f"FAIL {COMPONENT}" not in out


def test_a_base_side_listing_does_not_retire_a_head_deletion(floor_repo):
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _git(floor_repo, "rm", "-q", COMPONENT)
    _commit(floor_repo, "retired earlier")
    _write(floor_repo, COMPONENT, _marked())
    _write(floor_repo, "FLOOR.md", FLOOR_TEXT)
    base = _commit(floor_repo, "brought back, entry removed")
    (floor_repo / COMPONENT).unlink()
    _commit(floor_repo, "delete again, unlisted")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert DELETED.search(out)


def test_a_listed_move_out_of_a_component_path_still_fails(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    _git(floor_repo, "mv", COMPONENT, "archive.md")
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "archive demo")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "not a component path" in out


def test_token_weakening_is_unaffected_by_a_listing(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    _write(floor_repo, COMPONENT, "# demo\n")
    _commit(floor_repo, "gut demo")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "floor token weakened" in out


# ── Entries stay verifiable ──────────────────────────────────────────────────

def test_a_listed_path_present_on_the_head_side_fails(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "list a live file")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert f"FAIL FLOOR.md: floor-retired lists {COMPONENT}" in out


def test_a_file_brought_back_to_a_retired_path_fails_until_its_entry_goes(floor_repo):
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _git(floor_repo, "rm", "-q", COMPONENT)
    base = _commit(floor_repo, "retired")
    _write(floor_repo, COMPONENT, _marked())
    _commit(floor_repo, "brought back, entry kept")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert f"floor-retired lists {COMPONENT}" in out


def test_a_new_entry_must_name_a_file_marked_at_the_base(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    _write(floor_repo, "FLOOR.md", _floor_with("skills/never-marked/SKILL.md"))
    _commit(floor_repo, "list an unknown path")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "skills/never-marked/SKILL.md" in out
    assert "not a marked file at" in out


def test_an_entry_kept_from_the_base_needs_no_marked_file(floor_repo):
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _git(floor_repo, "rm", "-q", COMPONENT)
    base = _commit(floor_repo, "retired")
    _write(floor_repo, "notes.md", "x\n")
    _commit(floor_repo, "unrelated")
    code, out = _markers(floor_repo, base)
    assert code == 0, out


def test_an_entry_kept_from_the_base_must_not_name_a_file_marked_there(floor_repo):
    # A base that merged a marked file back to a listed path past the red
    # head-absence rule: the kept entry must not retire it again unsigned.
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    base = _commit(floor_repo, "listed while still marked")
    (floor_repo / COMPONENT).unlink()
    _commit(floor_repo, "delete under the kept entry")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert f"FAIL FLOOR.md: floor-retired keeps {COMPONENT}" in out
    assert f"ok   {COMPONENT}: retired" not in out


@pytest.mark.parametrize(
    "entry",
    ["skills/*/SKILL.md", "skills/demo/../demo/SKILL.md", "/skills/demo/SKILL.md",
     "./skills/demo/SKILL.md", "skills\\demo\\SKILL.md", "skills//demo/SKILL.md",
     "skills/demo/SKILL.md/", "FLOOR.md"],
)
def test_a_malformed_entry_fails(floor_repo, entry):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    _write(floor_repo, "FLOOR.md", _floor_with(entry))
    _commit(floor_repo, "malformed entry")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "FAIL FLOOR.md" in out


def test_a_duplicate_entry_fails(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT, COMPONENT))
    _commit(floor_repo, "duplicate entry")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "more than once" in out


def _unclosed(text: str) -> str:
    match = RETIRED_RE.search(text)
    assert match, "FLOOR.md no longer declares floor-retired"
    return text[:match.end(2)] + text[match.end(3):].replace("```", "~~~")


def _doubled(text: str) -> str:
    return text + "\n```floor-retired\n```\n"


@pytest.mark.parametrize("mangle", [_unclosed, _doubled], ids=["unclosed", "two-blocks"])
def test_a_broken_block_fails(floor_repo, mangle):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    _write(floor_repo, "FLOOR.md", mangle(FLOOR_TEXT))
    _commit(floor_repo, "broken block")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert "FAIL FLOOR.md" in out


def test_a_floor_without_the_block_retires_nothing(floor_repo):
    stripped = RETIRED_RE.sub("", FLOOR_TEXT, count=1)
    _write(floor_repo, "FLOOR.md", stripped)
    base = _commit(floor_repo, "base predates the block")
    (floor_repo / COMPONENT).unlink()
    _commit(floor_repo, "delete")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert DELETED.search(out)


# ── The list is floor core ───────────────────────────────────────────────────

def test_editing_the_list_is_a_floor_core_change_that_requests_the_signoff(repo, tmp_path):
    (repo / "FLOOR.md").write_text(
        "# Floor\n\n```floor-retired\n```\n", encoding="utf-8"
    )
    base = _commit(repo, "empty list")
    (repo / "FLOOR.md").write_text(
        f"# Floor\n\n```floor-retired\n{COMPONENT}\n```\n", encoding="utf-8"
    )
    _commit(repo, "list one entry")
    out = _run_filter(repo, base, "someone", tmp_path)
    assert "floor_core_changed=true" in out
    protected = subprocess.run(
        [sys.executable, "scripts/floor_check.py", "protected", "--base", base,
         "--role", "floor-core"],
        cwd=repo, check=True, capture_output=True, text=True,
    )
    assert protected.stdout.split() == ["FLOOR.md"]


def test_a_dangling_symlink_at_a_listed_path_is_not_a_retirement(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    (floor_repo / COMPONENT).symlink_to("nowhere.md")
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "marked file replaced by a dangling symlink")
    code, out = _markers(floor_repo, base)
    assert code == 1
    assert f"floor-retired lists {COMPONENT}" in out


def test_a_files_override_does_not_narrow_entry_validation(floor_repo):
    base = _git(floor_repo, "rev-parse", "HEAD").strip()
    (floor_repo / COMPONENT).unlink()
    _write(floor_repo, "FLOOR.md", _floor_with(COMPONENT))
    _commit(floor_repo, "retire demo")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), "markers", "--base", base, "--files", OTHER],
        cwd=floor_repo, capture_output=True, text=True, encoding="utf-8", errors="strict",
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
