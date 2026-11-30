"""The ``doc_staleness.modularity`` block: how much code sits under a module base doc.

A base doc in a directory with code documents that module. ``modularity_block``
reports the code directories holding one over all code directories
(``base_doc_dir_ratio``, the headline) and the size-weighted share of code files under
any base doc (``base_doc_coverage_when_present``).
``lib.docs.doc_staleness`` calls it and places the block in ``doc_staleness.modularity``.
Tests: ``tests/test_doc_modularity.py``.
"""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict


class DocModularity(TypedDict):
    module_dir_count: int
    module_dirs_with_base_doc: int
    base_doc_dir_ratio: float
    base_doc_coverage_when_present: float
    code_file_count: int
    large_repo: bool


# A repo at or above this many hand-written code files is "large" enough that
# missing modular base docs is a navigability gap rather than needless overhead.
LARGE_REPO_CODE_FILES = 40


def modularity_block(
    code_files: list[Path], base_doc_dirs: dict[Path, Path],
    code_dirs: set[Path], pct_code_under_base: float,
) -> DocModularity:
    """The size-weighted modularity coverage block."""
    # Modularity coverage is *size-weighted*: a 200-file service without a base
    # doc is a real navigability gap, a 3-file utility dir without one isn't.
    # Counting every code-containing directory equally (the un-weighted ratio
    # below) penalises nested internal dirs (`services/<x>/internal/`,
    # `adapters/persistence/`) the same as top-level service roots and pushes
    # the headline to near-zero on any non-trivial repo. The weighted ratio is
    # the fraction of *code* (by file count) sitting under a base doc - identical
    # to `pct_code_under_base_doc`. Both are reported so the denominator stays
    # auditable.
    # Numerator and denominator both count code directories only: a base doc in
    # a directory with no code (`docs/`, `agents/`) documents no module, and
    # counting it let the ratio exceed 1.0 and move when a README did.
    module_dirs_with_base = len(code_dirs & base_doc_dirs.keys())
    module_dir_count = len(code_dirs)
    base_doc_dir_ratio = module_dirs_with_base / module_dir_count if module_dir_count else 0.0
    # `pct_code_under_base` reaches 1.0 whenever a single root-level base doc
    # (a top README) is an ancestor of every code file - it does NOT mean every
    # module is documented. Reported as `base_doc_coverage_when_present` so it
    # is never misread as headline coverage; `base_doc_dir_ratio` (fraction of
    # code-containing dirs that actually hold a base doc) is the headline.
    return {
        "module_dir_count": module_dir_count,
        "module_dirs_with_base_doc": module_dirs_with_base,
        # Headline first: fraction of code-containing dirs with a base doc.
        "base_doc_dir_ratio": round(base_doc_dir_ratio, 3),
        "base_doc_coverage_when_present": round(pct_code_under_base, 3),
        "code_file_count": len(code_files),
        "large_repo": len(code_files) >= LARGE_REPO_CODE_FILES,
    }
