"""The run-context and file shapes a lens writes (``lib/lenses.py``, ``assess_lens.py``, #1698).

``LensStamp`` is the ``lens`` key of a lens's ``run-context.json``; ``LensManifest`` is its
``lens.json``, the stamp with the model version and the files in the lens's directory. Neither field
enters the ``level`` block, ``prior-level.json`` or the fleet history keys.
"""
from __future__ import annotations

from typing import TypedDict

__all__ = ["LensManifest", "LensStamp"]


class LensStamp(TypedDict):
    lens: str  # the lens name, its file stem under skills/assess/lenses/
    lens_version: str  # the lens's own counter, "lens-<name>-<n>"


class LensManifest(LensStamp):
    levels_version: str  # the model version the lens scored, as the level block records it
    files: list[str]  # the files in the lens's directory after the write, relative to it, sorted
