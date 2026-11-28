"""The change-management evidence export: a period's merged changes, the controls and a manifest (#1669).

``scripts/assess_evidence.py <repo> --period A..B --out DIR`` writes three files to ``DIR``
(never inside the target), the population for the auditor to sample:

- ``changes.jsonl``: one row per change in the census (``lib/hosting/merged_census.py``), the
  change's commit SHAs and boolean flags only (``ROW_FIELDS``). ``head_sha`` is the commit
  the change was reviewed at; ``merge_sha`` the commit it landed as (GitHub ``mergeCommit``;
  GitLab ``merge_commit_sha``, else ``squash_commit_sha``). The flags come from
  ``approval_integrity.change_flags`` (#1664), the rules the census counts sum, so the rows add
  up to the ``change_census`` counts; ``linked_issue`` is the census's closing-reference flag.
  None is undecided, never false. A row is ``json.dumps`` with sorted keys and no spaces, and
  rows are sorted by ``(merge_sha, head_sha)``: no field depends on the period, so two
  overlapping periods give byte-identical rows for the changes they share.
- ``controls.json``: the ``change_controls`` (#1665) and ``deploy_controls`` (#1666) blocks,
  read as the run reads them; an unavailable block keeps only its reason code.
- ``manifest.json``: the source system (provider, host, repository, API), the generation
  method (toolkit version and commit, the maturity model and its version), the parameters
  (period, branches, production environments, a SHA-256 digest of the merged ``[identities]``
  section), the queries as issued, ``generated_by`` (the script, never a person) and
  ``generated_at``, the completeness result, the known limitations (every refused or
  unreported read, tier limit and undecided row field, by reason code), and a SHA-256 of each
  data file written.

No login or name (maintainer's decision on #1660, 2026-11-28; ``references/identities.md``).
Logins, titles, bodies and issue numbers are read in memory to decide the flags and are never
written; an auditor re-performs a row from its SHA. The repository's own path is the source
system an auditor queries, not an account that acted on a change. Replay (#1660 question 2):
each response is projected to the fields the rows use, and ``queries`` records how each was read.

Completeness fails closed. An incomplete or unavailable census writes ``manifest.json`` (and
``controls.json``) with ``population_complete`` false and the reason code, and no
``changes.jsonl``: one left by an earlier export in the same directory is removed, so a
population with a gap never sits beside the manifest. The manifest holds counts and codes, no
percentage. The run context and counts-only output carry none of the export's text: the
census block holds counts only. Tests: ``tests/test_assess_evidence.py``.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, TypedDict

from lib.fleet_config import FleetConfig, identities_section, repo_fleet_config
from lib.history.ai_usage import matcher_from_config
from lib.hosting.approval_integrity import (ChangeFlags, change_flags, github_change, github_party,
                                            gitlab_change, gitlab_party)
from lib.hosting.change_controls import FIELDS as BRANCH_FIELDS
from lib.hosting.change_controls import configured_branches, scan_change_controls
from lib.hosting.deploy_controls import production_names, scan_deploy_controls
from lib.hosting.gh_cli import GhUnavailable, git_remote_url, parse_github_remote
from lib.hosting.gitlab_cli import open_gitlab
from lib.hosting.gitlab_notes import classifier_from_config
from lib.hosting.merged_census import (CENSUS_CALL_CEILING, CENSUS_FIELDS, GITLAB_PER_PAGE,
                                       LIST_LIMIT, MergedCensus, Period, merged_census)
from lib.hosting.merged_sample import MAX_LOGIN_PROBES, PAGE_SIZE

POPULATION_WORDS = "population for the auditor to sample"
GENERATED_BY = "skills/assess/scripts/assess_evidence.py"
CHANGES, CONTROLS, MANIFEST = "changes.jsonl", "controls.json", "manifest.json"
EXPORT_FILES = (CHANGES, CONTROLS, MANIFEST)
FLAG_FIELDS = ("independent_approval", "self_approved", "bot_only_approval", "stale_approval",
               "approved_after_merge", "merged_by_author", "self_merged_unapproved",
               "bot_authored", "linked_issue")
ROW_FIELDS = ("head_sha", "merge_sha", *FLAG_FIELDS)
DEPLOY_COUNTS = ("unreviewed_count", "self_review_allowed_count")
_SHA = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")


class ChangeRow(ChangeFlags):
    """One ``changes.jsonl`` row: SHAs and flags only (see the module docstring)."""

    head_sha: str | None
    merge_sha: str | None
    linked_issue: bool | None


class GenerationMethod(TypedDict):
    """What made the export; the command line fills it."""

    toolkit_version: str
    toolkit_commit: str | None
    model: str
    model_version: str | None


class SourceSystem(TypedDict):
    provider: Literal["github", "gitlab"] | None
    host: str | None
    repository: str | None
    api: str


class Environments(TypedDict):
    names: list[str]
    configured: bool


class Parameters(TypedDict):
    period_start: str
    period_end: str
    branches: list[str]
    environments: Environments
    identities_digest: str


class Completeness(TypedDict):
    population_complete: bool
    incomplete_reason: str | None
    change_count: int | None
    census_calls: int | None
    census_call_ceiling: int


class Limitation(TypedDict, total=False):
    source: str
    reason: str
    rows: int


class FileDigest(TypedDict, total=False):
    sha256: str
    rows: int


class Manifest(TypedDict):
    """``manifest.json`` (see the module docstring)."""

    describes: str
    source_system: SourceSystem
    generation_method: GenerationMethod
    parameters: Parameters
    queries: list[str]
    generated_by: str
    generated_at: str
    completeness: Completeness
    known_limitations: list[Limitation]
    row_fields: list[str]
    files: dict[str, FileDigest]


def reason_code(reason: Any) -> str:
    """The code before a reason's first colon, or ``unavailable``: prose never reaches the export."""
    code = str(reason or "").partition(":")[0].strip()
    return code if _CODE.fullmatch(code) else "unavailable"


def _sha(value: Any) -> str | None:
    if isinstance(value, dict):
        value = value.get("oid")
    return value if isinstance(value, str) and _SHA.match(value) else None


def change_rows(census: MergedCensus, fleet_config: FleetConfig | None) -> list[ChangeRow]:
    """The census's rows, sorted (see the module docstring)."""
    rows: list[ChangeRow] = []
    if census.provider == "gitlab":
        gl_party = gitlab_party(classifier_from_config(fleet_config))
        for mr, approvals, linked in zip(census.changes, census.approvals, census.linked):
            flags = change_flags(gitlab_change(mr, approvals, gl_party), stale_readable=False)
            merge = _sha(mr.get("merge_commit_sha")) or _sha(mr.get("squash_commit_sha"))
            rows.append({**flags, "head_sha": _sha(mr.get("sha")), "merge_sha": merge,
                         "linked_issue": linked})
    else:
        gh_party = github_party(census.bots, matcher_from_config(fleet_config))
        for pr, linked in zip(census.changes, census.linked):
            flags = change_flags(github_change(pr, gh_party))
            rows.append({**flags, "head_sha": _sha(pr.get("headRefOid")),
                         "merge_sha": _sha(pr.get("mergeCommit")), "linked_issue": linked})
    rows.sort(key=lambda r: (r["merge_sha"] or "", r["head_sha"] or ""))
    return rows


def _line(row: ChangeRow) -> str:
    return json.dumps({k: row[k] for k in ROW_FIELDS}, sort_keys=True,  # type: ignore[literal-required]
                      separators=(",", ":"))


def _source(repo_root: Path, census: Any) -> SourceSystem:
    provider = census.provider if isinstance(census, MergedCensus) else None
    try:
        project = open_gitlab(repo_root) if provider in (None, "gitlab") else None
    except GhUnavailable:
        project = None
    if project is not None:
        return {"provider": "gitlab", "host": project.host, "repository": project.path,
                "api": "GitLab REST API v4 through glab api"}
    url = git_remote_url(repo_root)
    repo = parse_github_remote(url) if url else None
    return {"provider": "github" if repo else provider, "host": "github.com" if repo else None,
            "repository": repo.slug if repo else None,
            "api": "GitHub GraphQL API through gh pr list; GitHub REST API through gh api"}


def _queries(source: SourceSystem, period: Period) -> list[str]:
    where = source["repository"] or "<repository>"
    if source["provider"] == "gitlab":
        p = "projects/<project>"
        return [
            f"glab api {p}/merge_requests?state=merged&updated_after={period.start}T00:00:00Z"
            f"&created_before=<day after {period.end}>T00:00:00Z&order_by=created_at&sort=desc"
            f"&per_page={GITLAB_PER_PAGE}&page=<n>, kept where merged_at is in the period",
            f"glab api {p}/merge_requests/<iid>/approvals",
            f"glab api {p}/merge_requests/<iid>/closes_issues?per_page=1",
            f"glab api {p}/protected_branches, {p}/approval_rules, {p}/approvals",
            f"glab api {p}/environments, {p}/protected_environments",
        ]
    return [
        f"gh pr list --repo {where} --state merged --search merged:{period.label} --limit "
        f"{LIST_LIMIT} --json mergedAt, a full listing split into two date spans and listed again",
        f"gh pr list --repo {where} --state merged --search merged:<oldest>..<newest> --json "
        f"{CENSUS_FIELDS}, one page per {PAGE_SIZE} merge times",
        f"gh api users/<account>[bot], at most {MAX_LOGIN_PROBES} probes, for whether an account is a bot",
        f"gh api repos/{where}/rules/branches/<branch>, repos/{where}/branches/<branch>/protection, "
        f"repos/{where}/rulesets/<id>",
        f"gh api repos/{where}/environments",
    ]


def _controls(block: Any) -> Any:
    if isinstance(block, dict) and block.get("available") is False:
        return {"available": False, "reason": reason_code(block.get("reason"))}
    return block


def _limitations(census: Any, rows: list[ChangeRow] | None, change: Any,
                 deploy: Any) -> list[Limitation]:
    out: list[Limitation] = []
    if not isinstance(census, MergedCensus):
        out.append({"source": "change_census", "reason": reason_code(census.get("reason"))})
    elif not census.complete:
        out.append({"source": "change_census", "reason": census.reason or "unavailable"})
    for name, block in (("change_controls", change), ("deploy_controls", deploy)):
        if block.get("available") is False:
            out.append({"source": name, "reason": block["reason"]})
    for branch in change.get("branches", []):
        for f in BRANCH_FIELDS:
            if branch.get(f) is None:
                out.append({"source": f"change_controls.branches[{branch.get('name')}].{f}",
                            "reason": reason_code(branch.get(f"{f}_reason"))})
    if deploy.get("available") is not False:
        for f in DEPLOY_COUNTS:
            if deploy.get(f) is None:
                out.append({"source": f"deploy_controls.{f}",
                            "reason": reason_code(deploy.get(f"{f}_reason"))})
    gitlab = isinstance(census, MergedCensus) and census.provider == "gitlab"
    for f in ROW_FIELDS:
        unknown = sum(row[f] is None for row in rows or [])  # type: ignore[literal-required]
        if unknown:
            why = "not_supported" if gitlab and f == "stale_approval" else "undecided"
            out.append({"source": f"{CHANGES}.{f}", "reason": why, "rows": unknown})
    return out


def _write(path: Path, text: str) -> str:
    """Write through a temp file and ``os.replace``; returns the SHA-256 of ``text``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = text.encode("utf-8")
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return hashlib.sha256(data).hexdigest()


def _digest(config: FleetConfig) -> str:
    text = json.dumps(identities_section(config), sort_keys=True, default=str)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def export_evidence(repo_root: Path, period: Period, out_dir: Path, *,
                    generation: GenerationMethod, fleet_config: FleetConfig | None = None,
                    now: datetime | None = None) -> Manifest:
    """Read the census and the controls, write the three files to ``out_dir`` and return the
    manifest. The caller refuses an ``out_dir`` inside ``repo_root``."""
    config = repo_fleet_config(repo_root, fleet_config)
    census = merged_census(repo_root, period)
    change = scan_change_controls(repo_root)
    deploy = scan_deploy_controls(repo_root)
    complete = isinstance(census, MergedCensus) and census.complete
    rows = change_rows(census, config) if isinstance(census, MergedCensus) and complete else None
    files: dict[str, FileDigest] = {}
    if rows is not None:
        files[CHANGES] = {"sha256": _write(out_dir / CHANGES, "".join(_line(r) + "\n" for r in rows)),
                          "rows": len(rows)}
    else:
        (out_dir / CHANGES).unlink(missing_ok=True)
    controls = {"change_controls": _controls(change), "deploy_controls": _controls(deploy)}
    files[CONTROLS] = {"sha256": _write(out_dir / CONTROLS,
                                        json.dumps(controls, indent=2, sort_keys=True) + "\n")}
    source = _source(repo_root, census)
    names, configured = production_names(repo_root)
    branches = [b["name"] for b in change.get("branches", []) if isinstance(b.get("name"), str)]
    incomplete = None if complete else (
        (census.reason or "unavailable") if isinstance(census, MergedCensus)
        else reason_code(census.get("reason")))
    stamp = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    manifest: Manifest = {
        "describes": POPULATION_WORDS,
        "source_system": source,
        "generation_method": generation,
        "parameters": {"period_start": period.start.isoformat(), "period_end": period.end.isoformat(),
                       "branches": branches or configured_branches(repo_root),
                       "environments": {"names": sorted(names), "configured": configured},
                       "identities_digest": _digest(config)},
        "queries": _queries(source, period),
        "generated_by": GENERATED_BY,
        "generated_at": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "completeness": {"population_complete": complete, "incomplete_reason": incomplete,
                         "change_count": len(rows) if rows is not None else None,
                         "census_calls": census.calls if isinstance(census, MergedCensus) else None,
                         "census_call_ceiling": CENSUS_CALL_CEILING},
        "known_limitations": _limitations(census, rows, _controls(change), _controls(deploy)),
        "row_fields": list(ROW_FIELDS),
        "files": files,
    }
    _write(out_dir / MANIFEST, json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest
