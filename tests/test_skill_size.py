"""Every SKILL.md stays small enough for one Read call (#1764).

The Read tool returns at most 25,000 tokens per call, which is about 66 KB of
this repository's markdown (about 2.65 bytes per token). A skill file past that
is read in part, and an agent can act without its later steps. The ceiling sits
below the cap with margin; detail beyond it belongs in the skill's
`references/`, read on demand.

Files already over the ceiling are listed in EXEMPT with a cap at about their
size, so they cannot grow. Each entry goes once its file is split below the
ceiling: the stale-entry test fails until it is removed.
"""

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

CEILING_BYTES = 60_000

# Path relative to the repository root -> the most bytes the file may hold
# until its split lands (issue #1764 tracks each one).
# How far an exempt cap may sit above the Read cap. An exempt file that large is
# read in part until its split lands (assess-findings is capped at 75,000); the
# bound stops a cap from being raised without limit while it waits.
EXEMPT_SLACK_BYTES = 10_000

EXEMPT: dict[str, int] = {
    "skills/assess-findings/SKILL.md": 75_000,
    "skills/marathon/SKILL.md": 64_000,
}


def size_bytes(path: Path) -> int:
    """Bytes with LF line endings, so a CRLF checkout (Git for Windows) measures the same."""
    return len(path.read_bytes().replace(b"\r\n", b"\n"))


def oversized(root: Path, exempt: dict[str, int]) -> list[str]:
    """Name every skills/*/SKILL.md under root over its byte limit."""
    found = []
    for path in sorted((root / "skills").glob("*/SKILL.md")):
        rel = path.relative_to(root).as_posix()
        limit = exempt.get(rel, CEILING_BYTES)
        size = size_bytes(path)
        if size > limit:
            found.append(f"{rel}: {size} bytes, limit {limit}")
    return found


def test_every_skill_file_is_under_its_limit() -> None:
    over = oversized(REPO, EXEMPT)
    assert not over, (
        "skill files over the size limit (move reference detail into the "
        "skill's references/ and keep each step and its trigger in SKILL.md):\n"
        + "\n".join(over)
    )


def test_exemptions_are_still_needed() -> None:
    missing = [rel for rel in EXEMPT if not (REPO / rel).is_file()]
    assert not missing, f"remove these entries from EXEMPT, the files no longer exist: {missing}"
    stale = [rel for rel in EXEMPT if size_bytes(REPO / rel) <= CEILING_BYTES]
    assert not stale, f"remove these entries from EXEMPT, they fit the ceiling now: {stale}"


def test_ceiling_has_margin_under_the_read_cap() -> None:
    read_cap_bytes = int(25_000 * 2.65)
    assert CEILING_BYTES < read_cap_bytes
    assert all(CEILING_BYTES < cap <= read_cap_bytes + EXEMPT_SLACK_BYTES for cap in EXEMPT.values())


def test_a_skill_file_over_the_ceiling_is_named(tmp_path: Path) -> None:
    big = tmp_path / "skills" / "invented" / "SKILL.md"
    big.parent.mkdir(parents=True)
    big.write_text("x" * (CEILING_BYTES + 1), encoding="utf-8")
    small = tmp_path / "skills" / "small" / "SKILL.md"
    small.parent.mkdir(parents=True)
    small.write_text("x" * CEILING_BYTES, encoding="utf-8")

    assert oversized(tmp_path, {}) == [f"skills/invented/SKILL.md: {CEILING_BYTES + 1} bytes, limit {CEILING_BYTES}"]


def test_an_exempt_file_cannot_grow_past_its_cap(tmp_path: Path) -> None:
    big = tmp_path / "skills" / "invented" / "SKILL.md"
    big.parent.mkdir(parents=True)
    big.write_text("x" * 61_000, encoding="utf-8")

    assert oversized(tmp_path, {"skills/invented/SKILL.md": 62_000}) == []
    assert oversized(tmp_path, {"skills/invented/SKILL.md": 60_500}) != []


def test_crlf_line_endings_do_not_count(tmp_path: Path) -> None:
    skill = tmp_path / "skills" / "invented" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_bytes(b"line\r\n" * (CEILING_BYTES // 5))

    assert size_bytes(skill) == CEILING_BYTES // 5 * 5
    assert oversized(tmp_path, {}) == []
