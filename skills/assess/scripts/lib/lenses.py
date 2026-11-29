"""The ``lens`` TOML: one report shape composed only of objects that already exist (#1698, part of #1675).

A lens is a file ``skills/assess/lenses/<name>.toml`` (``LENSES_DIR``; the stem is its name,
``^[a-z][a-z0-9_-]*$``) holding exactly the keys of ``LENS_KEYS``:

```toml
lens_version = "lens-handover-2"    # the lens's own counter; never a model version
model = "handover"                  # "default" or a shipped profile (lib/profiles.py)
packs = []                          # optional: the practice packs it layers, by name, in order
headline_kind = "readiness"         # lib/headline_kinds.HEADLINE_KINDS
sections = ["card", "in_place", "capability", "catalogue_coverage", "diagrams", "metrics", "keyhole",
            "structure_drift", "changes", "measured"]   # from SECTION_IDS, card first
disclosures = ["unmeasured_not_met", "model_scope"]      # lib/headline_kinds.DISCLOSURES ids
```

Rules, each checked by ``parse_lens`` at load and raised as ``LensError`` naming the fix:

- the key set is closed: an unknown key fails, and a lens has no inheritance, so ``extends``,
  ``inherits``, ``base`` or ``include`` fails with its own message;
- ``model`` is ``default`` or a shipped profile name; a lens never names a ``--levels`` file,
  and never edits the model, so the levels validator and ``levels_version`` stay as they are;
- ``headline_kind`` passes ``headline_kinds.require_kind``, so an unknown kind fails at load;
- ``sections`` are ids of ``SECTION_IDS``, the fixed menu of code renderers in
  ``assess_report.SECTION_RENDERERS``, each once, opening with ``card`` (the top card comes
  before any ``## `` heading) and closing with ``measured`` when it is named (the appendix
  follows the report's closing note); an unknown id fails at load;
- ``disclosures`` are ``headline_kinds.DISCLOSURES`` ids, each once, holding every id the kind
  carries (``KIND_DISCLOSURES``): a lens adds a disclosure but never drops one;
- ``lens_version`` starts ``lens-``, so it never reads as a model version (``default-``,
  ``profile-``); edit it by hand when the lens's layout changes;
- ``packs`` are pack names (``lib/packs.py``), each once.

``lens_choice(lens, packs)`` is the ``profiles.ModelChoice`` the lens scores: its model through
``profiles.single_repo_choice`` (so ``check_profile`` and the profile verdict words hold, and
``GENERIC_READY_WORDS`` read for the default), with ``packs`` layered, which must be the
lens's packs by name and in order; a ``step`` lens over a model with no Steps fails here.

Each lens writes under its own directory, ``lens_dir(assess_dir, name)`` =
``<assess_dir>/lenses/<name>/`` (``assess_lens.py``), and each output there carries
``lens_stamp(lens)``: the ``lens`` key of its ``run-context.json`` and its ``lens.json``
(``run_context_types_lens``). The stamp never enters the ``level`` block, the
``prior-level.json`` record or the fleet history keys. Tests: ``tests/test_lenses.py``.
"""
from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from lib.card_facts import top_step
from lib.headline_kinds import DISCLOSURES, KIND_DISCLOSURES, HeadlineKind, HeadlineKindError, require_kind
from lib.packs import Pack
from lib.profiles import ModelChoice, ProfileError, profile_names, single_repo_choice
from lib.run_context_types_lens import LensStamp
from lib.scoring.level_signals import signal_path_validator
from lib.scoring.levels import PathValidator
from lib.scoring.signal_grades import DEFAULT_LEVELS

__all__ = ["LENS_KEYS", "LENSES_DIR", "SECTION_IDS", "Lens", "LensError", "lens_choice", "lens_dir", "lens_names",
           "lens_path", "lens_stamp", "load_lens", "parse_lens"]

LENSES_DIR = DEFAULT_LEVELS.parent.parent / "lenses"

# The report's fixed menu of sections, in the order the default report renders them; each id is a
# code renderer in assess_report.SECTION_RENDERERS (tests/test_report_sections.py pins the two equal).
SECTION_IDS = ("card", "in_place", "capability", "catalogue_coverage", "diagrams", "metrics", "keyhole", "structure_drift",
               "changes", "measured")

LENS_KEYS = frozenset({"lens_version", "model", "packs", "headline_kind", "sections", "disclosures"})
_OPTIONAL = frozenset({"packs"})
# Keys that would make a lens inherit from another: refused with their own message.
_INHERITANCE = frozenset({"extends", "inherits", "base", "include"})
_NAME = re.compile(r"^[a-z][a-z0-9_-]*$")
_PACK_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_VERSION = re.compile(r"^lens-[a-z0-9][a-z0-9_.-]*$")


class LensError(ValueError):
    """A lens file that breaks a rule of the format, or a lens its run cannot score."""


@dataclass(frozen=True)
class Lens:
    """A loaded lens: what it composes, and its own version."""

    name: str
    lens_version: str
    model: str  # "default" or a shipped profile name
    packs: tuple[str, ...]
    headline_kind: HeadlineKind
    sections: tuple[str, ...]
    disclosures: tuple[str, ...]


def lens_names() -> tuple[str, ...]:
    """The shipped lens names, sorted."""
    return tuple(sorted(p.stem for p in LENSES_DIR.glob("*.toml")))


def lens_path(name: str) -> Path:
    """The file of lens ``name``; ``LensError`` naming the shipped lenses otherwise."""
    if name not in lens_names():
        raise LensError(f"unknown lens {name!r}; the lenses are: {', '.join(lens_names())}")
    return LENSES_DIR / f"{name}.toml"


def _strings(name: str, key: str, value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise LensError(f"lens {name}: {key} must be a list of strings")
    seen: set[str] = set()
    for v in value:
        if v in seen:
            raise LensError(f"lens {name}: {key} names {key.rstrip('s')} {v!r} twice")
        seen.add(v)
    return tuple(value)


def _sections(name: str, value: object) -> tuple[str, ...]:
    sections = _strings(name, "sections", value)
    for section in sections:
        if section not in SECTION_IDS:
            raise LensError(f"lens {name}: unknown section {section!r}; the sections are: {', '.join(SECTION_IDS)}")
    if not sections or sections[0] != "card":
        raise LensError(f"lens {name}: the first section must be 'card', the top card before any heading")
    if "measured" in sections[:-1]:
        raise LensError(f"lens {name}: 'measured', the report's appendix, must be the last section")
    return sections


def _disclosures(name: str, kind: HeadlineKind, value: object) -> tuple[str, ...]:
    ids = _strings(name, "disclosures", value)
    for d in ids:
        if d not in DISCLOSURES:
            raise LensError(f"lens {name}: unknown disclosure {d!r}; the disclosures are: {', '.join(DISCLOSURES)}")
    dropped = [d for d in KIND_DISCLOSURES[kind] if d not in ids]
    if dropped:
        raise LensError(f"lens {name}: headline kind {kind} carries {', '.join(KIND_DISCLOSURES[kind])}; "
                        f"the lens drops {', '.join(dropped)}")
    return ids


def parse_lens(name: str, data: Mapping[str, object]) -> Lens:
    """The lens ``name`` from its parsed TOML; ``LensError`` naming the first rule it breaks."""
    for key in data:
        if key in _INHERITANCE:
            raise LensError(f"lens {name}: unknown key {key!r}; a lens has no inheritance, so name its model, "
                            "packs, sections and disclosures in full")
        if key not in LENS_KEYS:
            raise LensError(f"lens {name}: unknown key {key!r}; the keys are: {', '.join(sorted(LENS_KEYS))}")
    for key in sorted(LENS_KEYS - _OPTIONAL):
        if key not in data:
            raise LensError(f"lens {name}: missing key {key!r}")
    version = data["lens_version"]
    if not isinstance(version, str) or not _VERSION.match(version):
        raise LensError(f"lens {name}: lens_version {version!r} must start 'lens-', so it never reads as a "
                        "model version")
    model = data["model"]
    models = ("default", *profile_names())
    if model not in models or not isinstance(model, str):
        raise LensError(f"lens {name}: unknown model {model!r}; a lens names one of: {', '.join(models)}")
    try:
        kind = require_kind(data["headline_kind"])
    except HeadlineKindError as e:
        raise LensError(f"lens {name}: {e}") from e
    packs = _strings(name, "packs", data.get("packs", []))
    for pack in packs:
        if not _PACK_NAME.match(pack):
            raise LensError(f"lens {name}: packs names {pack!r}; a pack is named as its [pack] name says")
    return Lens(name=name, lens_version=version, model=model, packs=packs, headline_kind=kind,
                sections=_sections(name, data["sections"]),
                disclosures=_disclosures(name, kind, data["disclosures"]))


def load_lens(path: Path) -> Lens:
    """The lens in ``path``, named by its stem; ``LensError`` on a bad name, TOML or rule."""
    if not _NAME.match(path.stem):
        raise LensError(f"{path.name}: the lens name {path.stem!r} must match {_NAME.pattern}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise LensError(f"{path.name}: {e}") from e
    return parse_lens(path.stem, data)


def lens_choice(lens: Lens, packs: Sequence[Pack] = (), validator: PathValidator | None = None) -> ModelChoice:
    """The model choice ``lens`` scores, ``packs`` layered; ``LensError`` when ``packs`` are not
    the lens's by name and order, the model is refused, or a ``step`` lens has no Steps."""
    passed = [p["name"] for p in packs]
    if passed != list(lens.packs):
        raise LensError(f"lens {lens.name} names the packs {', '.join(lens.packs) or 'none'}; pass --pack for each, "
                        f"in that order (passed: {', '.join(passed) or 'none'})")
    try:
        choice = single_repo_choice(None if lens.model == "default" else lens.model, None,
                                    validator or signal_path_validator(packs), packs)
    except ProfileError as e:
        raise LensError(f"lens {lens.name}: {e}") from e
    if lens.headline_kind == "step" and top_step(choice.model) is None:
        raise LensError(f"lens {lens.name}: headline kind step needs a model with Steps; {choice.label} defines none")
    return choice


def lens_dir(assess_dir: Path, name: str) -> Path:
    """Where lens ``name`` writes: ``<assess_dir>/lenses/<name>/``."""
    return assess_dir / "lenses" / name


def lens_stamp(lens: Lens) -> LensStamp:
    """The stamp each output of ``lens`` carries."""
    return {"lens": lens.name, "lens_version": lens.lens_version}
