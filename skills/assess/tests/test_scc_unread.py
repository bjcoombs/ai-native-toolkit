"""Files scc never returns must not vanish from the treemap (#1772).

scc reads an allowlist ``.gitignore`` (``/*`` then ``!/skills/``) as hiding every
file under the re-included folder. The treemap passes ``--no-gitignore`` in a
git repository and keeps tracked files, and counts any tracked file of a
language scc scores that still was not scored. A fake ``scc`` stands in for the
binary; one test at the end runs the real one when it is installed.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from test_complexity_treemap import stubbed_treemap
from test_run_setup import _header_for

from assess_report import render_report
from lib.complexity import scc_scan
from lib.counts_only.content_free import counts_only
from lib.report.anomaly_detector import detect_anomalies

_LANGS = {".sh": "Shell", ".md": "Markdown", ".toml": "TOML"}
_REAL_RUN = subprocess.run


@pytest.fixture(scope="module")
def treemap():
    with stubbed_treemap() as mod:
        yield mod


class FakeScc:
    """``scc`` as 3.7.0 behaves here: a folder walk without ``--no-gitignore``
    returns root-level files only; files named on the command line are read
    whatever any ignore file says. ``hidden`` names stay out of every walk (a
    ``.gitmodules`` rule); ``ignored`` names (``.ignore`` / ``.sccignore``) stay
    out unless the walk turns both files off."""

    def __init__(self, hidden: tuple[str, ...] = (), walk_fails: bool = False,
                 probe_fails: bool = False, ignored: tuple[str, ...] = ()) -> None:
        self.hidden, self.walk_fails, self.probe_fails = hidden, walk_fails, probe_fails
        self.ignored = ignored
        self.walks: list[list[str]] = []

    def __call__(self, args: Any, *a: Any, **kw: Any) -> Any:
        if args[0] != "scc":
            return _REAL_RUN(args, *a, **kw)
        if args[1] == "--version":
            return subprocess.CompletedProcess(args, 0, stdout="scc version 3.7.0\n")
        targets = [Path(t) for t in args[1:] if Path(t).is_absolute()]
        walking = targets[0].is_dir()
        if (walking and self.walk_fails) or (not walking and self.probe_fails):
            raise subprocess.CalledProcessError(1, args)
        if walking:
            self.walks.append(list(args))
            root = targets[0]
            found = root.rglob("*") if "--no-gitignore" in args else root.glob("*")
            out = self.hidden
            if not {"--no-ignore", "--no-scc-ignore"} <= set(args):
                out += self.ignored
            targets = [p for p in found if p.is_file() and p.name not in out
                       and ".git" not in p.parts]
        blocks: dict[str, list[dict[str, Any]]] = {}
        for p in targets:
            lang = _LANGS.get(p.suffix)
            if lang:
                code = len([x for x in p.read_text(encoding="utf-8").splitlines() if x.strip()])
                blocks.setdefault(lang, []).append(
                    {"Location": str(p), "Code": code, "Complexity": 1})
        return subprocess.CompletedProcess(args, 0, stdout=json.dumps(
            [{"Name": n, "Files": f} for n, f in blocks.items()]))


def _install(treemap: Any, monkeypatch: pytest.MonkeyPatch, fake: FakeScc) -> FakeScc:
    monkeypatch.setattr(treemap.shutil, "which", lambda _: "/usr/bin/scc")
    monkeypatch.setattr(treemap.scc_scan.subprocess, "run", fake)
    monkeypatch.setattr(treemap, "lizard_scores", lambda root, **kw: {})
    return fake


def _write(root: Path, rel: str, text: str = "echo one\necho two\n") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _git(root: Path, *args: str) -> None:
    _REAL_RUN(["git", "-C", str(root), *args], check=True, capture_output=True)


def _allowlist_repo(root: Path) -> Path:
    _write(root, ".gitignore", "/*\n!/skills/\n!/root.sh\n!/.gitignore\nlocal.sh\n")
    _write(root, "root.sh")
    _write(root, "skills/a/scripts/deep.sh")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _write(root, "skills/a/local.sh")      # ignored
    _write(root, "skills/a/scratch.sh")    # untracked
    _write(root, "junk/no.sh")             # ignored by `/*`
    return root.resolve()


def _rels(files: list[Any], root: Path) -> list[str]:
    return sorted(f[0].relative_to(root).as_posix() for f in files)


def _run_main(treemap: Any, monkeypatch: pytest.MonkeyPatch, root: Path,
              out: Path) -> dict[str, Any]:
    monkeypatch.setattr(treemap, "render", lambda *a, **k: None)
    monkeypatch.setattr(treemap, "_distribution", lambda v: {"p50": 0.0, "p95": 0.0, "max": 0.0})
    monkeypatch.setattr("sys.argv", ["t", str(root), "-o", str(out / "h.svg"),
                                     "--stats", str(out / "stats.json")])
    treemap.main()
    stats: dict[str, Any] = json.loads((out / "stats.json").read_text(encoding="utf-8"))
    return stats


# --- tracked files are scored; ignored and untracked files stay out ----------

def test_allowlist_gitignore_scores_the_deep_script(treemap, tmp_path, monkeypatch):
    root = _allowlist_repo(tmp_path)
    _install(treemap, monkeypatch, FakeScc())
    files, *_ = treemap.collect(root)
    assert _rels(files, root) == ["root.sh", "skills/a/scripts/deep.sh"]


@pytest.mark.parametrize("make_repo", [False, True])
def test_without_tracked_files_scc_keeps_its_own_ignore_rules(
        treemap, tmp_path, monkeypatch, make_repo):
    """No git repository, or nothing tracked under the root: there is no list to
    hold ``--no-gitignore`` to, so it is not passed."""
    _write(tmp_path, "root.sh")
    if make_repo:
        _git(tmp_path, "init", "-q")
    fake = _install(treemap, monkeypatch, FakeScc())
    files, *_ = treemap.collect(tmp_path.resolve())
    assert _rels(files, tmp_path.resolve()) == ["root.sh"]
    assert "--no-gitignore" not in fake.walks[0]


# --- a tracked file scc still did not score is counted -----------------------

def test_unread_counts_only_tracked_non_excluded_scc_files(treemap, tmp_path, monkeypatch):
    for rel in ("root.sh", "a/hidden.sh", "a/notes.unknown", "a/empty.sh",
                "node_modules/x/hidden.sh", "a/skip.toml", "b/hidden.sh"):
        _write(tmp_path, rel, "" if rel == "a/empty.sh" else "x\n")
    _write(tmp_path, "a/gen.sh", "# Code generated by tool. DO NOT EDIT.\necho\n")
    _write(tmp_path, ".assess/config.toml", 'exclude_patterns = ["skip.toml"]\n')
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-f", "-A")
    _install(treemap, monkeypatch, FakeScc(hidden=("hidden.sh", "skip.toml", "gen.sh")))

    stats = _run_main(treemap, monkeypatch, tmp_path.resolve(), tmp_path)

    # a/hidden.sh and b/hidden.sh only; .assess/ is excluded.
    assert stats["scc_unread"] == {"files": 2, "languages": {"Shell": 2},
                                   "scc_version": "3.7.0"}


@pytest.mark.parametrize("fake,expected", [
    (FakeScc(), {"files": 0, "languages": {}, "scc_version": "3.7.0"}),
    (FakeScc(walk_fails=True),
     {"files": 2, "languages": {"Shell": 2}, "scc_version": "3.7.0"}),
    (FakeScc(hidden=("deep.sh",), probe_fails=True),
     {"files": None, "languages": {}, "scc_version": "3.7.0"}),
])
def test_unread_block(treemap, tmp_path, monkeypatch, fake, expected):
    root = _allowlist_repo(tmp_path / "repo")
    _install(treemap, monkeypatch, fake)
    if fake.walk_fails:
        monkeypatch.setattr(treemap, "lizard_scores", lambda r, **kw: {
            (root / ".gitignore").resolve(): (1, 1.0, [])})
    assert _run_main(treemap, monkeypatch, root, tmp_path)["scc_unread"] == expected


def test_unread_is_null_outside_a_git_repository(treemap, tmp_path, monkeypatch):
    _write(tmp_path, "root.sh")
    _install(treemap, monkeypatch, FakeScc())
    stats = _run_main(treemap, monkeypatch, tmp_path.resolve(), tmp_path)
    assert stats["scc_unread"] is None


def test_a_file_lizard_read_with_no_code_lines_is_not_unread(treemap, tmp_path, monkeypatch):
    """A comment-only ``__init__.py``: lizard reads it at 0 lines, so the treemap
    drops it, and it is not a file nothing read."""
    root = _allowlist_repo(tmp_path / "repo")
    _install(treemap, monkeypatch, FakeScc(hidden=("deep.sh",)))
    monkeypatch.setattr(treemap, "lizard_scores", lambda r, **kw: {
        (root / "skills/a/scripts/deep.sh").resolve(): (0, 1.0, [])})
    assert _run_main(treemap, monkeypatch, root, tmp_path)["scc_unread"]["files"] == 0


def test_files_the_users_scc_ignore_files_exclude_are_not_unread(treemap, tmp_path, monkeypatch):
    """A ``.ignore`` / ``.sccignore`` exclusion is the user's choice: it raises
    no anomaly. A file missing for another reason beside it still counts."""
    root = _allowlist_repo(tmp_path / "repo")
    _install(treemap, monkeypatch, FakeScc(ignored=("deep.sh",)))
    stats = _run_main(treemap, monkeypatch, root, tmp_path)
    assert stats["scc_unread"] == {"files": 0, "languages": {}, "scc_version": "3.7.0"}

    _install(treemap, monkeypatch, FakeScc(ignored=("deep.sh",), hidden=("root.sh",)))
    monkeypatch.setattr(treemap, "lizard_scores", lambda r, **kw: {
        (root / ".gitignore").resolve(): (1, 1.0, [])})
    assert _run_main(treemap, monkeypatch, root, tmp_path)["scc_unread"]["files"] == 1


def test_probe_splits_long_file_lists(tmp_path, monkeypatch):
    paths = [_write(tmp_path, f"d/{i:03d}.sh").resolve() for i in range(40)]
    calls: list[int] = []
    fake = FakeScc()
    monkeypatch.setattr(scc_scan, "MAX_ARG_CHARS", len(str(paths[0])) * 4)
    monkeypatch.setattr(scc_scan.subprocess, "run",
                        lambda a, *x, **k: (calls.append(len(a)), fake(a, *x, **k))[1])
    blocks = scc_scan.probe(paths)
    assert blocks is not None and len(calls) > 1
    assert sum(len(b["Files"]) for b in blocks) == 40


# --- run context, anomalies and report ---------------------------------------

_UNREAD = {"files": 3, "languages": {"Shell": 2, "TOML": 1}, "scc_version": "3.7.0"}


def test_run_header_copies_unread_and_prior_count():
    current = {"files_scored": 1065, "scc_unread": _UNREAD}
    summary = _header_for(current, prior={"files_scored": 1324})["stats_summary"]
    assert summary["scc_unread"] == _UNREAD
    assert summary["prior_files_scored"] == 1324
    bare = _header_for({"files_scored": 1, "scc_unread": None})["stats_summary"]
    assert "scc_unread" not in bare and "prior_files_scored" not in bare


def _codes(ctx: dict[str, Any]) -> dict[str, str]:
    return {a.code: a.detail for a in detect_anomalies(ctx)}


def test_unread_files_raise_an_anomaly():
    detail = _codes({"stats_summary": {"files_scored": 9, "scc_unread": _UNREAD,
                                       "ccn": {"max": 1}}})["SCC_UNREAD_FILES"]
    assert detail == "files=3, languages=Shell 2, TOML 1, scc_version=3.7.0"
    unknown = {"files": None, "languages": {}, "scc_version": "3.7.0"}
    assert _codes({"stats_summary": {"files_scored": 9, "scc_unread": unknown}})[
        "SCC_UNREAD_FILES"] == "files=unknown, scc_version=3.7.0"
    none = {"files": 0, "languages": {}, "scc_version": "3.7.0"}
    assert "SCC_UNREAD_FILES" not in _codes(
        {"stats_summary": {"files_scored": 9, "scc_unread": none}})


def test_large_fall_names_both_tool_versions():
    ctx = {"stats_summary": {"files_scored": 1065, "prior_files_scored": 1324,
                             "ccn": {"max": 1}, "top_hotspots": [{}]},
           "tool_versions": {"lizard": "1.23.0", "scc": "3.7.0"},
           "prior_tool_versions": {"lizard": "1.23.0", "scc": "4.1.0"}}
    assert _codes(ctx)["FILES_SCORED_FELL"] == (
        "files_scored 1324 -> 1065; prior: lizard 1.23.0, scc 4.1.0; "
        "current: lizard 1.23.0, scc 3.7.0")
    ctx["tool_versions"] = {"lizard": "1.23.0"}
    assert _codes(ctx)["FILES_SCORED_FELL"].endswith("current: lizard 1.23.0, scc none")


@pytest.mark.parametrize("before,after,fell", [
    (1324, 1192, False), (1324, 1191, True), (20, 11, False), (20, 10, True),
    (100, 120, False),
])
def test_fall_threshold(before, after, fell):
    ctx = {"stats_summary": {"files_scored": after, "prior_files_scored": before}}
    assert ("FILES_SCORED_FELL" in _codes(ctx)) is fell


def test_report_names_unread_files_beside_the_metrics():
    out = render_report({"stats_summary": {"files_scored": 9, "scc_unread": _UNREAD}}, "r")
    assert ("- **Files scored:** 9\n- **Not read by scc:** 3 tracked files "
            "(Shell 2, TOML 1), scc 3.7.0. They are missing from the heatmap.\n") in out
    unknown = {"files": None, "languages": {}, "scc_version": None}
    out = render_report({"stats_summary": {"files_scored": 9, "scc_unread": unknown}}, "r")
    assert ("**Not read by scc:** unknown number of tracked files, scc version unknown. "
            "Some may be missing from the heatmap.") in out
    none = {"files": 0, "languages": {}, "scc_version": "3.7.0"}
    for summary in ({"files_scored": 9}, {"files_scored": 9, "scc_unread": none}):
        assert "Not read by scc" not in render_report({"stats_summary": summary}, "r")


def test_counts_only_keeps_the_unread_figures():
    block = counts_only({"stats_summary": {
        "files_scored": 9, "prior_files_scored": 12, "scc_unread": _UNREAD}})
    assert block["stats_summary"]["prior_files_scored"] == 12
    assert block["stats_summary"]["scc_unread"] == _UNREAD


# --- the real scc ------------------------------------------------------------

@pytest.mark.skipif(shutil.which("scc") is None, reason="scc not installed")
def test_real_scc_reads_the_deep_script(treemap, tmp_path):
    root = _allowlist_repo(tmp_path)
    scores = treemap.scc_scores(root)
    assert sorted(p.relative_to(root).as_posix() for p in scores
                  if p.suffix == ".sh") == ["root.sh", "skills/a/scripts/deep.sh"]


@pytest.mark.skipif(shutil.which("scc") is None, reason="scc not installed")
def test_real_scc_ignore_files_are_not_unread_but_gitmodules_is(tmp_path):
    for rel in ("a/plain.sh", "a/ig.sh", "a/b/sccig.sh", "m/sub.sh"):
        _write(tmp_path, rel)
    _write(tmp_path, ".ignore", "a/ig.sh\n")
    _write(tmp_path, "a/.sccignore", "b/\n")
    _write(tmp_path, ".gitmodules", '[submodule "m"]\n\tpath = m\n\turl = x\n')
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    root = tmp_path.resolve()
    walked = scc_scan.walk(root, {".git"}, True)
    assert walked is not None
    read = {Path(f["Location"]).resolve() for block in walked for f in block["Files"]}
    block = scc_scan.unread(root, read, {".git"}, lambda path, rel: False)
    assert block is not None and block["languages"] == {"Shell": 1}  # m/sub.sh only
