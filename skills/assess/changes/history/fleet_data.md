# `FLEET_DATA_VERSION` history

The version history of `FLEET_DATA_VERSION` in `skills/assess/scripts/lib/fleet/fleet_data.py`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

6 (5.0.0 release): 11 changes since 5.
- a repository's `next_step.blockers` may carry `polarity: "hazard"` (issue #828): the gate is
  held by a met hazard condition that names it in `blocks`, not by one of its own conditions.
- fleet-data.json gains `packs` with `fleet.py --pack FILE` (issue #1276): for each practice pack,
  in pass order, its `name`, `version` and `sha256`, `repos` (the scanned repositories) and each
  practice it adds with `met`, `measured` and `not_measured`. Absent without `--pack`, so such a
  run writes the document it wrote before. level.json gains the same `packs` roll-up.
- Each `opportunities.step_lifts` entry counts toward the Step the change reaches (issue
  #1333): the level result's `ceiling_step` when the Steps above the next one already hold
  their other gates, so a repository at Step 1 one instruction file from Step 3 counts "to
  Step 3", no longer "to Step 2". Entries gain `multi_step`, true when that Step is past the
  repositories' next Step; `one-change-away.svg` marks those bars "a multi-Step jump" and
  gives them `data-multi-step`. The same condition can now hold two entries, one per Step
  reached.
- Each repository gains `in_place` (#1334), copied from its level result: the practices in
  place with their level, `top`, gate ids and the check manifest's why, which counts-only keeps
  as the toolkit's own text. Empty for a repository not measured.
- each `opportunities.in_place` entry gains `not_measured` and `not_measured_reasons` (issue
  #1350): the scanned repositories whose level on the row is unknown, and those as `{reason,
  count}` by the reason code of the row's lowest not-measured condition. `report.md`'s "What's
  working across the fleet" lists each practice no measured repository holds at its top level as
  "not found at its top level in N measured repositories; M not measured" with the codes while any
  repository reads it unknown, and "not in place at its top level in any of the N measured
  repositories" only when none does.
- Each unit's `levels` entry gains `met` (issue #1366, part 1 of #1314): the measured
  repositories below the unit at the row's top level. With `measured` and `repos` a unit reads
  `row -> {met, measured, repos}` per maturity-model row, counts only, never a mean.
- `opportunities.in_place.at_top` (#1470) counts a repository only when its own level result
  lists the row in `in_place` with `top` (every condition counted and met), the rule its badge
  uses; a declared or config-only condition no longer puts a row at the top level fleet-wide.
- Each unit's per-row `met` (`views[].units[].levels[]`, the radar's counts) now counts a
  measured repository only when its level result lists the row in `in_place` with `top`, the
  rule `opportunities.in_place` reads (#1474), so a declared-only condition no longer reads
  as met on the radar while "What's working" leaves it out.
- `report.md`'s "What's working across the fleet" line for a practice no repository is measured
  on reads "not measured in any of the M repositories" ("in the 1 repository" for one) with the
  reason codes, where it read "not found at its top level in 0 measured repositories; M not
  measured" (issue #1683). The data is unchanged.
- `run.json` `collectors` names `core.reposync_root` where it named `core.ghsync_root`
  (issue #1717, the `/ghsync` skill renamed to `/reposync`); the revision is unchanged. A
  `--compare` against a run from before reads the pair as one collector gone and one added in
  its method note; no counted value moves.
- Step movement no longer reads an older scanner's stored scan as a repository's fall
  (issue #1816): a move on the same clean commit, without `--platform` on either run,
  counts as a rules move, and any other move sits in the grid's not-comparable row. The
  history replay leaves the Step of a repository in such an entry unmeasured, so it neither
  reaches nor loses a Step target. `fleet-data.json` keeps its shape.

5 (4.0.0 release): 14 changes since 4.
- repositories gain ``unit_rows`` (#866): under ``fleet --monorepo-units``, one row per
  monorepo unit with its ``step``, ``next_step``, ``next_blocker`` (the first gate of that Step
  that does not hold) and ``tags``; ``key`` is the unit's folder in ``--full``, its salted hash
  under ``--hash-paths``, else null. Null when the repository was not scanned by unit.
  Additive: a reader of 4 reads it.
- repository row cells gain an optional `floor` (#889): an unknown cell's confirmed low bound,
  at least 1, as `lib.levels.floor_of` reads it; absent otherwise. Additive.
- the document gains `tag_profile` (#940): one row per truth tag, in the fixed tag order, with
  `conditions`, `countable`, `repos`, `measured`, and `median`, `p25` and `p75` of the measured
  repositories' share met, read from each repository's per-tag tally (null stats when none is
  measured, never 0); null without a maturity model. Additive: a reader of 4 reads it, and a
  document without `tag_profile` reads as not measured.
- `opportunities` gains `step_lifts` (#941): the single conditions that would take the most
  repositories to their next Step, each with its row, title, gate, the Step reached and a
  repository count, ranked by count. Counts only, no repository named. Additive: readers of
  the earlier version read it, and an entry stored before it has none.
- fleet-data.json `run` gains `rules_sha256` (issue #952): the sha256 of the rules of the
  maturity model the run scored with, as `run.json` stamps it; null without `--levels` and for
  a stamp written before it. A re-scored history entry carries this run's. `run.json` also
  gains `collectors`, every core collector's `{id, revision}`. Additive.
- repositories gain ``tags`` and units a ``tags`` roll-up (#1073): the per-tag tally, the
  headline's per-tag strip per repository (null when not measured) and, per unit, "N of M
  measured" with each tag's counts summed. Additive: a reader of 4 reads it, and an entry
  without ``tags`` reads as not measured, never zero.
- Steps read gates only (issue #1083): a unit roll-up's `next_step` (`StepHold`) drops
  `threshold` and `below_threshold`, and the per-repository `next_step` drops `threshold`.
- `unit_rows[]` gains `kind` (issue #1098): `skill`, `agents`, `commands` or `package`, the
  unit's kind token, kept in counts-only output; null in rows rebuilt from scans stored
  before units had a kind. Additive: a reader of the current version reads it.
- each repository's row cells and ``opportunities.biggest_lift`` gain ``why`` (#1128): the
  check manifest's why for the criterion named by ``signal`` at its level, or null when there
  is none. Additive: no key moves, and counts-only output keeps it as the toolkit's own text.
- fleet-data.json `run` gains `managed_settings` (issue #1153): whether `fleet.py
  --managed-settings` read the managed settings of the machine that ran the fleet; false for a
  stamp without it. Additive.
- `unit_rows[]` gains `learn_from` (issue #1155): up to three sibling units of the same
  repository that already hold the unit's `next_blocker` gate, the same ecosystem and kind
  first, then by folder. Written like `key`: clear in `--full`, hashed under `--hash-paths`,
  null in plain counts-only output; empty when no sibling holds the gate. Additive.
- repositories gain `learn_from` (issue #1155): up to three measured repositories of the
  run that hold the first gate of the repository's `next_step`, by key; clear in `--full`,
  hashed under `--hash-paths`, null in plain counts-only output and for a repository not
  measured. Additive.
- `report.md`'s Opportunities section ends with a "Learn from" block listing them, and the
  unit rows' `learn_from`, where names are written (issue #1155).
- `repos.unit_rows.kind` gains its counts-only rule (token), so the publish check accepts a
  bundle whose unit rows carry a kind (#1098).

4 (3.0.0 release): two changes since 3.
- repositories gain ``step``, ``next_step`` and ``tally`` (as ``level.json`` gives them,
  owner exclusions applied) and ``exclusions``; units gain a ``step`` roll-up (#944).
  Additive: no existing key moves, so readers of 3 read the new version.
- repositories gain ``gate_blockers`` (#945): every Step gate that does not hold, as the level
  result's blocker for it, so a Step target above the next Step reads its missing gates.
  Additive.

3 (#746): ``opportunities``. Nothing else changed, so readers of 2 read 3.

1 (#703): first version. 2 (#772): the roll-up drops ``mean_share``, ``weakest`` and
``overall`` for ``lowest_level``; repositories drop ``mean_share``. Cells are unchanged.
