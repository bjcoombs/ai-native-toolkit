"""The bundle ``fleet-view.html`` embeds: a projection of one run's outputs for the page (#946).

``page_bundle`` reads ``fleet-data.json`` (#944), ``achievements.json`` (#945), the maturity
model (Step names and gates, row titles) and the drawn fleet SVGs, and returns the one JSON
document the page renders from. It copies; it computes no level, Step or achievement. Every
count on the page is a count in these inputs.

**Names.** How a repository or unit is shown follows the run's output mode, as the #940 tag
heatmap does: ``--full`` shows names (a unit's path in its view, which is unique); a hashed run
(``--hash-paths``, ``--hash-salt``) shows the hashed key; plain counts-only shows
``repository N`` and ``<kind> N`` (N by sorted key), and its keys are replaced by those
labels before they reach the page, so no repository, group or path name is written. Owners
and people are never copied. An exclusion's reason (the owner's words) is copied only under
``--full``, which is the only mode that keeps it. A web URL is copied only under ``--full``.

**Ids.** Maturity-model row ids and condition ids (which carry layer numbers in the shipped
model) never reach the page: a row is its index into ``rows`` and is shown by its title, and a
condition is shown as its row title and level. Gate ids are copied: they are the model's Step
gate names.

**Only this run's keys.** An achievement, a Recount line or a target whose unit or repository
is not in this run's ``fleet-data.json`` (a repository dropped since the earlier run, a target
for a unit this run did not build) is left out: it could only be shown by its raw key, which
would name it in counts-only output. No label ever falls back to a raw key.

**Gate ids** are copied as the model names them. The shipped model's gate ids carry no layer
number (``tests/test_fleet_page.py`` checks it); a caller's own model is shown as written.

**Achievements** are re-worded from their structured evidence with the same templates as
``fleet_achievements`` credit lines, so the unit and repository labels follow the mode above.

**Tag tier** (#1625, criterion 1 of #692): each entry of ``tags`` lists the team-row conditions
the model tags with it, as ``{row, level}`` (``row`` an index into ``rows``), so the page drills
from a repository to a tag to a condition by row title and level, never by condition id. A
repository's ``tags`` are its per-tag tally with ``unmet`` (measured less met) beside ``met``;
null when the repository was not measured, never a row of zeros.

**Practice packs** (#1276, ``lib/fleet/fleet_packs.py``): a ``--pack`` run's ``packs`` roll-up
is copied as ``packs``, each pack's name and version and each practice's title, level and
counts; no condition id. Absent without a pack.

**Practice shape** (#1368, part 3 of #1314): each unit's ``levels`` roll-up is copied as
``practice``, one ``{row, met, measured}`` per team row (``row`` an index into ``rows``): the
repositories at the row's top level out of those with a known level, never a mean. ``radar``
names the rows the page draws a spoke for: those measured (a known level) in at least
``min_share`` percent (``RADAR_MIN_SHARE``, 20) of the fleet's repositories, the axis rule #1367
sets for ``radar.svg``. ``radar_axes`` picks them, the one count the bundle works out itself
(apart from a tag's ``unmet``).
``measured_counts``, ``keeps_axis`` and ``RADAR_MIN_SHARE`` are the one home of that rule:
``fleet_radar`` and the ``--radar-min-measured`` default import them from here.

**Capability lines** (#1644): each team row and Step carries its ``decides`` and ``blind_to``
lines (None when the model has none) and ``evidence``, the evidence classes its criteria read
(``lib/scoring/evidence_classes.py``; a Step's through its gates' rows up to each gate's level);
a row also carries ``hazard``, true when every level marks a harm (#828), since its ``practice``
counts (repositories at the top level) never count a harm absent:
model text and class tokens, never a repository's content, so every output mode keeps them.
``lead`` (#1815) is the model's ``lead_decisions`` (``lib/scoring/lead_decisions.py``) in its
order, each ``{"row": <index into rows>}`` or ``{"step": <number>}``, numbers only; the script
draws them first, under "Decisions that lead", and not again. Absent when the model names none
(an org row it names is not on the page, so it is left out).

**Front screen** (#1255, ``lib/fleet/fleet_front.py``): copied as computed, counts and gate ids
only; its team links are replaced by the ownership view's team units under the labels above, so
a counts-only page shows ``team N``.

**Pictures** (#1362): each drawn SVG as a base64 ``data:`` URI (the image fallback and the
full-size link) and, when it has per-part details, as sanitised and scoped markup to inline
(``lib/svg_inline.py``); ``unique_scopes`` keeps one inlined SVG per scope on the page, and none
whose scope is a ``-``-prefix of another's (#1502): ``fleet-a`` may define the id ``fleet-a-b-grad``,
which a diagram scoped ``fleet-a-b`` would read as its own.

Deterministic: lists in input order (the inputs are sorted), labels by sorted key. `page_bundle(data, achievements, model, pictures)` -> `PageBundle`.
Tests: `tests/test_fleet_page.py`.
"""
from __future__ import annotations

import base64
import re
from collections.abc import Mapping, Sequence
from typing import Any, TypedDict

from lib.scoring.decision_lines import LINE_KEYS
from lib.scoring.evidence_classes import EVIDENCE_CLASSES, criteria_classes
from lib.scoring.lead_decisions import lead_decisions
from lib.scoring.levels import MaturityModel, Row, StepDef
from lib.scoring.levels_fields import TRUTH_TAG_TITLES
from lib.svg_inline import inline_svg, root_class

PAGE_VERSION = 1
RADAR_MIN_SHARE = 20  # percent of the fleet's repositories a row needs measured to be a spoke (#1314)
FULL, HASHED, COUNTS_ONLY = "full", "hashed", "counts_only"


class Picture(TypedDict):
    file: str
    title: str
    question: str
    src: str  # a data: URI of the SVG as drawn: the image fallback and the full-size link
    svg: str | None  # the sanitised, scoped markup to inline (lib/svg_inline.py), or None for an image


class Radar(TypedDict):
    min_share: int  # percent of the fleet's repositories measured for a row to be a spoke
    axes: list[int]  # indexes into ``rows``, in model order


class TagCondition(TypedDict):
    row: int  # an index into ``rows``
    level: int  # the row's level the condition stands at


class PageTag(TypedDict):
    tag: str  # a TRUTH_TAGS token
    title: str
    conditions: list[TagCondition]  # the team-row conditions the model tags with it, in model order


class PageLead(TypedDict, total=False):
    """One lead decision: exactly one of the two keys."""

    row: int  # an index into ``rows``
    step: int  # a Step number


class _OptionalKeys(TypedDict, total=False):
    lead: list[PageLead]  # the model's lead_decisions (#1815); absent when it names none
    packs: list[dict[str, Any]]  # a --pack run's roll-up (#1276), copied from fleet-data.json; absent without


class PageBundle(_OptionalKeys):
    page_version: int
    mode: str
    scan_date: str | None
    levels_version: str | None
    rows: list[dict[str, Any]]
    steps: list[dict[str, Any]]
    tags: list[PageTag]
    views: list[dict[str, Any]]
    repos: list[dict[str, Any]]
    achievements: list[dict[str, Any]]
    runs: list[str]
    note: str | None
    recount: dict[str, Any] | None
    targets: list[dict[str, Any]]
    pictures: list[Picture]
    front: dict[str, Any] | None  # the front screen (fleet_front.FrontScreen), team links by label
    radar: Radar  # the Practice shape spokes (#1368)


def measured_counts(data: Mapping[str, Any]) -> dict[str, int]:
    """The fleet's repositories with a known level (a cell with status ``level``) on each row, by row id."""
    known: dict[str, int] = {}
    for repo in data.get("repos") or []:
        for cell in repo.get("rows") or []:
            if cell.get("status") == "level":
                known[cell["row"]] = known.get(cell["row"], 0) + 1
    return known


def keeps_axis(measured: int, repos: int, min_share: int) -> bool:
    """The axis rule: a row measured in at least ``min_share`` percent of ``repos`` repositories,
    compared in integers. A fleet with no repository keeps none."""
    return repos > 0 and measured * 100 >= min_share * repos


def radar_axes(data: Mapping[str, Any], rows: Mapping[str, int], min_share: int = RADAR_MIN_SHARE) -> list[int]:
    """The team rows measured (a known level) in at least ``min_share`` percent of the fleet's
    repositories, as indexes into the page's ``rows``. A fleet with no repository has none."""
    repos = len(data.get("repos") or [])
    known = measured_counts(data)
    return sorted(i for row, i in rows.items() if keeps_axis(known.get(row, 0), repos, min_share))


def _front(front: Mapping[str, Any] | None, data: Mapping[str, Any], label: Mapping[str, str]) -> dict[str, Any] | None:
    """The front screen with the page's team links: the ownership view's team units, by key
    (alphabetical in ``--full``, label order otherwise), each a unit button, never a file link."""
    if front is None:
        return None
    teams = sorted(u["key"] for v in data.get("views") or [] if v.get("view") == "ownership"
                   for u in v.get("units") or [] if u.get("kind") == "team")
    return {**front, "teams": [{"label": label[k], "href": None} for k in teams], "teams_index": None}


def mode_of(data: Mapping[str, Any]) -> str:
    run = data.get("run") or {}
    if not run.get("counts_only", True):
        return FULL
    return HASHED if run.get("paths_hashed") else COUNTS_ONLY


def labels(data: Mapping[str, Any], mode: str) -> dict[str, str]:
    """Each repository and unit key's label under ``mode`` (see the module docstring)."""
    out: dict[str, str] = {}
    repos = sorted(r["key"] for r in data.get("repos") or [])
    for i, key in enumerate(repos, 1):
        out[key] = key if mode != COUNTS_ONLY else f"repository {i}"
    for view in data.get("views") or []:
        counts: dict[str, int] = {}
        for unit in sorted(view.get("units") or [], key=lambda u: u["key"]):
            kind = str(unit.get("kind") or "unit")
            counts[kind] = counts.get(kind, 0) + 1
            if mode == FULL:
                out[unit["key"]] = unit["key"].split("/", 1)[-1]  # the unit's path: unique, unlike a name
            elif mode == HASHED:
                out[unit["key"]] = unit["key"]
            else:
                out[unit["key"]] = f"{kind} {counts[kind]}"
    return out


def _condition_text(cid: str, titles: Mapping[str, str]) -> str:
    row, _, level = cid.rpartition(".")
    return f"{titles.get(row, 'a condition')}, level {level}" if level.isdigit() else titles.get(cid, "a condition")


def _unit(unit: Mapping[str, Any], label: Mapping[str, str], rows: Mapping[str, int]) -> dict[str, Any]:
    step = unit.get("step") or {}
    nxt = step.get("next_step")
    tags = unit.get("tags") or {}
    return {
        "key": label[unit["key"]], "kind": unit.get("kind"),
        "parent": label.get(unit["parent"]) if unit.get("parent") else None,
        "repos": step.get("repos", unit.get("repos")), "measured": step.get("measured"),
        "lowest_step": step.get("lowest_step"),
        "next": None if not nxt else {
            "step": nxt["step"], "held": nxt["held"],
            "gates": [{k: g[k] for k in ("gate", "held", "not_measured", "excluded")} for g in nxt["gates"]]},
        "tags": [{k: c[k] for k in ("tag", "met", "measured", "not_measured")} for c in tags.get("cells") or []],
        "tags_measured": tags.get("measured"),
        "practice": [{"row": rows[lv["row"]], "met": lv["met"], "measured": lv["measured"]}
                     for lv in unit.get("levels") or [] if lv["row"] in rows],
    }


def _repo(repo: Mapping[str, Any], label: Mapping[str, str], rows: Mapping[str, int],
          titles: Mapping[str, str], mode: str) -> dict[str, Any]:
    nxt = repo.get("next_step")
    return {
        "key": label[repo["key"]], "status": repo.get("status"), "reason": repo.get("reason"),
        "web_url": repo.get("web_url") if mode == FULL else None,
        "step": repo.get("step"), "tally": repo.get("tally"),
        "next": None if not nxt else {"step": nxt["step"], "blockers": [
            {"gate": b.get("gate"), "state": b.get("state"), "reason": b.get("reason"),
             "excluded": b.get("disposition") == "excluded_by_owner",
             "condition": _condition_text(str(b.get("condition") or ""), titles)} for b in nxt["blockers"]]},
        "exclusions": [{"condition": _condition_text(e["id"], titles), "kind": e.get("kind"),
                        "reason": e.get("reason") if mode == FULL else None} for e in repo.get("exclusions") or []],
        "cells": [{"row": rows[c["row"]], "status": c["status"], "level": c["level"],
                   # the level the cell's signal stands before: fleet-data names the next level's criterion
                   "next_level": c["level"] + 1 if c["status"] == "level" and c.get("signal") else None,
                   "signal": c.get("signal"),
                   "value": c.get("value"), "reason": c.get("reason"), "why": c.get("why")}
                  for c in repo.get("rows") or [] if c["row"] in rows],
        "units": {u["view"]: label[u["unit"]] for u in repo.get("units") or [] if u["unit"] in label},
        # None when the repository was not measured, never a row of zeros; unmet is measured less met
        "tags": None if repo.get("tags") is None else [
            {**{k: c[k] for k in ("tag", "met", "measured", "not_measured")}, "unmet": c["measured"] - c["met"]}
            for c in repo["tags"]],
    }


def _achievement(a: Mapping[str, Any], label: Mapping[str, str], titles: Mapping[str, str],
                 tops: Mapping[str, int]) -> dict[str, Any]:
    """One achievement, worded as ``fleet_achievements._credit`` words it, with the page's labels."""
    ev = a.get("evidence") or {}
    who = label[a["unit"]]
    title = titles.get(ev.get("row") or "", "")
    kind = a["kind"]
    if kind == "level_up":
        line = f"{who} reached level {ev.get('to_level')} of {tops.get(ev.get('row') or '', '?')} on {title}."
    elif kind == "first":
        what = "repository" if a.get("unit_kind") == "repo" else a.get("unit_kind")
        line = f"A first for this fleet: {who} is the first {what} at level {ev.get('level')} on {title}."
    elif kind == "target_hit":
        line = (f"{who} reached its target of Step {ev.get('target_step')}: Step {ev.get('from_step')} "
                f"to Step {ev.get('to_step')}.")
    else:
        line = f"{who} held every level for {ev.get('runs')} runs in a row."
    return {"kind": kind, "view": a["view"], "unit": who, "run": a["run"], "text": line}


def _lines(entry: Mapping[str, Any]) -> dict[str, str | None]:
    """A row's or Step's ``decides`` and ``blind_to`` lines (#1643), None when the model has none."""
    return {key: entry.get(key) for key in LINE_KEYS}


def row_classes(row: Row) -> list[str]:
    """The evidence classes a row's criteria read (#1642), in ``EVIDENCE_CLASSES`` order."""
    found = {e for level in row["levels"] for e in criteria_classes(level["criteria"])}
    return [e for e in EVIDENCE_CLASSES if e in found]


def step_classes(step: StepDef, model: MaturityModel) -> list[str]:
    """The evidence classes a Step's gates read: each gate row's levels up to the gate's level."""
    rows = {r["id"]: r for r in model["rows"]}
    found = {e for g in step["gates"] if g["row"] in rows for level in rows[g["row"]]["levels"]
             if level["level"] <= g["level"] for e in criteria_classes(level["criteria"])}
    return [e for e in EVIDENCE_CLASSES if e in found]


def page_bundle(data: Mapping[str, Any], achievements: Mapping[str, Any] | None, model: MaturityModel,
                pictures: Sequence[Picture] = (), front: Mapping[str, Any] | None = None) -> PageBundle:
    """The page's bundle (see the module docstring)."""
    mode = mode_of(data)
    label = labels(data, mode)
    team = [r for r in model["rows"] if r["scope"] == "team"]
    rows = {r["id"]: i for i, r in enumerate(team)}
    titles = {r["id"]: r["title"] for r in model["rows"]}
    tops = {r["id"]: len(r["levels"]) for r in model["rows"]}
    ach = achievements or {}
    recount = ach.get("recount")
    bundle: PageBundle = {
        "page_version": PAGE_VERSION, "mode": mode,
        "scan_date": (data.get("run") or {}).get("scan_date"),
        "levels_version": (data.get("run") or {}).get("levels_version"),
        "rows": [{"title": r["title"], "top_level": len(r["levels"]), **_lines(r), "evidence": row_classes(r),
                  "hazard": all(lv.get("polarity") == "hazard" for lv in r["levels"])} for r in team],
        "steps": [{"step": s["step"], "name": s["name"], "gates": [g["id"] for g in s["gates"]], **_lines(s),
                   "evidence": step_classes(s, model)}
                  for s in sorted(model.get("steps", []), key=lambda s: s["step"])],
        "tags": [{"tag": tag, "title": title, "conditions": [{"row": i, "level": lv["level"]}
                                                           for i, r in enumerate(team) for lv in r["levels"]
                                                           if tag in lv.get("truth", [])]}
                 for tag, title in TRUTH_TAG_TITLES.items()],
        "views": [{"view": v["view"], "units": [_unit(u, label, rows) for u in v["units"]]} for v in data.get("views") or []],
        "repos": [_repo(r, label, rows, titles, mode) for r in data.get("repos") or []],
        "achievements": [_achievement(a, label, titles, tops) for a in ach.get("achievements") or []
                         if a.get("run") == ach.get("run") and a["unit"] in label],
        "runs": list(ach.get("runs") or []), "note": ach.get("note"),
        "recount": None if not recount else {
            "from_version": recount.get("from_version"), "to_version": recount.get("to_version"),
            "lines": [{"repo": label[line["repo"]], "row": titles.get(line["row"], ""),
                       "cause": line["cause"], "from_level": line.get("from_level"), "to_level": line.get("to_level")}
                      for line in recount.get("lines") or [] if line["repo"] in label]},
        "targets": [{"view": t["view"], "unit": label[t["unit"]], "step": t["step"],
                     "lowest_step": t.get("lowest_step"), "measured": t.get("measured"), "repos": t.get("repos"),
                     "distance": t.get("distance"), "held": t.get("held"),
                     "missing": [{k: g[k] for k in ("gate", "held", "not_measured", "excluded")}
                                 for g in t.get("missing_gates") or []]} for t in ach.get("targets") or []
                    if t["unit"] in label],
        "pictures": unique_scopes(pictures),
        "front": _front(front, data, label),
        "radar": {"min_share": RADAR_MIN_SHARE, "axes": radar_axes(data, rows)},
    }
    lead: list[PageLead] = [
        PageLead(step=int(d["id"])) if d["kind"] == "step" else PageLead(row=rows[d["id"]])
        for d in lead_decisions(model) if d["named"] and (d["kind"] == "step" or d["id"] in rows)]
    if lead:
        bundle["lead"] = lead
    if data.get("packs"):  # each pack's practices fleet-wide: names, titles and counts only
        bundle["packs"] = [{"name": p["name"], "version": p["version"], "repos": p["repos"],
                            "practices": [{k: q[k] for k in ("title", "level", "met", "measured", "not_measured", "polarity")
                                           if k in q} for q in p["practices"]]} for p in data["packs"]]
    return bundle


def picture(file: str, title: str, question: str, svg: str) -> Picture:
    """A drawn SVG as the page embeds it: inlined when it has per-part details, always a ``data:`` URI.

    A diagram without the generator's scope is scoped here as ``fleet-page-<file stem>``. ``src`` is
    the SVG as drawn, not sanitised: the page shows it only as an ``<img>``, which runs no script and
    fetches nothing, and offers it as a download; only the generators' own SVGs are passed in."""
    stem = re.sub(r"[^a-z0-9]+", "-", file.rsplit(".", 1)[0].lower()).strip("-")
    return {"file": file, "title": title, "question": question,
            "src": "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii"),
            "svg": inline_svg(svg, f"fleet-page-{stem}")}


def unique_scopes(pictures: Sequence[Picture]) -> list[Picture]:
    """``pictures`` with any inlined SVG whose scope an earlier one took or shares a ``-``-prefix
    with (``fleet-a`` and ``fleet-a-b``), or that is not a ``fleet-`` scope (which could share a class
    with the page's own stylesheet, such as ``radar``), left an image."""
    taken: set[str] = set()
    out: list[Picture] = []
    for p in pictures:
        markup = p.get("svg")
        scope = root_class(markup) if markup else None
        if scope is not None and (not scope.startswith("fleet-") or any(
                scope == t or scope.startswith(f"{t}-") or t.startswith(f"{scope}-") for t in taken)):
            p = {**p, "svg": None}
        elif scope is not None:
            taken.add(scope)
        out.append(p)
    return out
