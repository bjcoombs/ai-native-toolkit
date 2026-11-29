"""LLM write-back for /assess: fill placeholders left by the deterministic core.

The deterministic core writes log.md and hotspots/*.md with placeholders for
LLM-derived content (the top action and per-hotspot actions). The readiness
line is the deterministic headline summary the core writes (#747); the LLM never
sets a score.
After the LLM writes assess-report.md, it also writes finalize-input.json with
its derived values and invokes this script to update the wiki files in place.

Every path below is under the run's artefact directory, resolved from the run
scope the way the core resolves it (``lib.run.run_scope``): ``{repo_root}/.assess/``
for a whole-repo run, ``{repo_root}/.assess/<slug>/`` for a ``--scope`` run
(#1291). A scoped finalize reads and writes only its own directory and leaves
the whole-repo files unchanged.

Reads (in order; first hit wins):
    {repo_root}/.assess/.cache/finalize-input.json  (preferred - transient cache)
    {repo_root}/.assess/finalize-input.json         (legacy - written to working tree)

The input file is **consumed and deleted** on success. It carries no future
utility past the run that produced it, and leaving it in the working tree
caused noisy diffs when users committed `.assess/` (issue #39).

Updates:
    {repo_root}/.assess/log.md           (this run's entry, by assess:run_id,
                                          then the chain re-computed)
    {repo_root}/.assess/hotspots/*.md    (Suggested actions sections)

Writes (when the input carries an ``actions`` array):
    {repo_root}/.assess/actions.json     (durable machine-readable Top 3
                                          action contract for executor agents;
                                          v2 - carries per-action status/mode and
                                          preserves done state across re-runs)

Before any write it refuses a Top 3 whose rank 1 skips the next Step's blocker action
(lib/report/blocker_actions.py, #1646), and stops the run, naming each disclosure id the run's
headline kind requires that assess-report.md does not carry byte for byte (lib/headline_kinds.py, #1697).
Then re-renders the top card's Start here and Done when from that actions.json
(lib/card_refresh.py, #1252) in run-context.json and assess-report.md, and warns on
stderr, naming the action, for each Top 3 ``done_when`` with no backticked command or path,
link or number (lib/card_lint.py, the card's own line rule, #1300), and for each such
sub-item ``done_when`` (#1518). A sub-item whose ``action`` is empty once trimmed is dropped
from actions.json with a warning naming its parent rank and label, and is not linted.

Run:
    uv run assess_finalize.py <repo_root>
    uv run assess_finalize.py <repo_root> --scope <path>
        (a scoped run: pass the same --scope the core run took)
    uv run assess_finalize.py <repo_root> [--scope <path>] --drop-entry <run_id>
        (replaces a never-finalized log entry that blocks finalize with a
        one-line tombstone and re-chains the log; finalized entries are refused)
"""
# /// script
# requires-python = ">=3.11"
# ///
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


# Make sibling lib package importable when run as a script
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.scoring.action_conditions import condition_errors
from lib.report.blocker_actions import blocker_status, slot_one_condition, slot_one_errors
from lib.card_lint import done_when_warnings
from lib.card_refresh import refresh_card
from lib.scoring.headline import as_headline
from lib.headline_kinds import disclosure_errors
from lib.report.evidence_check import check_evidence, describe
from lib.report.gap_actions import action_mode
from lib.testing.mutation_cap import layer6_cap_violation
from lib.report.reviewed_findings import action_entries, carried_completed, reopened_status
from lib.run.run_scope import assess_dir_for, resolve_scope
from lib.run_context_types import ActionLifecycle, FinalizeInput, JsonDict
from lib.report.wiki_writer import (
    find_log_entry,
    log_entry_date,
    log_entry_is_unfinalized,
    log_entry_owns_span,
    log_entry_run_id,
    read_log_entries,
    rewrite_log_entry,
    slug_for_path,
)


class FinalizeValidationError(Exception):
    """Raised when finalize-input.json violates a run-context invariant.

    finalize is fail-closed: on any violation it raises *before writing
    anything*, so a torn, mismatched, or fabricated input can never reach the
    wiki, the badge, or the actions contract. ``main()`` catches it and exits
    non-zero with the specific violation named.

    The invariants this guards (see ``_validate_finalize_input``) are the
    contract that lets a downstream reader trust the finalised wiki: every
    hotspot action names a real hotspot, every action condition is one the
    run's level result lists, the input came from *this* run (run_id),
    Layer 6 never claims proof (Present) the run never gathered (no mutation,
    or only partial mutation),
    and no layer verdict rests only on evidence that fails its re-check.
    """


def _log_target(assess_dir: Path, run_id: str | None) -> int | None:
    """Index of the log entry finalize fills, or None when there is none.

    The entry stamped with this run's ``assess:run_id`` wins. A legacy log
    (no entry carries a run id stamp) or a context with no run id falls back to
    the last entry still carrying placeholders, the pre-#355 behaviour. In a
    stamped log a missing entry refuses: falling back there would write this
    run's top action into another run's entry and re-sign it.
    """
    entries = read_log_entries(assess_dir)
    if run_id:
        idx = find_log_entry(assess_dir, run_id)
        if idx is not None:
            return idx
        if any(log_entry_run_id(e) for e in entries):
            raise FinalizeValidationError(
                f"log.md has no entry stamped run_id={run_id}; refusing to fill "
                "another run's entry. Re-run the core to write this run's entry."
            )
    for i in range(len(entries) - 1, -1, -1):
        if log_entry_is_unfinalized(entries[i]):
            return i
    return None


def _validate_no_earlier_same_date_placeholders(assess_dir: Path, target: int | None) -> None:
    """Refuse when an earlier entry for the target's date is still unfinalized.

    Two unfinalized entries on one date mean a run was superseded without its
    entry being replaced (a different commit, or a stale run-context): filling
    only the later one would leave a same-day placeholder entry that reads as a
    finished run. The error names the earlier entry so the operator can find it.
    """
    if target is None:
        return
    entries = read_log_entries(assess_dir)
    day = log_entry_date(entries[target])
    if day is None:
        return
    for content in entries[:target]:
        stale_id = log_entry_run_id(content)
        # An entry written before run-id stamps existed cannot be addressed by
        # --drop-entry, so refusing on it would block finalize for good; such an
        # entry keeps the pre-#355 treatment (left in place as history).
        if stale_id is None:
            continue
        if log_entry_date(content) == day and log_entry_is_unfinalized(content):
            heading = next(
                (ln for ln in content.splitlines() if ln.startswith("## ")), "?"
            )
            scope = " --scope <path>" if assess_dir.parent.name == ".assess" else ""
            raise FinalizeValidationError(
                f"log.md entry run_id={stale_id} ({heading}) for {day} still "
                "carries unfilled placeholders; an earlier same-date run was "
                "never finalized. Its run-context is gone, so drop it with: "
                f"assess_finalize.py <repo_root>{scope} --drop-entry {stale_id}, then "
                "re-run finalize. Deleting it by hand breaks the log chain."
            )


# The log entry the core writes before #747 carried the layered-score placeholder;
# finalize still fills such an entry, with the run's deterministic readiness line.
_LEGACY_READINESS = r"\*\*AI Readiness:\*\* [\d.]+ / 8 \(\(LLM fills in\)\)"
_LEGACY_TOP_ACTION = r"\*\*Top action:\*\* Deterministic ranker not yet wired \(LLM picks Top 3\)"
_TOP_ACTION = r"\*\*Top action:\*\* \(LLM fills in\)"


def _finalize_log(
    assess_dir: Path, *, target: int | None, top_action: str, readiness: str,
) -> None:
    """Fill the placeholders of log entry ``target`` and re-chain the log.

    Only that entry is updated; other entries are immutable historical records.
    The rewrite recomputes the chain marker of the filled entry and every later
    one, so ``verify_log_chain`` stays valid after finalize (#355). The core
    writes the readiness line itself (#747); ``readiness`` fills only the legacy
    layered-score placeholder of an entry written before it.
    """
    if target is None:
        return
    text = read_log_entries(assess_dir)[target]
    text = _replace_last(text, pattern=_LEGACY_READINESS,
                         replacement=f"**Readiness:** {readiness}")
    for pattern in (_TOP_ACTION, _LEGACY_TOP_ACTION):
        text = _replace_last(text, pattern=pattern, replacement=f"**Top action:** {top_action}")
    rewrite_log_entry(assess_dir, target, text)


def _replace_last(text: str, *, pattern: str, replacement: str) -> str:
    """Replace the LAST occurrence of pattern in text with replacement (literal).

    Uses slicing rather than re.sub so the replacement is a literal string,
    not subject to backreference interpretation.
    """
    matches = list(re.finditer(pattern, text))
    if not matches:
        return text
    last = matches[-1]
    return text[:last.start()] + replacement + text[last.end():]


def _finalize_hotspot_actions(assess_dir: Path, *, hotspot_actions: dict[str, list[str]]) -> None:
    """Rewrite the 'Suggested actions' section of each hotspot page.

    Pages whose paths are absent from hotspot_actions are left as-is. Paths in
    hotspot_actions whose pages don't exist are silently skipped (lifecycle:
    a hotspot might have graduated between LLM read and finalize).
    """
    hotspots_dir = assess_dir / "hotspots"
    if not hotspots_dir.exists():
        return

    for path, actions in hotspot_actions.items():
        slug = slug_for_path(path)
        page_path = hotspots_dir / f"{slug}.md"
        if not page_path.exists():
            continue

        page_text = page_path.read_text(encoding="utf-8")
        actions_block = "\n".join(f"- {a}" for a in actions) if actions else "- (no actions)"
        # Replace the section content between "## Suggested actions" and end-of-file (or next ## heading)
        new_text = re.sub(
            r"(## Suggested actions\s*\n\s*\n).*?(\n##\s|$)",
            lambda m: m.group(1) + actions_block + "\n" + m.group(2),
            page_text,
            count=1,
            flags=re.DOTALL,
        )
        page_path.write_text(new_text, encoding="utf-8")


# Keys every action contract entry must carry. The executor-critical pair is
# done_when (the exit criterion - without it a weak model doesn't know when to
# stop) and scope_fence (what NOT to touch - without it a weak model
# over-extends). Entries missing required keys are dropped with a warning
# rather than failing the run: a partial contract beats none, but a malformed
# entry must not reach an executor as if it were complete.
ACTION_REQUIRED_KEYS = {"rank", "action", "done_when", "scope_fence"}

# actions.json schema version. v2 adds executor-lifecycle fields (status /
# claimed_by / completed_sha) plus a deterministic execution ``mode`` per action
# and a top-level ``run_id`` stamp. v1 (schema:1, no lifecycle fields) is still
# read for status carry-forward - see _read_prior_action_status.
ACTIONS_SCHEMA_VERSION = 2

# The executor lifecycle. A fresh action is ``pending``; an executor ``claimed``
# it; ``done`` records the ``completed_sha`` that satisfied ``done_when``;
# ``reopened`` means a later run re-flagged work a prior run marked done.
ACTION_STATUS_VALUES = frozenset({"pending", "claimed", "done", "reopened"})

# Lifecycle fields carried forward from a prior actions.json so a done action
# stays done (with its completed_sha and claimant) across re-runs. Everything
# else - rank, mode, done_when, scope_fence - is recomputed each run from the
# freshest findings.
_ACTION_CARRY_FIELDS = ("status", "claimed_by", "completed_sha")


def _action_paths(entry: JsonDict) -> frozenset[str]:
    """The files an action names, as a set.

    The ``files`` list is the source; a singular ``path`` is accepted as a
    fallback. A set, so order and a repeated entry make no difference. Empty
    when the entry names no file - which is what an action with no deterministic
    fields at all looks like, and what the refusal in ``_match_prior_action``
    reads to tell "different work" from "nothing to compare".
    """
    files = entry.get("files")
    paths = (
        {f for f in files if isinstance(f, str) and f}
        if isinstance(files, list)
        else set()
    )
    if not paths:
        single = entry.get("path")
        if isinstance(single, str) and single:
            paths = {single}
    return frozenset(paths)


def _action_identity_key(entry: JsonDict) -> str | None:
    """The deterministic identity of an action: its finding plus its paths.

    Rank reshuffles between runs and the directive text is written afresh by the
    model each run, but "the hidden_coupling between src/foo.go and src/bar.go"
    is the same piece of work under either. The paths come from the entry's
    ``files`` list, falling back to a singular ``path``; they are sorted, so a
    reordered list is still the same identity. ``None`` when the entry carries
    no finding or no path - a judgement-filled slot has no deterministic fields,
    and its text remains the only identity available.
    """
    finding = entry.get("finding")
    if not isinstance(finding, str) or not finding:
        return None
    paths = _action_paths(entry)
    if not paths:
        return None
    return "\x00".join(["finding", finding, *sorted(paths)])


def _action_text_key(entry: JsonDict) -> str | None:
    """The fallback identity: the action directive text, as written.

    ``None`` for an empty directive: ``ACTION_REQUIRED_KEYS`` checks that the
    key is present, not that it says anything, and every empty string would
    otherwise index into one bucket.
    """
    text = entry.get("action")
    return "\x00".join(["action", text]) if isinstance(text, str) and text else None


def _read_prior_action_status(assess_dir: Path) -> dict[str, list[JsonDict]]:
    """Prior actions indexed for status carry-forward, by identity and by text.

    Each prior entry is registered under every key it can be found by: its
    identity (finding plus paths) when it has one, and always its ``action``
    text. Registering both is what lets a contract written before identity keys
    existed - it carries no finding at all - still match on text on the first
    run after the upgrade, while a contract that does carry those fields matches
    on them even when the text was reworded. The two key spaces are prefixed, so
    a text can never collide with an identity.

    A key maps to a **list**, in the order the entries appear (the contract is
    written sorted by rank). Text keys genuinely collide: the core renders one
    canned directive per finding type, so two prior actions on different files
    routinely carry byte-identical text, and keeping only one of them would hide
    the other from carry-forward and leave which one survives to file order.

    Reads v1 and v2 contracts alike - a v1 entry simply carries no lifecycle
    fields, so a re-run over a v1 actions.json initialises every action to
    pending (backward compatible). A missing or unreadable prior contract yields
    no carry-forward, not an error.
    """
    path = assess_dir / "actions.json"
    if not path.exists():
        return {}
    try:
        prior = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}
    out: dict[str, list[JsonDict]] = {}
    for a in action_entries(prior, tag_completed=True):  # ``actions`` then ``completed``
        for key in (_action_identity_key(a), _action_text_key(a)):
            if key is not None:
                out.setdefault(key, []).append(a)
    return out


def _match_prior_action(prior: dict[str, list[JsonDict]], action: JsonDict) -> JsonDict:
    """The prior entry for this action: identity first, then the text fallback.

    Identity wins because it survives a rewording. Text is tried second because
    a pre-change prior has no identity to match, and because an action with no
    finding has none either.

    A text hit is refused when the two entries share no file. The directive is
    not free text per file: the core renders one canned phrase per finding type
    (``FINDING_ACTIONS`` in ``lib/keyhole/keyhole_signals.py``) with the path in its own
    column, so two hotspots sharing a finding carry byte-identical directives.
    Without the refusal a newly flagged file would inherit the completed status
    of a different file that happened to share the phrase - the very false carry
    the identity key exists to prevent.

    The test is disjointness, not inequality. ``files`` is transcribed by the
    model, so the same piece of work can gain or lose a path between runs - a
    coupling action that named two files and now names three is still that
    action, and refusing it would reset completed work, which is the defect this
    change exists to remove. One file in common is enough to call it the same
    work; none at all is what says otherwise.

    The refusal reads the paths, not the identity keys, so it holds on both
    sides even where no identity exists: ``finding`` is recommended and not
    required, so either entry may name files while carrying no finding. An entry
    naming no file at all is not evidence of different work - it is the shape a
    pre-change contract and a judgement slot both have - so the text match
    stands whenever either side has nothing to compare.

    Where several prior entries share a directive, the one sharing a file wins
    outright; an entry with nothing to compare is taken only if no candidate
    shares a file, and the earliest such entry is taken, so the result follows
    the contract's rank order rather than its file order.
    """
    identity = _action_identity_key(action)
    if identity is not None and prior.get(identity):
        return prior[identity][0]
    text = _action_text_key(action)
    if text is None:
        return {}
    new_paths = _action_paths(action)
    nothing_to_compare: JsonDict = {}
    for candidate in prior.get(text, []):
        prior_paths = _action_paths(candidate)
        if new_paths and prior_paths:
            if not new_paths.isdisjoint(prior_paths):
                return candidate
        elif not nothing_to_compare:
            nothing_to_compare = candidate
    return nothing_to_compare


def _carry_status_fields(prior_entry: JsonDict) -> ActionLifecycle:
    """The lifecycle fields to inherit from a matching prior action.

    An unrecognised prior status resets to ``pending`` (a corrupted or
    hand-edited contract must not smuggle an out-of-vocabulary status forward).
    A v1 prior entry has none of these fields, so the executor sees a fresh
    pending action with a null claimant and no completed_sha.
    """
    status = prior_entry.get("status")
    return {
        "status": status if status in ACTION_STATUS_VALUES else "pending",
        "claimed_by": prior_entry.get("claimed_by"),
        "completed_sha": prior_entry.get("completed_sha"),
    }


def _kept_sub_items(entry: JsonDict) -> JsonDict:
    """``entry`` without any sub-item whose ``action`` is empty once trimmed, each dropped with a warning (#1518)."""
    subs = entry.get("sub_items")
    if not isinstance(subs, list):
        return entry
    kept = []
    for sub in subs:
        if isinstance(sub, dict) and not str(sub.get("action") or "").strip():
            print(f"actions.json: rank {entry['rank']} dropping sub-item {sub.get('label', '?')!r} "
                  "with an empty action", file=sys.stderr)
            continue
        kept.append(sub)
    return {**entry, "sub_items": kept}


def _write_actions_contract(
    assess_dir: Path, actions: list[JsonDict], *, run_id: str | None = None, held: str | None = None
) -> list[JsonDict]:
    """Write the durable machine-readable Top 3 contract to actions.json (v2).

    Unlike finalize-input.json (consumed and deleted - transient by design),
    actions.json persists: it is the artifact an executing agent reads to know
    what to do, how to verify it, where to stop, and - v2 - whether the work is
    still open. Status/claimed_by/completed_sha are carried forward from any
    existing contract so a done action stays done across re-runs, matched on the
    action's deterministic identity (finding plus paths) and falling back to its
    directive text; ``mode`` is derived deterministically from ``finding``.
    Returns the entries written, ``[]`` when none is well formed.
    """
    prior = _read_prior_action_status(assess_dir)
    valid = []
    for a in actions:
        if not isinstance(a, dict) or not ACTION_REQUIRED_KEYS <= set(a):
            missing = ACTION_REQUIRED_KEYS - set(a) if isinstance(a, dict) else ACTION_REQUIRED_KEYS
            print(
                f"actions.json: dropping malformed entry (missing {sorted(missing)})",
                file=sys.stderr,
            )
            continue
        valid.append(a)
    if not valid:
        return []
    entries: list[JsonDict] = []
    matched: list[JsonDict] = []
    for a in sorted(valid, key=lambda a: a["rank"]):
        # Keep whatever the LLM supplied, then stamp the v2 lifecycle + derived
        # mode over it. A done action back from ``completed`` reopens (#721).
        matched.append(_match_prior_action(prior, a))
        life = _carry_status_fields(matched[-1])
        life["status"] = blocker_status(a, reopened_status(matched[-1], life["status"]), held)  # #1646
        entries.append({**_kept_sub_items(a), **life, "mode": action_mode(a.get("finding"))})
    completed = carried_completed(prior, matched)  # done entries that left the Top 3
    payload = {"schema": ACTIONS_SCHEMA_VERSION, "run_id": run_id, "actions": entries,
               **({"completed": completed} if completed else {})}
    (assess_dir / "actions.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return entries


def _locate_input(assess_dir: Path) -> Path:
    """Find finalize-input.json. Prefer the transient cache location; fall back
    to the legacy in-tree path for backwards compatibility.
    """
    cache_path = assess_dir / ".cache" / "finalize-input.json"
    if cache_path.exists():
        return cache_path
    legacy = assess_dir / "finalize-input.json"
    if legacy.exists():
        return legacy
    raise FileNotFoundError(
        f"finalize-input.json not found at {cache_path} or {legacy}"
    )


def _load_run_context(assess_dir: Path) -> JsonDict:
    """Load run-context.json, the ground truth finalize reconciles against.

    Its absence is a hard failure, not a skip: finalize *reconciles* the
    LLM-authored input against the deterministic core's output, so with no
    run-context there is nothing to reconcile against and the invariants can't be
    enforced - the fail-closed choice is to refuse.
    """
    path = assess_dir / "run-context.json"
    if not path.exists():
        raise FinalizeValidationError(
            f"run-context.json missing at {path} - finalize cannot reconcile the "
            "LLM input against the deterministic core's output; refusing to write"
        )
    try:
        ctx: JsonDict = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise FinalizeValidationError(
            f"run-context.json at {path} is not valid JSON: {e}"
        ) from e
    return ctx


def _layer_score(data: FinalizeInput, layer: int) -> float | None:
    """The LLM-supplied numeric score for one layer, or None if not carried.

    ``layer_scores`` maps a layer id to its 0.0/0.5/1.0 band (Missing/Partial/
    Present). JSON object keys are strings, but an int key is tolerated too. A
    legacy input with no ``layer_scores`` returns None so the layer-cap check is
    skipped rather than firing on absent data.
    """
    scores = data.get("layer_scores")
    if not isinstance(scores, dict):
        return None
    for key in (str(layer), layer):
        if key in scores:
            try:
                return float(scores[key])
            except (TypeError, ValueError):
                return None
    return None


def _validate_run_id_match(data: FinalizeInput, ctx: JsonDict) -> None:
    """Both artifacts must be from the same run (torn-write detection).

    Only enforced when *both* carry a run_id: a legacy artifact missing the
    stamp still finalises (backward compat). A disagreement means the
    finalize-input was authored against a different run-context than the one on
    disk - a torn write finalize must refuse.
    """
    in_id = data.get("run_id")
    ctx_id = ctx.get("run_id")
    if in_id and ctx_id and in_id != ctx_id:
        raise FinalizeValidationError(
            f"run_id mismatch (torn write): finalize-input run_id {in_id!r} != "
            f"run-context run_id {ctx_id!r}; refusing to reconcile artifacts from "
            "different runs"
        )


def _validate_action_conditions(data: FinalizeInput, ctx: JsonDict) -> None:
    """Every action ``condition`` must be one this run's level result lists (#747), and rank 1
    holds the next Step's blocker action (``lib/report/blocker_actions.py``, #1646)."""
    errors = condition_errors(data.get("actions"), ctx.get("level")) + slot_one_errors(data.get("actions"), ctx)
    if errors:
        raise FinalizeValidationError("; ".join(errors))


def _validate_hotspot_actions(data: FinalizeInput, ctx: JsonDict) -> None:
    """Every hotspot_actions key must be a real top hotspot from run-context.

    A path the LLM invented (not in ``stats_summary.top_hotspots``) is a
    fabricated map: the error names the offending path so the cause is obvious.
    """
    hotspot_actions = data.get("hotspot_actions", {})
    if not isinstance(hotspot_actions, dict):
        return
    stats_summary = ctx.get("stats_summary")
    top = stats_summary.get("top_hotspots", []) if isinstance(stats_summary, dict) else []
    known = {p for h in top if isinstance(h, dict) and (p := h.get("path"))}
    for path in hotspot_actions:
        if path not in known:
            raise FinalizeValidationError(
                f"hotspot_actions references {path!r}, which is not a top hotspot "
                f"in run-context.json (stats_summary.top_hotspots). "
                f"Known hotspots: {sorted(known)}"
            )


def _validate_layer6_cap(data: FinalizeInput, ctx: JsonDict) -> None:
    """Layer 6 cannot exceed Partial without complete mutation evidence.

    The rule lives in ``lib.testing.mutation_cap.layer6_cap_violation``: Present is
    refused when mutation did not run, or ran with every group stopped at the
    budget. A legacy input carrying no ``layer_scores`` is exempt.
    """
    violation = layer6_cap_violation(ctx, _layer_score(data, 6))
    if violation:
        raise FinalizeValidationError(violation)


def _evidence_layer(entry: object) -> int | None:
    """The layer an evidence entry cites, or None when it names no layer 0-8."""
    if not isinstance(entry, dict):
        return None
    layer = entry.get("layer")
    if isinstance(layer, bool) or not isinstance(layer, int) or not 0 <= layer <= 8:
        return None
    return layer


def _validate_evidence(data: FinalizeInput, repo_root: Path) -> list[JsonDict]:
    """Re-check the input's ``evidence`` list against the repository (#362).

    The scorer is a model, and the facts it cites ("docs/guide.md is absent",
    "no workflow calls scripts/check-x.sh") are checked again here with the
    deterministic ``lib.report.evidence_check``, each ``path`` resolved against
    ``repo_root`` (the parent of ``.assess/``). Grouped by ``layer``:

    - every entry of a layer rejected: the verdict rests on nothing true, so
      finalize refuses, naming each rejected entry by kind, path and needle;
    - some entries of a layer rejected (a mixed layer): the verdict still rests
      on a verified fact, so finalize proceeds, and the rejected entries are
      returned for the caller to print as warnings.

    An input with no ``evidence`` key is accepted unchecked, as an input with
    no ``layer_scores`` skips the Layer 6 cap. A malformed list (not a list, or
    an entry naming no layer 0-8) cannot be attributed to a verdict, so it
    fails closed. An entry that names its layer but is otherwise malformed
    (unknown kind, missing path or needle) is one the library rejects, so it
    counts as a rejected entry of that layer under the rule above.
    """
    if "evidence" not in data:
        return []
    entries = data["evidence"]
    if not isinstance(entries, list):
        raise FinalizeValidationError(
            "evidence must be a list of entries "
            f"({{layer, kind, path[, needle]}}), got {type(entries).__name__}"
        )
    for entry in entries:
        if not isinstance(entry, dict):
            raise FinalizeValidationError(f"evidence entry {entry!r} is not an object")
        if _evidence_layer(entry) is None:
            raise FinalizeValidationError(
                f"evidence entry {describe(entry)} names no layer 0-8 "
                f"(layer={entry.get('layer')!r})"
            )
    result = check_evidence(repo_root, entries)
    verified_layers = {_evidence_layer(e) for e in result["evidence"]}
    unsupported = [e for e in result["evidence_rejected"] if e["layer"] not in verified_layers]
    if unsupported:
        named = "; ".join(
            f"layer {e['layer']}: {describe(e)} ({e['reason']})" for e in unsupported
        )
        raise FinalizeValidationError(
            f"a layer verdict rests only on rejected evidence: {named}. "
            "Correct the verdict or its evidence, then re-run finalize."
        )
    return result["evidence_rejected"]


def _validate_finalize_input(
    data: FinalizeInput, ctx: JsonDict, *, repo_root: Path
) -> list[JsonDict]:
    """Run every finalize invariant. Raises FinalizeValidationError on the first
    violation, before any write - so a bad input reaches nothing.

    Returns the rejected evidence entries of mixed layers, which do not block
    finalize but are reported as warnings.
    """
    _validate_run_id_match(data, ctx)
    _validate_hotspot_actions(data, ctx)
    _validate_action_conditions(data, ctx)
    _validate_layer6_cap(data, ctx)
    return _validate_evidence(data, repo_root)


def finalize_run(*, assess_dir: Path, repo_root: Path | None = None) -> None:
    """Read finalize-input.json, validate it against run-context.json, apply it
    to log.md and hotspot pages, then delete the input file.

    Fail-closed: run-context.json is read and every invariant checked *before*
    any write, including the re-check of any ``evidence`` list against the
    repository root (``repo_root``; the parent of ``assess_dir`` when omitted,
    which is right only for a whole-repo run). Any violation raises
    ``FinalizeValidationError`` and nothing is written.
    """
    input_path = _locate_input(assess_dir)
    data: FinalizeInput = json.loads(input_path.read_text(encoding="utf-8"))
    ctx = _load_run_context(assess_dir)
    root = assess_dir.parent if repo_root is None else repo_root
    tolerated = _validate_finalize_input(data, ctx, repo_root=root)
    if errors := disclosure_errors(ctx.get("headline"), assess_dir / "assess-report.md"):
        raise FinalizeValidationError("; ".join(errors))
    target = _log_target(assess_dir, ctx.get("run_id") or data.get("run_id"))
    _validate_no_earlier_same_date_placeholders(assess_dir, target)
    _finalize_log(
        assess_dir,
        target=target,
        top_action=data["top_action"],
        readiness=as_headline(ctx.get("headline"))["summary"],
    )
    _finalize_hotspot_actions(assess_dir, hotspot_actions=data.get("hotspot_actions", {}))
    actions = data.get("actions")
    if isinstance(actions, list) and actions:
        written = _write_actions_contract(assess_dir, actions, run_id=ctx.get("run_id"), held=slot_one_condition(ctx))
        for w in done_when_warnings(written):  # the card's Done when lint, on what was written
            print(f"finalize: warning: {w}", file=sys.stderr)
    # The core worded the card before this run's Top 3 existed: name its first open action now.
    card_warning = refresh_card(assess_dir)
    if card_warning:
        print(f"finalize: warning: {card_warning}", file=sys.stderr)
    for e in tolerated:
        print(
            f"finalize: warning: layer {e['layer']} evidence rejected, verdict kept on "
            f"its verified entries: {describe(e)} ({e['reason']})",
            file=sys.stderr,
        )
    # The shipped badge stays deterministic: assess_core wrote it from the
    # headline (the Step and the verified tally). Finalize never rewrites it.
    # Clean up: the input file is consumed - delete from both the cache and
    # the legacy in-tree location so a stale copy can't leak into a commit.
    try:
        input_path.unlink()
    except OSError:
        pass
    legacy = assess_dir / "finalize-input.json"
    if legacy != input_path and legacy.exists():
        try:
            legacy.unlink()
        except OSError:
            pass


def drop_unfinalized_entry(*, assess_dir: Path, run_id: str) -> None:
    """Replace the never-finalized log entry stamped ``run_id`` with a tombstone.

    The supported way out of the earlier-same-date refusal: the entry's own
    run-context has been overwritten, so it can never be finalized, and deleting
    it by hand breaks the chain for every later entry. The entry becomes a
    one-line chained note (no heading, no stamp, no placeholders) so the log
    still records that the run existed; the chain is recomputed from there. A
    finalized entry is history and is refused.
    """
    idx = find_log_entry(assess_dir, run_id)
    if idx is None:
        raise FinalizeValidationError(f"log.md has no entry stamped run_id={run_id}")
    content = read_log_entries(assess_dir)[idx]
    if not log_entry_owns_span(content, run_id):
        raise FinalizeValidationError(
            f"log.md entry run_id={run_id} shares its span with log history written "
            "before the integrity chain existed; dropping it would drop that history "
            "too. Leave it in place."
        )
    if not log_entry_is_unfinalized(content):
        raise FinalizeValidationError(
            f"log.md entry run_id={run_id} is finalized; finalized entries are history "
            "and are not removed"
        )
    day = log_entry_date(content) or "unknown date"
    tombstone = (
        f"> Dropped run {run_id} ({day}): never finalized, its run-context was "
        "superseded; removed with assess_finalize.py --drop-entry.\n\n---\n"
    )
    rewrite_log_entry(assess_dir, idx, tombstone)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="assess_finalize.py", description="Fill the placeholders the /assess core left for the model."
    )
    parser.add_argument("repo_root", type=Path)
    parser.add_argument(
        "--scope", type=Path, metavar="SUBDIR", action="append",
        help="The --scope values the core run took: finalize then reads and writes .assess/<slug>/.",
    )
    parser.add_argument("--drop-entry", metavar="RUN_ID")
    args = parser.parse_args(argv)
    repo_root = args.repo_root.resolve()
    try:
        _, _, slug = resolve_scope(repo_root, args.scope)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    assess_dir = assess_dir_for(repo_root, slug)
    try:
        if args.drop_entry is not None:
            drop_unfinalized_entry(assess_dir=assess_dir, run_id=args.drop_entry)
        else:
            finalize_run(assess_dir=assess_dir, repo_root=repo_root)
    except FinalizeValidationError as e:
        # Fail-closed: a violated invariant means finalize wrote nothing. Name
        # the specific violation and exit non-zero so the run surfaces it.
        print(f"finalize refused: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
