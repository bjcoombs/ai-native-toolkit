"""The branch settings an auditor tests, per branch, read through gh or glab (#1665).

A change-management control is only as strong as the branch settings that enforce it: whether
a change must arrive through a reviewed pull or merge request, how many approvals it needs,
whether the last pusher may approve, whether status checks gate the merge, and who may skip
all of it. None of that is in the commit, so this is a network scan (``network = true``,
``platform_pass = true``); a headless run without ``--platform`` reports the ``network`` reason.

Branches. The default branch, then each name in ``[change_controls] branches`` of
``.assess/config.toml`` (exact names, in order, the default and blanks skipped; an empty or
malformed list reads the default branch only). ``configured`` says whether the list named
any. The same section's ``environments`` key belongs to ``deploy_controls``.

GitHub. ``repos/<slug>`` gives the default branch. Per branch, the effective rules
(``repos/<slug>/rules/branches/<b>``, read access, inherited rulesets included; the read
``review_reality`` makes, ``review_reality.read_branch_rules``) and classic protection
(``repos/<slug>/branches/<b>/protection``; a 404 "Branch not protected" is a clean
unprotected, and so is the 404 "Not Found" a caller without admin access gets when
``repos/<slug>/branches/<b>`` reports ``protection.enabled`` false,
``config_drift.no_classic_protection``). GitHub enforces both, so a flag is true when
either source sets it, false when both were read and neither does, and null when neither says
true and one was refused. A count needs both sources: ``required_approvals`` is the larger of
the two ``required_approving_review_count`` values (``review_reality.approval_count``) and
``required_status_checks`` the distinct check contexts of both. The rules are read ``PAGE``
(100) a page until a short page, at most ``MAX_PAGES`` (10); a list still full after them is
the ``truncated`` unavailable block. ``enforce_admins`` is classic protection's flag; with no
classic protection it is true when a ruleset applies (a ruleset binds administrators unless
they are bypass actors) and false when nothing does; classic protection that exempts
administrators while a ruleset also applies reads null with ``mixed_sources``, since the ruleset
still binds them. ``bypass_actor_count`` adds each applying ruleset's
``bypass_actors`` (``repos/<slug>/rulesets/<id>``, ``config_drift.read_ruleset``, read once per
ruleset however many branches it covers) to classic protection's
``bypass_pull_request_allowances`` users, teams and apps. GitHub returns ``bypass_actors`` only
to a caller with write access to the ruleset, so a ruleset without the field makes the count
null (``not_reported``); ``bypass_defined`` is true when any read source names an actor, or
classic protection exempts administrators (``enforce_admins`` off) while no ruleset applies,
else null when one was not read or (``mixed_sources``) when classic protection exempts
administrators and a ruleset also applies, else false.

GitLab. ``projects/<id>`` gives the default branch and namespace. Per branch, the merged
protected-branch rules (``gitlab_cli.branch_protection`` over one ``protected_branches`` read):
``pr_required`` when no role may push (every role grant is "No one"), ``bypass_actor_count``
the push grants naming a user, group or deploy key, ``force_push_blocked`` when
``allow_force_push`` is false, and ``deletion_blocked`` when the branch is protected (only a
Maintainer can delete it, and not by a push). ``required_status_checks`` and
``enforce_admins`` have no GitLab counterpart read here: null with ``not_supported``. The
approval fields come from ``projects/<id>/approval_rules`` (the largest ``approvals_required``
of the rules covering the branch, ``review_reality.rule_covers``; report-approver rules
skipped; read ``PAGE`` a page, and a list still full after ``MAX_PAGES`` makes
``required_approvals`` null with ``truncated``) and ``projects/<id>/approvals``
(``reset_approvals_on_push`` for stale approvals). ``last_push_approval`` is null with
``not_equivalent`` on GitLab (``tier_not_enforceable`` on Free): its nearest setting, ``merge_requests_disable_committers_approval``,
bars commit authors and committers, but a person who pushes someone else's commits may still
approve, so it is not last-push approval and is never read as one. On GitLab Free approvals
cannot block a merge: when ``namespaces/<path>`` reports ``plan`` ``free`` the approval reads
are skipped and the three approval fields are null with ``tier_not_enforceable``, which a profile reads
as not applicable (#1660 question 6). A plan the namespace read does not report, or a refused
namespace read, reads the approval rules as usual.

Degraded reads. A refused read (``no_access``: HTTP 403, a missing scope; ``not_found``: 404)
makes the fields it decides null with that code, never false; GitHub's paid-plan refusal
("Upgrade to GitHub Pro") reads ``plan_gated``. An unreported setting reads ``not_reported``.
Any other failure (rate limit, timeout, bad JSON), a refused repository read, no remote and no
sign-in give the ``gh_cli.unavailable`` block.

Block (``change_controls`` in run-context.json)::

    {"available": True, "provider": "github" | "gitlab", "configured": bool,
     "branches": [{"name": str, "default": bool,
                   "<field>": bool | int | None, "<field>_reason": str,  # reason only when null
                   ...}]}  # one entry per branch, the default first

Fields: ``pr_required``, ``required_approvals`` (int), ``last_push_approval``,
``dismiss_stale_reviews``, ``required_status_checks`` (int), ``force_push_blocked``,
``deletion_blocked``, ``enforce_admins``, ``bypass_defined``, ``bypass_actor_count`` (int),
``code_owner_review``, ``code_owners_present``.

Code owners (#1750). ``code_owner_review`` is the rules' ``require_code_owner_review`` or classic
protection's ``require_code_owner_reviews``, combined as the other flags are.
``code_owners_present`` says whether a CODEOWNERS file on the branch names an owner
(``ownership_parser.names_an_owner``), at any of ``ownership_parser.CODEOWNERS_LOCATIONS``. The
default branch reads the checkout when ``git branch --show-current`` names it; any other branch,
or a checkout on another branch, reads ``repos/<slug>/contents/<path>?ref=<b>`` uncached (the
file names logins), where a 404 or an entry that is not a file is no file there, a 404 "No
commit found" is ``not_found``, a refusal its code, any other failure its own code (a timeout or
rate limit nulls this field alone, never the block), and a file the read does not return as
base64 text ``not_reported``. Any file naming an owner counts, though GitHub reads only the
first it finds: a miss, never an invented finding. The field is read whatever
``code_owner_review`` says, so an auditor sees the file with or without the setting. With review required and no owner named,
GitHub has no one to ask, so the rule requires nothing; ``lib/report/change_controls_report.py``
reports that. GitLab reads both null with ``not_supported``.
Counts, flags and reason codes: no login, team or app reaches the block, and counts-only output
drops the branch ``name``. No maturity-model row reads it yet.
Tests: ``tests/test_change_controls.py``.
"""
from __future__ import annotations

import base64
import binascii
import subprocess
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, Literal, TypedDict, cast
from urllib.parse import quote

from lib.assess_config import load_config
from lib.docs.ownership_parser import CODEOWNERS_LOCATIONS, names_an_owner
from lib.hosting.config_drift import no_classic_protection, read_ruleset
from lib.hosting.gh_cli import GhUnavailable, gh_api, gh_json, open_github, unavailable
from lib.hosting.gitlab_cli import (GitlabProject, branch_protection, glab_api, open_gitlab,
                                    protected_branches)
from lib.hosting.review_reality import approval_count, read_branch_rules, rule_covers

FIELDS = ("pr_required", "required_approvals", "last_push_approval", "dismiss_stale_reviews",
          "required_status_checks", "force_push_blocked", "deletion_blocked", "enforce_admins",
          "bypass_defined", "bypass_actor_count", "code_owner_review", "code_owners_present")
APPROVAL_FIELDS = ("required_approvals", "last_push_approval", "dismiss_stale_reviews")
# The refusals a token, scope or plan gives (HTTP 403, 404); any other failure is the block's.
REFUSED = frozenset({"no_access", "not_found"})
NOT_REPORTED = "not_reported"
NOT_SUPPORTED = "not_supported"
PLAN_GATED = "plan_gated"
MIXED_SOURCES = "mixed_sources"
TRUNCATED = "truncated"
NOT_EQUIVALENT = "not_equivalent"
TIER_NOT_ENFORCEABLE = "tier_not_enforceable"
_GRANTEES = ("user_id", "group_id", "deploy_key_id")
PAGE = 100
MAX_PAGES = 10

# A setting as read: (value, "") or (None, reason code).
Reading = tuple[Any, str]


class ChangeControlsBranch(TypedDict, total=False):
    """One branch of ``change_controls.branches`` (see the module doc)."""

    name: str
    default: bool
    pr_required: bool | None
    pr_required_reason: str
    required_approvals: int | None
    required_approvals_reason: str
    last_push_approval: bool | None
    last_push_approval_reason: str
    dismiss_stale_reviews: bool | None
    dismiss_stale_reviews_reason: str
    required_status_checks: int | None
    required_status_checks_reason: str
    force_push_blocked: bool | None
    force_push_blocked_reason: str
    deletion_blocked: bool | None
    deletion_blocked_reason: str
    enforce_admins: bool | None
    enforce_admins_reason: str
    bypass_defined: bool | None
    bypass_defined_reason: str
    bypass_actor_count: int | None
    bypass_actor_count_reason: str
    code_owner_review: bool | None
    code_owner_review_reason: str
    code_owners_present: bool | None
    code_owners_present_reason: str


class ChangeControlsBlock(TypedDict, total=False):
    """``run-context.json`` ``change_controls`` (see the module doc)."""

    available: bool
    reason: str
    provider: Literal["github", "gitlab"]
    configured: bool
    branches: list[ChangeControlsBranch]


def configured_branches(repo_root: Path) -> list[str]:
    """``[change_controls] branches``: the non-blank names, in order, each once."""
    section = load_config(repo_root).get("change_controls")
    raw = section.get("branches") if isinstance(section, dict) else None
    names = [n.strip() for n in raw if isinstance(n, str) and n.strip()] if isinstance(raw, list) else []
    return list(dict.fromkeys(names))


def _refusal(error: GhUnavailable) -> str:
    """The reason code of a refused read; re-raises any other failure."""
    code = error.reason.partition(":")[0].strip()
    if code not in REFUSED:
        raise error
    return PLAN_GATED if "upgrade to github" in error.reason.lower() else code


def _any_of(readings: Iterable[Reading]) -> Reading:
    """True when any reading is True, else null when one was not read, else False."""
    listed = list(readings)
    if any(v is True for v, _ in listed):
        return True, ""
    unread = next((r for v, r in listed if v is None), None)
    return (None, unread) if unread is not None else (False, "")


def _known(readings: Iterable[Reading], combine: Callable[[list[Any]], Any]) -> Reading:
    """``combine`` of every value, or null with the first unread reason."""
    listed = list(readings)
    unread = next((r for v, r in listed if v is None), None)
    return (None, unread) if unread is not None else (combine([v for v, _ in listed]), "")


def _entry(name: str, default: bool, readings: dict[str, Reading]) -> ChangeControlsBranch:
    out: dict[str, Any] = {"name": name, "default": default}
    for field in FIELDS:
        value, reason = readings[field]
        out[field] = value
        if value is None:
            out[f"{field}_reason"] = reason
    return cast(ChangeControlsBranch, out)


def _branches(default: str, configured: list[str]) -> list[str]:
    return [default, *(b for b in configured if b != default)]


# --- GitHub ------------------------------------------------------------------------------


def _enabled(setting: Any) -> bool:
    return isinstance(setting, dict) and setting.get("enabled") is True


def _contexts(items: Any, key: str | None = None) -> set[str]:
    values = [i.get(key) if key and isinstance(i, dict) else i
              for i in (items if isinstance(items, list) else [])]
    return {v for v in values if isinstance(v, str)}


def _from_rules(rules: list[dict[str, Any]]) -> dict[str, Any]:
    """The settings the effective branch rules make."""
    def of(kind: str) -> list[dict[str, Any]]:
        return [r for r in rules if r.get("type") == kind]

    def params(rule: dict[str, Any]) -> dict[str, Any]:
        got = rule.get("parameters")
        return got if isinstance(got, dict) else {}
    pulls = [params(r) for r in of("pull_request")]
    return {
        "pr": bool(pulls), "approvals": max((approval_count(p) for p in pulls), default=0),
        "last_push": any(p.get("require_last_push_approval") is True for p in pulls),
        "stale": any(p.get("dismiss_stale_reviews_on_push") is True for p in pulls),
        "code_owner": any(p.get("require_code_owner_review") is True for p in pulls),
        "checks": set().union(*(_contexts(params(r).get("required_status_checks"), "context")
                                for r in of("required_status_checks"))),
        "force": bool(of("non_fast_forward")), "deletion": bool(of("deletion"))}


def _from_protection(prot: dict[str, Any]) -> dict[str, Any]:
    """The settings classic protection makes; ``{}`` is an unprotected branch."""
    rpr = prot.get("required_pull_request_reviews")
    reviews = rpr if isinstance(rpr, dict) else {}
    checks = prot.get("required_status_checks")
    checks = checks if isinstance(checks, dict) else {}
    allow = reviews.get("bypass_pull_request_allowances")
    allow = allow if isinstance(allow, dict) else {}
    return {
        "pr": isinstance(rpr, dict), "approvals": approval_count(reviews),
        "last_push": reviews.get("require_last_push_approval") is True,
        "stale": reviews.get("dismiss_stale_reviews") is True,
        "code_owner": reviews.get("require_code_owner_reviews") is True,
        "checks": _contexts(checks.get("contexts")) | _contexts(checks.get("checks"), "context"),
        "force": bool(prot) and not _enabled(prot.get("allow_force_pushes")),
        "deletion": bool(prot) and not _enabled(prot.get("allow_deletions")),
        "admins": _enabled(prot.get("enforce_admins")),
        "bypass": sum(len(v) for k in ("users", "teams", "apps")
                      if isinstance(v := allow.get(k), list))}


def _all_rules(slug: str, ref: str) -> list[dict[str, Any]]:
    """Every effective rule of a branch, ``PAGE`` a page until a short page; ``truncated``
    when still full after ``MAX_PAGES``, never a partial count."""
    out: list[dict[str, Any]] = []
    for page in range(1, MAX_PAGES + 1):
        got = read_branch_rules(slug, ref, f"?per_page={PAGE}&page={page}")
        if not all(isinstance(r, dict) for r in got):
            raise GhUnavailable("gh_bad_json: a branch rule was not an object")
        out += got
        if len(got) < PAGE:
            return out
    raise GhUnavailable(f"truncated: the branch rules are still full after {len(out)} rules "
                        f"({MAX_PAGES} pages)")


def _ruleset_bypass(slug: str, ruleset_id: int, cache: dict[int, Reading]) -> Reading:
    if ruleset_id not in cache:
        try:
            detail = read_ruleset(slug, ruleset_id)
            actors = detail.get("bypass_actors") if isinstance(detail, dict) else None
            cache[ruleset_id] = (len(actors), "") if isinstance(actors, list) else (None, NOT_REPORTED)
        except GhUnavailable as e:
            cache[ruleset_id] = (None, _refusal(e))
    return cache[ruleset_id]


def _checkout_branch(repo_root: Path) -> str:
    """The branch the checkout is on, or ``""`` (detached, not a repository, or no git)."""
    try:
        done = subprocess.run(["git", "-C", str(repo_root), "branch", "--show-current"],
                              capture_output=True, encoding="utf-8", errors="replace",
                              timeout=20, check=False)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def _local_codeowners(repo_root: Path) -> Reading:
    """Whether a CODEOWNERS file in the checkout names an owner (the default branch's)."""
    try:
        texts = [(repo_root / rel).read_text(encoding="utf-8", errors="replace")
                 for rel in CODEOWNERS_LOCATIONS if (repo_root / rel).is_file()]
    except OSError:
        return None, NOT_REPORTED
    return any(names_an_owner(t) for t in texts), ""


def _remote_codeowners(slug: str, ref: str) -> Reading:
    """Whether a CODEOWNERS file on branch ``ref`` names an owner, through the contents API."""
    for rel in CODEOWNERS_LOCATIONS:
        try:
            got = gh_json(["api", f"repos/{slug}/contents/{rel}?ref={ref}"], cache=False)
        except GhUnavailable as e:
            # An optional read: any failure nulls this field alone, never the block.
            code = e.reason.partition(":")[0].strip()
            code = _refusal(e) if code in REFUSED else code
            if code == "not_found" and "no commit found" not in e.reason.lower():
                continue  # no file at this place
            return None, code
        if isinstance(got, list) or (isinstance(got, dict) and got.get("type") != "file"):
            continue  # a directory, symlink or submodule entry, not a file
        content = got.get("content") if isinstance(got, dict) else None
        if not isinstance(content, str) or got.get("encoding") != "base64":
            return None, NOT_REPORTED
        try:
            text = base64.b64decode(content, validate=False).decode("utf-8", errors="replace")
        except (binascii.Error, ValueError):
            return None, NOT_REPORTED
        if names_an_owner(text):
            return True, ""
    return False, ""


def _github_branch(slug: str, name: str, default: bool, cache: dict[int, Reading],
                   owners: Reading) -> ChangeControlsBranch:
    ref = quote(name, safe="")
    rules: list[dict[str, Any]] | None = None
    rules_reason = ""
    try:
        rules = _all_rules(slug, ref)
    except GhUnavailable as e:
        rules_reason = _refusal(e)
    prot: dict[str, Any] | None = None
    prot_reason = ""
    try:
        live = gh_api(f"repos/{slug}/branches/{ref}/protection")
        if not isinstance(live, dict):
            raise GhUnavailable("gh_bad_json: the branch protection was not an object")
        prot = live
    except GhUnavailable as e:
        if no_classic_protection(slug, ref, e):
            prot = {}
        else:
            prot_reason = _refusal(e)
    r = _from_rules(rules) if rules is not None else None
    p = _from_protection(prot) if prot is not None else None

    def both(key: str) -> list[Reading]:
        return [(r[key] if r else None, rules_reason), (p[key] if p else None, prot_reason)]
    ids = sorted({i for i in (x.get("ruleset_id") for x in rules or []) if isinstance(i, int)})
    bypass = [_ruleset_bypass(slug, i, cache) for i in ids] + [(p["bypass"] if p else None, prot_reason)]
    if rules is None:  # the rulesets that apply are unknown
        bypass.append((None, rules_reason))
    count = _known(bypass, sum)
    return _entry(name, default, {
        "pr_required": _any_of(both("pr")),
        "required_approvals": _known(both("approvals"), max),
        "last_push_approval": _any_of(both("last_push")),
        "dismiss_stale_reviews": _any_of(both("stale")),
        "required_status_checks": _known(both("checks"), lambda v: len(set().union(*v))),
        "force_push_blocked": _any_of(both("force")),
        "deletion_blocked": _any_of(both("deletion")),
        "enforce_admins": _enforce_admins(prot, prot_reason, rules, rules_reason),
        "bypass_defined": _any_of([*((None if v is None else v > 0, why) for v, why in bypass),
                                   _admins_exempt(prot, prot_reason, rules, rules_reason)]),
        "bypass_actor_count": count,
        "code_owner_review": _any_of(both("code_owner")),
        "code_owners_present": owners})


def _enforce_admins(prot: dict[str, Any] | None, prot_reason: str,
                    rules: list[dict[str, Any]] | None, rules_reason: str) -> Reading:
    """Classic protection's flag; with no classic protection, whether a ruleset applies (a
    ruleset binds administrators unless they are bypass actors, which ``bypass_*`` count)."""
    if prot is None:
        return None, prot_reason
    if prot:
        flag = _enabled(prot.get("enforce_admins"))
        if flag:
            return True, ""
        # Classic protection exempts administrators; a ruleset may still bind them.
        return (False, "") if rules == [] else (None, MIXED_SOURCES if rules else rules_reason)
    return (bool(rules), "") if rules is not None else (None, rules_reason)


def _admins_exempt(prot: dict[str, Any] | None, prot_reason: str,
                   rules: list[dict[str, Any]] | None, rules_reason: str) -> Reading:
    """Whether administrators may skip the rules, as ``bypass_defined`` reads it: the
    inverse of ``_enforce_admins`` where classic protection exists, else False."""
    if prot == {}:
        return False, ""
    admins, reason = _enforce_admins(prot, prot_reason, rules, rules_reason)
    return (None, reason) if admins is None else (not admins, "")


def _github(repo_root: Path, configured: list[str]) -> ChangeControlsBlock:
    repo = open_github(repo_root)
    meta = gh_api(f"repos/{repo.slug}")
    default = meta.get("default_branch") if isinstance(meta, dict) else None
    if not isinstance(default, str) or not default:
        raise GhUnavailable("gh_bad_json: the repository read reported no default branch")
    cache: dict[int, Reading] = {}
    on_default = _checkout_branch(repo_root) == default
    return {"available": True, "provider": "github", "configured": bool(configured),
            "branches": [_github_branch(repo.slug, b, b == default, cache,
                                        _local_codeowners(repo_root) if b == default and on_default
                                        else _remote_codeowners(repo.slug, quote(b, safe="")))
                         for b in _branches(default, configured)]}


# --- GitLab ------------------------------------------------------------------------------


def _free_plan(project: GitlabProject, meta: dict[str, Any]) -> bool:
    """True when the project's namespace reports the Free plan; False when it reports another
    plan, none, or refuses the read."""
    ns = meta.get("namespace")
    path = ns.get("full_path") if isinstance(ns, dict) else None
    if not isinstance(path, str) or not path:
        return False
    try:
        got = glab_api(project, f"namespaces/{quote(path, safe='')}")
    except GhUnavailable as e:
        _refusal(e)
        return False
    return isinstance(got, dict) and got.get("plan") == "free"


def _glab_read(project: GitlabProject, path: str, kind: type, what: str) -> Reading:
    try:
        got = glab_api(project, path)
    except GhUnavailable as e:
        return None, _refusal(e)
    if not isinstance(got, kind):
        raise GhUnavailable(f"glab_bad_json: the {what} read was not a {kind.__name__}")
    return got, ""


def _approval_rules(project: GitlabProject, enc: str) -> Reading:
    """Every approval rule, ``PAGE`` a page until a short page. A list still full after
    ``MAX_PAGES`` reads null with ``truncated``, never a partial count; a refusal reads null
    with its code."""
    base = f"projects/{enc}/approval_rules?per_page={PAGE}"
    out: list[Any] = []
    for page in range(1, MAX_PAGES + 1):
        got, reason = _glab_read(project, base if page == 1 else f"{base}&page={page}",
                                 list, "approval rules")
        if got is None:
            return None, reason
        out += got
        if len(got) < PAGE:
            return out, ""
    return None, TRUNCATED


def _required_approvals(rules: Reading, name: str, protected: bool | None,
                        prot_reason: str) -> Reading:
    listed, reason = rules
    if listed is None:
        return None, reason
    need = 0
    for rule in listed:
        if not isinstance(rule, dict):
            return None, NOT_REPORTED
        n = rule.get("approvals_required")
        if rule.get("rule_type") == "report_approver" or not isinstance(n, int) or n < 1:
            continue
        covers = rule_covers(rule, name, lambda: protected)
        if covers is None:
            return None, prot_reason if protected is None else NOT_REPORTED
        if covers:
            need = max(need, n)
    return need, ""


def _setting(settings: Reading, key: str) -> Reading:
    got, reason = settings
    if got is None:
        return None, reason
    value = got.get(key)
    return (value, "") if isinstance(value, bool) else (None, NOT_REPORTED)


def _gitlab_protection(prot: dict[str, Any] | None) -> dict[str, Reading]:
    if prot is None:
        return {"pr_required": (False, ""), "force_push_blocked": (False, ""),
                "deletion_blocked": (False, ""), "bypass_actor_count": (0, "")}
    push = prot.get("push_access_levels")
    force = prot.get("allow_force_push")
    if isinstance(push, list):
        roles = [g for g in push if isinstance(g, dict) and isinstance(g.get("access_level"), int)
                 and all(g.get(k) is None for k in _GRANTEES)]
        named = sum(1 for g in push if isinstance(g, dict) and any(g.get(k) is not None for k in _GRANTEES))
        pr: Reading = (all(g["access_level"] == 0 for g in roles), "")
        actors: Reading = (named, "")
    else:
        pr = actors = (None, NOT_REPORTED)
    return {"pr_required": pr, "bypass_actor_count": actors, "deletion_blocked": (True, ""),
            "force_push_blocked": (not force, "") if isinstance(force, bool) else (None, NOT_REPORTED)}


def _gitlab(project: GitlabProject, configured: list[str]) -> ChangeControlsBlock:
    enc = project.encoded
    meta = glab_api(project, f"projects/{enc}")
    default = meta.get("default_branch") if isinstance(meta, dict) else None
    if not isinstance(meta, dict) or not isinstance(default, str) or not default:
        raise GhUnavailable("glab_bad_json: the project read reported no default branch")
    rules_list: list[dict[str, Any]] | None = None
    prot_reason = ""
    try:
        rules_list = protected_branches(project)
    except GhUnavailable as e:
        prot_reason = _refusal(e)
    free = _free_plan(project, meta)
    tier: Reading = (None, TIER_NOT_ENFORCEABLE)
    approval_rules = tier if free else _approval_rules(project, enc)
    settings = tier if free else _glab_read(project, f"projects/{enc}/approvals", dict, "approvals")
    entries: list[ChangeControlsBranch] = []
    for name in _branches(default, configured):
        prot = branch_protection(project, name, rules_list) if rules_list is not None else None
        protected = None if rules_list is None else prot is not None
        readings = (_gitlab_protection(prot) if rules_list is not None else
                    dict.fromkeys(("pr_required", "force_push_blocked", "deletion_blocked",
                                   "bypass_actor_count"), (None, prot_reason)))
        actors = readings["bypass_actor_count"]
        readings.update({
            "bypass_defined": (None, actors[1]) if actors[0] is None else (actors[0] > 0, ""),
            "required_status_checks": (None, NOT_SUPPORTED), "enforce_admins": (None, NOT_SUPPORTED),
            "code_owner_review": (None, NOT_SUPPORTED), "code_owners_present": (None, NOT_SUPPORTED),
            "required_approvals": _required_approvals(approval_rules, name, protected, prot_reason),
            # Barring commit authors and committers from approving is not last-push approval:
            # a person who pushes someone else's commits may still approve (#1665 review).
            "last_push_approval": tier if free else (None, NOT_EQUIVALENT),
            "dismiss_stale_reviews": _setting(settings, "reset_approvals_on_push")})
        entries.append(_entry(name, name == default, readings))
    return {"available": True, "provider": "gitlab", "configured": bool(configured),
            "branches": entries}


def scan_change_controls(repo_root: Path) -> ChangeControlsBlock | dict[str, Any]:
    """Build the ``change_controls`` block (see the module doc)."""
    configured = configured_branches(repo_root)
    try:
        project = open_gitlab(repo_root)
        if project is not None:
            return _gitlab(project, configured)
        return _github(repo_root, configured)
    except GhUnavailable as e:
        return unavailable(e.reason)
