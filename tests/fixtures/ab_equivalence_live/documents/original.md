---
name: invented-release-note
description: Write a release note from a list of merged changes.
---

# Release note writer

Given a list of merged changes, write a release note.

1. Group the changes under three headings in this order: Added, Fixed, Removed. Omit a heading with no changes.
2. Start each line with the change's PR number in square brackets, for example `[#12]`.
3. Rewrite each title in the past tense.
4. If any change is labelled `breaking`, put a line starting `BREAKING:` above the headings that names the change.
5. Never mention contributor names.
6. End the note with the line `Full list: CHANGES.md`.
