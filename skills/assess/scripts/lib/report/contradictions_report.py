"""The report line the ``instruction_contradictions`` block gives (#1895, part of #1850).

``contradictions_line(block)`` returns one line for an available block, ``""`` for an
unavailable or absent one, and for one that compared nothing (no file read or no rule
tagged), so an empty run never reads as "none found". With pairs it names each pair (up to ``SHOWN``, then how many
more) as the subject and both sides as ``path:line``; with none it says how many rules in
how many files were compared. Either way it names ``/doc-contradictions`` as the pass for
what this one cannot see: paraphrase, rules with no code span, and a document against the
code. ``assess_report.render_report`` adds the line under the cross-practice findings. No
maturity-model row reads it: it has no Step effect. Tests: ``tests/test_contradictions_report.py``.
"""
from __future__ import annotations

from typing import Any, Final

SHOWN: Final = 5
BACKSTOP_NOTE: Final = ("Rules that disagree in other words, rules with no code span, and "
                        "documents that disagree with the code need `/doc-contradictions`.")


def _side(side: Any) -> str:
    return f"`{side.get('path')}:{side.get('line')}` ({side.get('modality')})"


def contradictions_line(block: Any) -> str:
    """The opposite-rules line for an ``instruction_contradictions`` block, or ``""``."""
    if not isinstance(block, dict) or block.get("available") is not True:
        return ""
    pairs = [p for p in block.get("pairs") or [] if isinstance(p, dict)
             and isinstance(p.get("a"), dict) and isinstance(p.get("b"), dict)]
    total = block.get("pairs_total")
    total = total if isinstance(total, int) and total >= len(pairs) else len(pairs)
    rules, files = block.get("rules_tagged", 0), block.get("files_considered", 0)
    if not pairs and (not rules or not files):
        return ""  # nothing was compared, so "none" would misread an empty run
    if not pairs:
        return (f"**Opposite rules in instruction files:** none among {rules} "
                f"bare {'rule' if rules == 1 else 'rules'} (no qualifier, a code span) in {files} "
                f"{'file' if files == 1 else 'files'} that load together. {BACKSTOP_NOTE}")
    listed = "; ".join(f"{p.get('subject')}: {_side(p['a'])} against {_side(p['b'])}"
                       for p in pairs[:SHOWN])
    more = f"; and {total - SHOWN} more" if total > SHOWN else ""
    noun = "pair" if total == 1 else "pairs"
    return (f"**Opposite rules in instruction files:** {total} {noun} of rules that load "
            f"together and say opposite things about one subject: {listed}{more}. Check whether "
            f"both rules apply in the same situation; if they do, keep the one you mean. "
            f"{BACKSTOP_NOTE}")
