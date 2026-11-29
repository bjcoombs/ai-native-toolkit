"""Which outside issue trackers a repository shows evidence of, and how many merged changes carry their keys (#1710).

``/assess`` reads backlog practice from the code host's issues only, so a team that plans
in Jira or Linear reads as having none. This collector answers, with no connector and no
network call of its own, "which outside tracker does this repository show evidence of,
and how much". Later parts of #1663 key on it: the instruction condition (#1711) matches
instruction files against ``trackers`` and the key families, and the connector read
(#1712, #1719) and filing (#1720) start from it. No condition reads it yet.

Tracker kinds (``trackers``), each a slug of the ``tracker`` kind in
``lib/agents/agent_building_vocab.py`` (``jira``, ``linear``) with the evidence kinds it
matched, sorted:

- ``sdk``: the ``agent_building`` block's ``issue_trackers`` that are tracker slugs (a
  client in a dependency manifest, or the tracker's REST endpoint in source); the Git-host
  issue trackers that block also lists are not outside trackers and are left out.
- ``config``: a git-tracked tracker config file or folder, ``CONFIG_PATHS`` (``.acli/``,
  ``.jira.yml``, ``.jira.d/``, ``.linear/`` and similar).
- ``ci``: a CI file (``.gitlab-ci.yml``, ``.github/workflows/*.yml``) with a step that calls
  the tracker, ``CI_PATTERNS``, comment lines left out (the Atlassian Jira actions, an Atlassian cloud host, the
  Jira REST path, the Linear API host).
- ``mcp``: an MCP server in ``.mcp.json``, ``.cursor/mcp.json`` or ``.vscode/mcp.json``
  named for the tracker (the whole word), whose ``url`` is the tracker's host, or whose
  ``command`` or ``args`` name a tracker MCP package, ``MCP_NAMES``; other argument text, such as
  a path, is not read.

All of it is committed configuration, the ``config_text`` evidence class.

Keys (``history`` and ``platform``, one ``KeyCounts`` each). A key is ``KEY_RE``: an
uppercase letter, one to nine more uppercase letters or digits, a hyphen and an integer
not starting with 0, with no letter or digit either side and no ``.<digit>`` or ``.X`` after
(so a version such as ``NODE-18.2`` or ``CHECKOUT-4.X`` is not a key). Subjects and titles are matched as written;
branch names are case-folded to upper first, since branches are usually lowercase. A family
in ``NOT_KEYS`` is never a key: standards (``UTF-8``, ``SHA-256``, ``ISO-8601``, ``RFC-``,
``CVE-``), licences, languages and the words branch names open with (``issue-17``,
``fix-3``). A family counts only when keys of it appear on at least ``MIN_FAMILY_CHANGES``
(2) changes, so a one-off token is not a tracker. ``changes_with_key`` is the changes
carrying a key of a counted family; ``families`` lists each counted family with its change
count, most first, at most ``MAX_FAMILIES``. Dependency-bot branches
(``BOT_BRANCH_PREFIXES``: ``dependabot/``, ``renovate/``) are not read for keys. Known limit: a
word and a number that recur in branch names (``fix/retry-2``, ``chore/retry-3``) read as a
family; a tracker kind found beside it is what tells a reader the family is a tracker's. Key shape alone cannot name the tracker (Jira
and Linear keys look alike), so a family's ``tracker`` is the one tracker kind found, and
``unattributed`` when none or more than one was.

- ``history`` (``git_history``, offline): the first-parent commits of HEAD in the history
  window (anchored at HEAD's committer time, as ``ai_usage`` and ``concurrency`` are): one per
  merged change on a squash or merge-commit branch, one per commit otherwise; at
  most ``HISTORY_CAP`` (``capped`` says the cap was reached). Each commit's subject is read,
  plus the branch a merge subject carries (GitHub ``Merge pull request #N from
  owner/<branch>``, GitLab ``Merge branch '<branch>'``, ``merge_branch``). A shallow clone
  reads not measured (``shallow_clone``), since its history is cut short; a repository with
  no commits reads ``no_commits``.
- ``platform`` (``platform``): the merged-change sample (``lib/hosting/merged_sample.py``),
  each change's title and head branch (GitHub ``title``, ``headRefName``; GitLab ``title``,
  ``source_branch``). The sample is network: without ``--platform``, offline, or with no
  remote it is unavailable, and both counts read null with its reason code (``network``,
  ``offline``, ``no_remote`` ...), never 0. ``tracker_evidence`` is in
  ``lib/run/signals.py`` ``PLATFORM_SCANS``, so ``--platform`` reads the sample for it.

Privacy: counts, tracker kinds, evidence kinds and key families only. No subject, title,
branch name or author is kept; each is read in memory and dropped. The families stay in
the run context, because #1711 matches instruction files on them, and counts-only and
fleet output drop them (``checks/core/tracker_evidence.toml`` privacy table). A sub-block's
``reason`` is a bare reason code. Outside a git checkout the block is ``available: false``
(``not_a_repo``). Shapes: ``lib/run_context_types_tracker.py``. Tests:
``tests/test_tracker_evidence.py``.
"""
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Protocol

from lib.agents.agent_building_vocab import PACKAGES
from lib.counts_only.reason_codes import reason_code
from lib.history.git_churn import tracked_files
from lib.history.history_window import anchored_since
from lib.run_context_types_tracker import KeyCounts, KeyFamily, KeySource, TrackerEvidenceBlock, TrackerKind

GIT_TIMEOUT_SECONDS = 60
HISTORY_CAP = 2000
MIN_FAMILY_CHANGES = 2
MAX_FAMILIES = 20
UNATTRIBUTED = "unattributed"

TRACKER_SLUGS: frozenset[str] = frozenset(slug for slug, kind in PACKAGES.values() if kind == "tracker")

KEY_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z][A-Z0-9]{1,9})-[1-9][0-9]*(?![A-Za-z0-9]|[.](?:[0-9]|X\b))")

# Dependency-bot branches name a package and its version line (renovate/actions-checkout-4.x),
# reused for every update, so their branch names are never read for keys.
BOT_BRANCH_PREFIXES = ("dependabot/", "renovate/")

# Families that are never tracker keys: standards and identifiers, licences, languages and
# runtimes, and the words a branch name opens with.
NOT_KEYS: frozenset[str] = frozenset({
    # standards, encodings, algorithms, advisories
    "UTF", "UCS", "SHA", "MD", "ISO", "RFC", "CVE", "CWE", "GHSA", "PEP", "JSR", "JEP", "KEP",
    "ECMA", "ES", "IEEE", "AES", "RSA", "HMAC", "TLS", "SSL", "HTTP", "IPV", "BASE", "SOC",
    "PCI", "WCAG", "CP", "WIN",
    # licences
    "GPL", "LGPL", "AGPL", "MPL", "BSD", "CC", "APACHE", "EPL",
    # languages and runtimes, as in python-3 or node-18
    "PYTHON", "PY", "NODE", "JAVA", "JDK", "JRE", "PHP", "RUBY", "NET", "IOS", "ANDROID",
    # branch-name words and host references
    "ISSUE", "ISSUES", "FIX", "FIXES", "BUG", "BUGFIX", "HOTFIX", "FEAT", "FEATURE", "CHORE",
    "DOC", "DOCS", "TEST", "TESTS", "REVERT", "BUMP", "PATCH", "RELEASE", "VERSION", "VER",
    "STEP", "PHASE", "PART", "WIP", "PR", "MR", "GH", "GL", "DEPENDABOT", "RENOVATE",
})

_MERGE_RES = (
    re.compile(r"^Merge pull request #\d+ from [^/\s]+/(\S+)"),
    re.compile(r"^Merge (?:remote-tracking )?branch '([^']+)'"),
)

# Committed tracker configuration: (tracker slug, a path, or a folder ending "/").
CONFIG_PATHS: tuple[tuple[str, str], ...] = (
    ("jira", ".acli/"), ("jira", ".jira.yml"), ("jira", ".jira.yaml"), ("jira", ".jira.d/"),
    ("jira", ".jira/"), ("jira", ".jira-cli.yml"),
    ("linear", ".linear/"), ("linear", ".linear.toml"), ("linear", ".linear.json"),
    ("linear", ".linear.yml"),
)

# A CI step that calls a tracker. ``[.]`` keeps the module from matching its own source.
CI_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("jira", re.compile(r"\batlassian/gajira-[\w-]+")),
    ("jira", re.compile(r"\b[\w-]+[.]atlassian[.]net\b")),
    ("jira", re.compile(r"/rest/api/(?:2|3|latest)/")),
    ("jira", re.compile(r"\bjira\s+(?:issue|transition|workflow)\b")),
    ("linear", re.compile(r"\bapi[.]linear[.]app\b")),
)

# An MCP server for a tracker: (slug, its server name, its url host, a package in command or
# args). The name is matched as a whole word; ``linear`` is a common word, so a path in args such
# as /data/linear-models is never read, only a tracker package or the tracker's own host.
MCP_NAMES: tuple[tuple[str, re.Pattern[str], re.Pattern[str], re.Pattern[str]], ...] = (
    ("jira", re.compile(r"(?<![a-z])(?:jira|atlassian)(?![a-z])"),
     re.compile(r"(?:^|[/.@])(?:[\w-]+[.])?atlassian[.](?:com|net)\b"),
     re.compile(r"(?:^|[\s\"'/@])(?:@atlassian/[\w.-]+|mcp-atlassian|atlassian-mcp[\w.-]*|mcp-jira|jira-mcp[\w.-]*)")),
    ("linear", re.compile(r"(?<![a-z])linear(?![a-z])"),
     re.compile(r"(?:^|[/.@])(?:[\w-]+[.])?linear[.]app\b"),
     re.compile(r"(?:^|[\s\"'/@])(?:@linear/[\w.-]+|mcp-linear|linear-mcp[\w.-]*)")),
)
_MCP_FILES = frozenset({".mcp.json", ".cursor/mcp.json", ".vscode/mcp.json"})
_GITLAB_CI = ".gitlab-ci.yml"
_WORKFLOWS = ".github/workflows/"
MAX_FILE_BYTES = 512_000

NOT_A_REPO = "not_a_repo: not a git checkout, or git failed, so neither history nor files were read"


class Sample(Protocol):
    """The ``MergedSample`` fields read here. Typed structurally, so this module never imports
    the platform clients and stays an offline scan (``tests/test_signals.py``)."""

    @property
    def provider(self) -> str: ...

    @property
    def changes(self) -> tuple[dict[str, Any], ...]: ...


class _GitFailed(Exception):
    """A git read that failed; the message is a reason code."""


def _git(repo_root: Path, *args: str) -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(repo_root), "-c", "log.showSignature=false", *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True,
            timeout=GIT_TIMEOUT_SECONDS,
        ).stdout
    except FileNotFoundError as e:
        raise _GitFailed("no_git") from e
    except subprocess.TimeoutExpired as e:
        raise _GitFailed("git_timeout") from e
    except subprocess.CalledProcessError as e:
        raise _GitFailed("not_a_repo") from e


def merge_branch(subject: str) -> str | None:
    """The branch a GitHub or GitLab merge subject names, or None for any other subject."""
    for pattern in _MERGE_RES:
        if (m := pattern.match(subject)) is not None:
            return m.group(1)
    return None


def _families(text: str) -> set[str]:
    return {m.group(1) for m in KEY_RE.finditer(text) if m.group(1) not in NOT_KEYS}


def change_keys(subject: str | None, branch: str | None) -> set[str]:
    """The key families on one change: its subject or title as written, its branch case-folded."""
    found = _families(subject) if subject else set()
    if not branch or branch.lower().startswith(BOT_BRANCH_PREFIXES):
        return found
    return found | _families(branch.upper())


def count_keys(changes: Iterable[set[str]], tracker: str) -> tuple[int, list[KeyFamily]]:
    """``(changes_with_key, families)`` over each change's key families (module docstring)."""
    keyed = list(changes)
    per_family = Counter(f for keys in keyed for f in keys)
    counted = {f for f, n in per_family.items() if n >= MIN_FAMILY_CHANGES}
    with_key = sum(1 for keys in keyed if keys & counted)
    ranked = sorted(counted, key=lambda f: (-per_family[f], f))[:MAX_FAMILIES]
    return with_key, [{"family": f, "changes": per_family[f], "tracker": tracker} for f in ranked]


def _unread(source: KeySource, code: str) -> KeyCounts:
    return {"source": source, "changes_read": None, "changes_with_key": None, "capped": False,
            "families": [], "reason": code}


def _counts(source: KeySource, changes: list[set[str]], capped: bool, tracker: str) -> KeyCounts:
    with_key, families = count_keys(changes, tracker)
    return {"source": source, "changes_read": len(changes), "changes_with_key": with_key,
            "capped": capped, "families": families}


def history_keys(repo_root: Path, history_window: str | None, tracker: str) -> KeyCounts:
    """The ``history`` counts: first-parent subjects of HEAD in the window (module docstring)."""
    try:
        anchor = _git(repo_root, "log", "-1", "--format=%ct", "HEAD").strip()
    except _GitFailed as e:
        # The checkout's files were listed, so a refused first read is a repository with no commits.
        return _unread("git_history", "no_commits" if str(e) == "not_a_repo" else str(e))
    try:
        since = anchored_since(history_window, int(anchor)) if anchor.isdigit() else None
        shallow = _git(repo_root, "rev-parse", "--is-shallow-repository").strip()
        if shallow != "false":
            return _unread("git_history", "shallow_clone" if shallow == "true" else "shallow_unknown")
        bound = [f"--since={since}"] if since else []
        out = _git(repo_root, "log", "HEAD", "--first-parent", "--format=%x1e%s",
                   f"-n{HISTORY_CAP + 1}", *bound)
    except _GitFailed as e:
        return _unread("git_history", str(e))
    subjects = [s.strip() for s in out.split("\x1e")[1:]]
    capped = len(subjects) > HISTORY_CAP
    keys = [change_keys(s, merge_branch(s)) for s in subjects[:HISTORY_CAP]]
    return _counts("git_history", keys, capped, tracker)


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def platform_keys(sample: Sample | Mapping[str, Any], tracker: str) -> KeyCounts:
    """The ``platform`` counts over the merged sample, or null counts with its reason code
    when the registry passed an unavailable block instead."""
    if isinstance(sample, Mapping):
        return _unread("platform", reason_code(sample.get("reason")))
    branch_field = "headRefName" if sample.provider == "github" else "source_branch"
    keys = [change_keys(_text(c.get("title")), _text(c.get(branch_field))) for c in sample.changes]
    return _counts("platform", keys, False, tracker)


def _read(path: Path) -> str | None:
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _mcp_trackers(text: str) -> set[str]:
    try:
        doc = json.loads(text)
    except ValueError:
        return set()
    servers: dict[str, Any] = {}
    if isinstance(doc, dict):
        for key in ("mcpServers", "servers"):
            if isinstance(doc.get(key), dict):
                servers.update(doc[key])
    found: set[str] = set()
    for name, settings in servers.items():
        url, packages = "", ""
        if isinstance(settings, dict):
            url = str(settings.get("url") or "").lower()
            args = settings.get("args")
            words = [settings.get("command"), *(args if isinstance(args, list) else [])]
            packages = " ".join(w for w in words if isinstance(w, str)).lower()
        found |= {slug for slug, named, host, package in MCP_NAMES
                  if named.search(str(name).lower()) or host.search(url) or package.search(packages)}
    return found


def _uncommented(text: str) -> str:
    """CI text without its YAML comment lines, so a commented-out step is not a tracker call."""
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


def _is_ci_file(rel: str) -> bool:
    return rel == _GITLAB_CI or (rel.startswith(_WORKFLOWS) and rel.endswith((".yml", ".yaml"))
                                 and rel.count("/") == 2)


def _config_slug(rel: str) -> str | None:
    for slug, path in CONFIG_PATHS:
        if rel == path or (path.endswith("/") and rel.startswith(path)):
            return slug
    return None


def tracker_kinds(repo_root: Path, agent_building: Mapping[str, Any]) -> list[TrackerKind]:
    """The ``trackers`` list: each outside tracker kind with its sorted evidence kinds."""
    evidence: dict[str, set[str]] = {}

    def add(slug: str, kind: str) -> None:
        evidence.setdefault(slug, set()).add(kind)

    if agent_building.get("available"):
        for slug in agent_building.get("issue_trackers") or ():
            if slug in TRACKER_SLUGS:
                add(slug, "sdk")
    root = repo_root.resolve()
    for path in sorted(tracked_files(root) or ()):
        try:
            rel = path.relative_to(root).as_posix()
        except ValueError:
            continue
        if (slug := _config_slug(rel)) is not None and not path.is_symlink():
            add(slug, "config")
        if _is_ci_file(rel) and (raw := _read(path)) is not None:
            steps = _uncommented(raw)
            for slug, pattern in CI_PATTERNS:
                if pattern.search(steps):
                    add(slug, "ci")
        if rel in _MCP_FILES and (mcp := _read(path)) is not None:
            for slug in _mcp_trackers(mcp):
                add(slug, "mcp")
    return [{"kind": slug, "evidence": sorted(kinds)} for slug, kinds in sorted(evidence.items())]


def scan_tracker_evidence(repo_root: Path, history_window: str | None,
                          agent_building: Mapping[str, Any],
                          sample: Sample | Mapping[str, Any]) -> TrackerEvidenceBlock:
    """The run-context ``tracker_evidence`` block (module docstring)."""
    if tracked_files(repo_root.resolve()) is None:
        return {"available": False, "trackers": [], "history": _unread("git_history", "not_a_repo"),
                "platform": platform_keys(sample, UNATTRIBUTED), "reason": NOT_A_REPO}
    trackers = tracker_kinds(repo_root, agent_building)
    tracker = trackers[0]["kind"] if len(trackers) == 1 else UNATTRIBUTED
    return {"available": True, "trackers": trackers,
            "history": history_keys(repo_root, history_window, tracker),
            "platform": platform_keys(sample, tracker)}
