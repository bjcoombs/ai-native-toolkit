"""Disabled-test markers count only a test switched off (issue #1748).

A conditional ``@pytest.mark.skipif(...)`` runs the test where its condition
holds, so it is not a disabled test; neither is the word ``xfail`` in prose,
such as an ``.mdx`` changelog line. The bare markers still count:
``@pytest.mark.skip``, ``@pytest.mark.xfail`` and an imperative
``pytest.xfail(...)`` call. ``.mdx`` and ``.asciidoc`` read as prose, as
``.md`` and ``.adoc`` do. Fixture strings below carry marker text on purpose.
"""
from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path

import pytest

from lib.keyhole.promissory_markers import (
    FAMILY_PATTERNS,
    PROSE_SUFFIXES,
    MarkerScan,
    scan_promissory_markers,
)

_ENV = {
    "GIT_AUTHOR_NAME": "Dev One", "GIT_AUTHOR_EMAIL": "dev@example.com",
    "GIT_COMMITTER_NAME": "Dev One", "GIT_COMMITTER_EMAIL": "dev@example.com",
    "GIT_AUTHOR_DATE": "2024-01-01T12:00:00", "GIT_COMMITTER_DATE": "2024-01-01T12:00:00",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   text=True, encoding="utf-8", errors="surrogateescape",
                   env={**os.environ, **_ENV})


def _scan_files(tmp_path: Path, files: dict[str, str]) -> MarkerScan:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q")
    for rel, text in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    scan = scan_promissory_markers(repo)
    assert scan.available, scan.reason
    return scan


def _disabled(scan: MarkerScan) -> set[tuple[str, int]]:
    return {(m.path, m.line) for m in scan.markers if m.family == "disabled_test"}


@pytest.mark.parametrize("suffix", [".mdx", ".asciidoc"])
def test_new_prose_suffixes(suffix: str) -> None:
    assert suffix in PROSE_SUFFIXES


def test_mdx_prose_is_not_a_disabled_test_and_todo_counts_whole_line(
    tmp_path: Path,
) -> None:
    scan = _scan_files(tmp_path, {
        "docs/changelog.mdx": (
            "The probe is marked xfail when the token is unset.\n"
            "Use @pytest.mark.skip to park a slow test.\n"
            "TODO write the migration section\n"
        ),
        "docs/guide.asciidoc": "Mark it xfail until the fix lands.\n",
    })
    assert _disabled(scan) == set()
    todos = {(m.path, m.line) for m in scan.markers if m.family == "todo"}
    assert todos == {("docs/changelog.mdx", 3)}


def test_skipif_is_conditional_and_bare_markers_count(tmp_path: Path) -> None:
    scan = _scan_files(tmp_path, {
        "tests/test_a.py": (
            "import sys\n"                                                  # 1
            "import pytest\n"                                               # 2
            "@pytest.mark.skipif(sys.platform == 'win32', reason='posix')\n"  # 3
            "def test_a():\n"                                               # 4
            "    pass\n"                                                    # 5
            "@pytest.mark.skip\n"                                           # 6
            "def test_b():\n"                                               # 7
            "    pass\n"                                                    # 8
            "@pytest.mark.xfail(reason='flaky upstream')\n"                 # 9
            "def test_c():\n"                                               # 10
            "    pass\n"                                                    # 11
            "def test_d():\n"                                               # 12
            "    pytest.xfail('not ready')\n"                               # 13
            "def test_e():\n"                                               # 14
            "    pytest.skip('needs network')\n"                            # 15
            "def xfail_count():\n"                                          # 16
            "    return 0  # the xfail tally\n"                             # 17
            "@pytest.mark.skip(reason='slow')\n"                            # 18
            "def test_f():\n"                                               # 19
            "    pass\n"                                                    # 20
        ),
    })
    assert _disabled(scan) == {
        ("tests/test_a.py", 6),
        ("tests/test_a.py", 9),
        ("tests/test_a.py", 13),
        ("tests/test_a.py", 18),
    }


@pytest.mark.parametrize(("line", "hit"), [
    ("@pytest.mark.skip", True),
    ("@pytest.mark.skip(reason='x')", True),
    ("@pytest.mark.skipif(cond, reason='x')", False),
    ("@pytest.mark.xfail", True),
    ("@pytest.mark.xfail(strict=True)", True),
    ("pytest.xfail('x')", True),
    ("pytest.skip('x')", False),
    ("@unittest.skip('x')", True),
    ("@unittest.skipIf(cond, 'x')", False),
    ("@unittest.skipUnless(cond, 'x')", False),
    ("xfail when the token is unset", False),
    ("@pytest.mark.xfailing", False),
])
def test_disabled_test_pattern(line: str, hit: bool) -> None:
    assert bool(re.search(FAMILY_PATTERNS["disabled_test"], line)) is hit
