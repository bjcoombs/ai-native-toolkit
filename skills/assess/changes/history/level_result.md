# `LEVEL_RESULT_VERSION` history

The version history of `LEVEL_RESULT_VERSION` in `skills/assess/scripts/lib/scoring/level_tally.py`, newest entry first.
The release PR's `make fold` writes each new entry at the top from the notes in
[`skills/assess/changes/`](../README.md).

<!-- make fold writes each new entry below this line, newest first. -->

6 (5.1.0 release): one change since 5.
- issue #1790, each `hazards[]` entry gains `where` when the hazard's own block locates it: the
  write-scoped agent jobs (`<path> job <job> (write scopes: ...)`), the instruction-rewrite
  workflow files, or the `ci_hazards` files behind that hazard, the first two joined by `; ` and
  the rest as `and N more`. Absent when no source is located. Counts-only drops it. Nothing
  else moves.

5 (5.0.0 release): 14 changes since 4.
- declines and Step-blocking hazards (issue #828): a condition a decline record covers reads
  `declined` (never met, never counted, never holding a gate), and `declined[]` (`{id, source}`)
  lists them when any applies. A hazard condition carries `blocks` (its Step gate) when the model
  names one; while it is met the gate does not hold, with a blocker `{kind: "gate", gate,
  condition, state: "met", polarity: "hazard"}`. `hazards[]` (`{id, fix, gate?}`) lists each met
  hazard apart from the tally, with the check manifest's fix. The tally is unchanged.
- a row made only of hazards is never listed as fully in place, which changes `in_place` for
  every repository.
- `level_tally.SOURCE_TAGS` (issue #846) gives the `hooks_disabled` decline source the agent
  tags: a record of disabled hook files covers only the conditions it lists that carry
  `agent_context` or `agent_runtime`, which in the default model is `layer-8-agent-ops.2`.
- `level_tally.SOURCE_TAGS` (issue #851): a decline record from a scoped source covers only
  conditions carrying one of its tags. A `copilot_opt_out` record has none, so it never sets a
  condition `declined`; the headline shows it as a DECLINED badge with no condition set aside.
- a met condition may carry `evidence` (#855): the evidence-only practices an evidence block
  adds to it, strongest first. Today only the tests-run-in-CI condition (a criterion on
  `ci_checks.enforced_check_runs`, `layer-5-ci.1` in the default model) takes the
  `behaviour_pins` practices. Present only on a met condition with a non-empty list; the
  tally, counted and listed ids, states, grades and Steps are unchanged. Additive.
- the review condition (a criterion on `review_evidence.present`, `layer-7-review.1` in the
  default model) takes the `review_rules` arms as `evidence` while it is met (#856). The
  tally, counted and listed ids, states, grades and Steps are unchanged. Additive.
- a condition may carry `source` (#1274): the base model (`default`, the profile name or the
  `--levels` file name) or the practice pack its row came from. It is present only when a
  `--pack` adds `[[rows]]` to the model, and then on every condition. Additive: a result
  without a pack row is unchanged.
- the result gains `in_place` (#1334): the practices already in place, in model order, each
  `{row, level, top, gates, why?}`. A row is listed when every condition of it holds (`top`, at
  its top level; a hazard condition holds when it reads unmet) or when a gate of a Step already
  held reads it (`gates`, the gate ids once each). `why` is the condition at `level`'s why,
  dropped from counts-only output like the conditions' own. Only counted, met conditions make a
  row `top`: one not measured, excluded, unmet or only listed (config-only, declared, demoted)
  keeps it out. `step`, `next_step` and the tally are unchanged.
- a not-measured CI gate (`ci_checks.enforced_check_runs`) or coverage gate
  (`coverage_gate.enforced_meets_minimum`) condition reports its block's `enforced_basis` token
  as its `reason` (`included_jobs`, `ci_includes_unresolved`, `unknown_trigger`, ...), where it
  read `no_value` (issue #1350), so fleet views split the not-measured count by cause. The
  secrets guard's level 1 condition reads not measured `ci_includes_unresolved` on an unread
  GitLab include, and a counts-only row keeps its level 2 reason code.
- the result gains `ceiling_step` and `held_above` (#1374). `ceiling_step` is the highest Step
  whose gates all hold once `next_step`'s blocking gates are met, every Step between held too;
  null when `next_step` is null. `held_above` lists the ids of the gates above the current Step
  that already hold, once each, in Step order; empty when none do. Both read gates only, so
  `step`, `next_step` and the tally are unchanged.
- a condition reads `not_applicable` with a `reason` and no `disposition` when a criterion
  signal's sibling `<leaf>_reason` is in `level_tally.NOT_APPLICABLE_REASONS` (issue #1407):
  `fewer_than_two_systems` and `no_configured_gates`. It is never counted, is not in
  `not_measured[]`, and never holds a gate. Any other reason code keeps `not_measured`.
- the result gains `evidence_coverage` (#1642): `covered`, the evidence classes (`static`,
  `runtime`, `practice`) a condition read a value of, and `not_covered`, every other class as
  `{evidence_class, reason}`, with the first not-measured reason among its conditions,
  `no_condition` or `not_read`. Each condition gains `evidence_classes`, derived from its
  criteria's input classes through one table (`lib/scoring/evidence_classes.py`): source control
  is `static` (`ci_executed` included, since the scan reads the CI file, not a run), the
  execution artifact `runtime`, and platform reads `practice`. Both are tokens, kept in
  counts-only output. States, grades, the tally and the Step are unchanged.
- issue #1643: a condition's `evidence_classes` also reads each criterion's `eq_signal`
  operand, so a condition comparing two signals of different classes names both. No condition
  of a shipped model uses `eq_signal`, so no shipped result moves.
- issue #1746, a level result gains `instruction_gaps` while the next Step's instructions gate is
  unmet: one entry per criterion that does not hold or was not measured, and for claims that do
  not hold one per printable location, at most five, `{criterion, actual?, limit, file?, line?}`
  (`lib/scoring/instruction_gaps.py`). No condition, tally or Step changes.

4 (4.0.0 release): three changes since 3.
- each result gains `tags` (#940): one row per truth tag, every tag of `TRUTH_TAGS` in that
  order, with `conditions`, `countable` (by grade, not a hazard), `set_aside` (countable and
  excluded by the owner or declined), `met` and `measured` (the headline strip cell's, one
  tally), `not_measured` (`{id, reason}`) and `countable_not_measured` (its countable subset,
  which says why a row has no share). Additive: no key moves, and a reader treats a result
  without `tags` as written before them.
- Steps read gates only (issue #1083): `next_step` drops `threshold`, and a blocker is always
  `kind: "gate"`; the `threshold` kind and its `threshold` and `met` fields are gone.
  Breaking: a reader of the threshold blocker finds none.
- a condition may carry `disposition: "demoted_by_exit_rule"` (#1086): the fleet exit
  rule demoted it, so it keeps its state and is listed, never counted. Only `fleet.py`
  sets the model's `demoted` ids (`with_demotions`), which every fleet result of the run
  reads; a gate condition is never demoted, so no Step moves. `/assess` results are unchanged.

3 (3.0.0 release): three changes since 2.
- a condition may carry ``polarity: "hazard"``, and a hazard is never counted (#843).
- owner exclusions add the optional ``excluded`` list and the condition and blocker
  fields ``disposition`` and ``exclusion_kind`` (#910); results without exclusions are
  unchanged.
- each condition may carry `why`, the check manifest whys of its criteria joined by one
  space (#939); absent for a criterion with no manifest entry. Additive: no key moves.
