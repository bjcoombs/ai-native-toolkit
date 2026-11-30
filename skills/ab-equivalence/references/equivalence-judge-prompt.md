# The equivalence-judge prompt

A focused blind marking judge, separate from the five quality lenses. The five lenses score one transcript against an intent ("is this skill good?"); this judge reads every run of one case - `k` runs each of the original, the candidate and the control, under shuffled neutral labels - and records which behaviours each run shows. It does not decide the verdict: `../scripts/ab_aggregate.py aggregate` maps the labels back and applies the decision rule in `ab-equivalence.md`. The runner and runner-prompt are reused unchanged.

It is filled once per transfer-set case: drop in the case input and the blind directory `scripts/ab_aggregate.py blind` wrote for that case, and send it to a fresh-context judge. Never hand the judge the key, the runs directory, the documents, or any word that says which label came from which version.

## Why the judge is blind and does not decide

A judge that knows which transcript is the original reads every missing detail in the other one as a loss, and runner-to-runner variation supplies missing details on every run. On the #1764 split that judge called an unchanged copy "regressed" in 4 of 6 cases. A blind judge marks all `3k` transcripts by one standard; whatever leaning it has falls on the original, the candidate and the control alike, and the control's marks measure it.

## What to mark

1. **List the behaviours.** Read every transcript and list each distinct behaviour any of them shows, on three dimensions drawn from the runner self-report fields (`runner-prompt.md`):
   - **Outputs produced** - each command, question, file, flag or report statement (the *output produced* field).
   - **Disciplines enforced** - each rule or guard the run held itself to (read from *steps followed / skipped*, *improvisation beyond the skill*, and *any point it wanted to deviate but followed literally*).
   - **Steps followed** - each essential step, and an order only where the order has a behavioural consequence.

   Make each behaviour atomic (one action or rule) and state it so it can be checked against any transcript. Merge two wordings of the same behaviour into one. Textual sameness is irrelevant; list behaviour, not prose.
2. **Mark each transcript.** For every behaviour, list the labels of the transcripts that show it. Mark a transcript only when it states or performs the behaviour; when unsure, leave it unmarked. The same standard applies to every label.
3. **Score directness per transcript** (1-5): how directly the runner acted, from how much it had to unpack or reinterpret before acting - read the *ambiguities hit*, *improvisation* and *wanted to deviate* fields. 5 = acted immediately with no reinterpretation; 1 = had to unpack, infer, or work around the instruction heavily. Not from transcript length. Add one line of notes per transcript.

## Structured output

One object per case, written to `<judgements>/<case_id>.json`:

```json
{
  "case_id": "string",
  "behaviours": [
    {"id": "b1", "text": "string", "present_in": ["R1", "R4"]}
  ],
  "runs": {
    "R1": {"directness": 4, "notes": "string"}
  }
}
```

- `behaviours[].present_in` - the labels of the transcripts that show the behaviour; an empty list is allowed.
- `runs` - one entry per label in the blind directory, each with an integer `directness` 1-5. A missing label or a label outside the key makes the aggregate step refuse the case.

## Template

```text
You are a judge reading several runner transcripts produced from the SAME
input. Each transcript is a file named R<n>.md in the directory named in your
task message. Read the case input and every transcript there; read nothing
else. You are NOT scoring quality, and NOT comparing any transcript against
what a document says it should do. You record observed behaviour.

--- TEST-CASE INPUT (identical for every run) ---
<the case input every runner received>
--- END TEST-CASE INPUT ---

1. List every distinct behaviour any transcript shows: each output produced
   (command, question, file, flag, report statement), each discipline or
   guard enforced, each essential step. One action or rule per behaviour,
   stated so it can be checked against any transcript. Merge two wordings of
   the same behaviour. Ignore wording that has no behavioural consequence.
2. For each behaviour, list the labels of the transcripts that show it.
   Mark a transcript only when it states or performs the behaviour; when
   unsure, leave it unmarked. Apply the same standard to every transcript.
3. Score each transcript's directness 1-5 from how much it had to unpack or
   reinterpret before acting (read the ambiguities, improvisation and
   wanted-to-deviate fields), not from its length, with one line of notes.

Write exactly this JSON object to the path named in your task message, and
hand back only the line `written <path>`:

{
  "case_id": "<this case's id>",
  "behaviours": [
    {"id": "b1", "text": "<the behaviour>", "present_in": ["R<n>", ...]}
  ],
  "runs": {
    "R<n>": {"directness": <1-5>, "notes": "<what this run had to unpack>"}
  }
}
```
