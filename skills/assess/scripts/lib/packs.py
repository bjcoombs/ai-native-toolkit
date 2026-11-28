"""Practice packs: the ``*.pack.toml`` format and its strict loader (#1272, part A of #1266).

A practice pack lets a team add its own checks to /assess without running code
from the assessed repository. A pack holds declarative rules only; the loader
validates them and returns a typed ``Pack``. Evaluating the rules against a
repository is the pack collector's job (#1273), not this module's.

Pack file (TOML, read with the stdlib ``tomllib``; the name ends ``.pack.toml``):

```toml
[pack]
name = "payments"          # ^[a-z][a-z0-9_]*$
version = "2026.11"        # stamped with the pack's identity
kind = "practice"          # optional: "practice" (the default) or "framework" (#1696)

[[checks]]
id = "glossary"            # ^[a-z][a-z0-9_]*$, unique in the pack
title = "Domain glossary"
why = "Agents need the domain's words before they touch the code."
exists = "docs/glossary.md"                                   # true when the path exists

[[checks]]
id = "adrs"
title = "Architecture decision records"
why = "Decisions written down outlive the people who made them."
glob_count = "docs/adr/*.md"                                  # number of matching files

[[checks]]
id = "money_type"
title = "Money type in use"
why = "Floats lose pennies."
contains = { glob = "src/**/*.py", text = "Money(" }          # files holding the literal text

[[checks]]
id = "owner_set"
title = "Service owner declared"
why = "An agent needs to know who to ask."
key_exists = { file = "service.yaml", key = "metadata.owner" }  # TOML, YAML or JSON key

[[rows]]                   # optional: practices scored over the checks (#1274)
id = "payments-glossary"
title = "Domain glossary"
scope = "team"
aggregation = "min"

  [[rows.levels]]
  level = 1
  truth = ["docs"]
  criteria = [{ signal = "pack.payments.glossary", op = "eq", value = true }]
```

Rules:

- Each check has ``id``, ``title``, ``why`` and exactly one of the four rules.
  ``contains`` matches literal text only, never a regular expression.
  ``key_exists`` names a ``.toml``, ``.yaml``, ``.yml`` or ``.json`` file and a
  dotted key with no empty segment.
- Every path and glob is relative to the assessed repository root, written with
  ``/`` in canonical form. An absolute path, a ``..``, ``.`` or empty segment
  (``./a``, ``a//b``, ``docs/``), a ``~`` path, a backslash or a control
  character is a load error, so the collector never has to normalise a path.
  The ``key_exists`` suffix match ignores case.
- Key sets are closed, as in ``lib/scoring/levels.py``: an unknown key anywhere is a load
  error naming its location. A key that would run code (``CODE_KEYS``) gets its
  own error that names the fix: express the check as one of the four rules;
  #1266 says why installed-package collectors are out of scope.
- A pack holds one or more ``[[checks]]`` or ``[[rows]]``. ``[[rows]]`` use the
  ``lib/scoring/levels.py`` row grammar and are validated by its parser at load, with two
  additions: every level declares ``truth`` (no legacy alias in a pack), and a
  ``requires`` naming a condition outside the pack is left to layering
  (``lib/pack_layering.py``, #1274), which checks it against the base model and the
  earlier packs and checks every signal path. ``guarded_by`` names a condition of the
  same pack.
- Each ``glob_count`` and ``contains`` glob is compiled at load (``glob_regex``, the
  pattern the collector matches with), so a malformed class such as ``docs/[z-a].md`` is
  a load error naming the check, never a collector failure.
- ``kind`` (#1696) marks what the pack is for, from the closed set ``PACK_KINDS``:
  ``practice`` (the default when the key is absent) is a team's or company's own practices
  and keeps the #828 behaviour, so its hazard may name ``blocks``, a Step gate of the base
  model. ``framework`` is a compliance or other non-autonomy framework, which may never
  move the Step: ``check_gate_power`` refuses any ``blocks`` in its rows, naming the pack,
  the row and the key. ``blocks`` is the only field of the pack grammar that can name a
  Step gate id (``coverage_gate``, ``ci_runs_tests``, ...): a pack defines no Steps and its
  rows can never be gate rows, since a pack row never shares a base row's id. Layering
  (``lib/pack_layering.py``) checks it again where the pack meets the base Steps. Any
  other value is a load error.
- Each check publishes its result under ``pack.<pack>.<check>`` (``signal``), a
  namespace no core signal uses.
- ``read_packs(paths)`` loads the ``--pack`` files in pass order, each with the text it was
  parsed from (``/fleet`` hands every repository a private copy of that text, #1276), and
  refuses two packs of one name; ``load_packs`` keeps the packs alone.
- ``pack_identity`` gives ``{name, version, sha256}``, the ``PackIdentity`` the run
  context's ``packs`` block and the fleet stamp's ``packs`` key record (#1273).
- ``Pack.sha256`` is the sha256 of the canonical JSON (sorted keys, no spaces,
  UTF-8) of the loaded pack: ``[pack]`` and every check's ``id``, ``title``,
  ``why`` and rule, in file order, plus the parsed rows when the pack has any
  (a pack without rows hashes as it did before #1274) and ``kind`` when it is
  ``framework`` (a practice pack hashes as it did before #1696), as
  ``lib/fleet/fleet_method.py`` hashes a model. Any change to the file's content, the prose included, changes it;
  formatting and comments do not.

Loading is a pure function of the file: it reads that one file, touches no
repository and runs nothing. Every fault raises ``PackError``.
"""
from __future__ import annotations

import hashlib
import json
import re
import tomllib
from pathlib import Path, PurePosixPath, PureWindowsPath
from collections.abc import Sequence
from typing import Any, Literal, Mapping, TypedDict

from lib.scoring.levels import LevelsError, Row, parse_levels

PACK_SUFFIX = ".pack.toml"
SIGNAL_PREFIX = "pack"
NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_KEY_PATTERN = re.compile(r"^[^.\s]+(\.[^.\s]+)*$")
KEY_FILE_SUFFIXES = (".toml", ".yaml", ".yml", ".json")

RULES = ("exists", "glob_count", "contains", "key_exists")
# Keys that would make a pack run code. Each is refused by name, with the fix.
CODE_KEYS = frozenset({"command", "run", "exec", "script", "shell", "callable", "entry_point", "python"})

_ROOT_KEYS = frozenset({"pack", "checks", "rows"})
_PACK_KEYS = frozenset({"name", "version", "kind"})
PackKind = Literal["practice", "framework"]
PACK_KINDS: tuple[PackKind, ...] = ("practice", "framework")
_CHECK_KEYS = frozenset({"id", "title", "why"}) | frozenset(RULES)
_CONTAINS_KEYS = frozenset({"glob", "text"})
_KEY_EXISTS_KEYS = frozenset({"file", "key"})


class PackError(ValueError):
    """A pack file that cannot be loaded; the message names the field at fault."""


class ExistsRule(TypedDict):
    kind: Literal["exists"]
    path: str


class GlobCountRule(TypedDict):
    kind: Literal["glob_count"]
    glob: str


class ContainsRule(TypedDict):
    kind: Literal["contains"]
    glob: str
    text: str


class KeyExistsRule(TypedDict):
    kind: Literal["key_exists"]
    file: str
    key: str


Rule = ExistsRule | GlobCountRule | ContainsRule | KeyExistsRule


class PackCheck(TypedDict):
    id: str
    title: str
    why: str
    rule: Rule
    signal: str  # pack.<pack>.<check>


class Pack(TypedDict):
    name: str
    version: str
    kind: PackKind  # "practice" unless [pack] says "framework" (#1696)
    checks: list[PackCheck]
    rows: list[Row]  # practices in the lib/scoring/levels.py grammar, layered onto the model (#1274)
    sha256: str


class PackIdentity(TypedDict):
    """What names a pack in the run context and the fleet stamp (#1273): never its checks."""

    name: str
    version: str
    sha256: str


def pack_identity(pack: Pack) -> PackIdentity:
    """``{name, version, sha256}`` of a loaded pack."""
    return {"name": pack["name"], "version": pack["version"], "sha256": pack["sha256"]}


def signal_path(pack: str, check: str) -> str:
    """The signal path a check publishes: ``pack.<pack>.<check>``."""
    return f"{SIGNAL_PREFIX}.{pack}.{check}"


def read_pack(path: Path) -> tuple[Pack, str]:
    """Read and validate one ``*.pack.toml`` file: the pack and the text it was parsed from,
    read once; raise ``PackError`` on any fault."""
    if not path.name.endswith(PACK_SUFFIX) or path.name == PACK_SUFFIX:
        raise PackError(f"{path.name}: a pack file is named '<name>{PACK_SUFFIX}'")
    try:
        text = path.read_text(encoding="utf-8")
        data = tomllib.loads(text)
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise PackError(f"cannot read pack {path.name}: {exc}") from exc
    return parse_pack(data), text


def load_pack(path: Path) -> Pack:
    """Read and validate one ``*.pack.toml`` file; raise ``PackError`` on any fault."""
    return read_pack(path)[0]


def read_packs(paths: Sequence[str | Path]) -> list[tuple[Pack, str]]:
    """Each ``--pack`` file through ``read_pack``, in pass order; ``PackError`` on a load error
    or on two packs of one name, whose signals would share ``pack.<name>``."""
    loaded: list[tuple[Pack, str]] = []
    for path in map(Path, paths):
        pack, text = read_pack(path)
        if any(p["name"] == pack["name"] for p, _ in loaded):
            raise PackError(f"{path.name}: a pack named {pack['name']!r} was already passed; "
                            "each --pack needs its own [pack] name")
        loaded.append((pack, text))
    return loaded


def load_packs(paths: Sequence[str | Path]) -> tuple[Pack, ...]:
    """The packs of ``read_packs``, in pass order (``assess_core.py`` and ``assess_signals.py``
    ``--pack``)."""
    return tuple(pack for pack, _ in read_packs(paths))


def parse_pack(data: Mapping[str, Any]) -> Pack:
    """Validate an already-parsed pack table; raise ``PackError`` on any fault."""
    _check_keys(data, _ROOT_KEYS, "pack file")
    header = data.get("pack")
    if not isinstance(header, Mapping):
        raise PackError("pack: a [pack] table with 'name' and 'version' is required")
    _check_keys(header, _PACK_KEYS, "pack")
    name = _name(header.get("name"), "pack.name")
    version = _text(header.get("version"), "pack.version")
    raw_checks = data.get("checks", [])
    if not isinstance(raw_checks, list) or not (raw_checks or "rows" in data):
        raise PackError("checks: a pack needs one or more [[checks]] or [[rows]] tables")
    checks: list[PackCheck] = []
    seen: set[str] = set()
    for index, raw in enumerate(raw_checks):
        check = _parse_check(raw, f"checks[{index}]", name)
        if check["id"] in seen:
            raise PackError(f"checks[{index}].id: duplicate check id {check['id']!r}")
        seen.add(check["id"])
        checks.append(check)
    kind = _kind(header.get("kind", "practice"))
    rows = _parse_rows(data["rows"], name) if "rows" in data else []
    check_gate_power(name, kind, rows)
    return {"name": name, "version": version, "kind": kind, "checks": checks, "rows": rows,
            "sha256": pack_sha256(name, version, checks, rows, kind)}


def check_gate_power(name: str, kind: PackKind, rows: Sequence[Row]) -> None:
    """A framework pack holds no gate power (#1696): any ``blocks`` in its rows, the one field
    that names a Step gate id, raises ``PackError`` naming the pack, the row and the key. A
    practice pack passes; layering checks its ``blocks`` against the base Steps (#828)."""
    if kind != "framework":
        return
    for row in rows:
        for level in row["levels"]:
            if "blocks" in level:
                raise PackError(
                    f"pack {name!r} row {row['id']!r} level {level['level']}: key 'blocks' names the Step "
                    f"gate {level['blocks']!r}, and a framework pack never moves the Step; drop 'blocks' "
                    "(the hazard still reads in the pack's own practices)")


def _kind(value: object) -> PackKind:
    for kind in PACK_KINDS:
        if value == kind:
            return kind
    raise PackError(f"pack.kind: {value!r} must be one of {', '.join(PACK_KINDS)}")


def pack_sha256(name: str, version: str, checks: list[PackCheck], rows: list[Row] | None = None,
                kind: PackKind = "practice") -> str:
    """The sha256 of the canonical JSON of a loaded pack (the derived ``signal`` left out);
    ``kind`` enters it only when ``framework``, so a practice pack keeps its pre-#1696 hash."""
    header: dict[str, str] = {"name": name, "version": version}
    if kind != "practice":
        header["kind"] = kind
    body: dict[str, Any] = {
        "pack": header,
        "checks": [{"id": c["id"], "title": c["title"], "why": c["why"], "rule": c["rule"]} for c in checks]}
    if rows:
        body["rows"] = rows
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_rows(raw: object, pack: str) -> list[Row]:
    """``[[rows]]`` through ``lib.scoring.levels.parse_levels``; a ``requires`` outside the pack is
    left to layering (``lib/pack_layering.py``), which knows the base model and earlier packs."""
    if not isinstance(raw, list) or not raw or not all(isinstance(r, Mapping) for r in raw):
        raise PackError("rows: must be one or more [[rows]] tables")
    outside: set[str] = set()
    for row in raw:
        levels = row.get("levels")
        for entry in levels if isinstance(levels, list) else []:
            if not isinstance(entry, Mapping):
                continue  # parse_levels names it
            if "truth" not in entry:
                raise PackError(f"rows ({row.get('id')!r}) level {entry.get('level')!r}: a pack row "
                                "declares 'truth' on every level")
            needs = entry.get("requires")
            if isinstance(needs, list):
                outside.update(n for n in needs if isinstance(n, str))
    try:
        return parse_levels({"version": pack, "rows": raw}, source=f"pack {pack}", known=outside)["rows"]
    except LevelsError as exc:
        raise PackError(f"rows: {exc}") from exc


def _parse_check(raw: object, where: str, pack: str) -> PackCheck:
    if not isinstance(raw, Mapping):
        raise PackError(f"{where}: each check must be a table")
    _check_keys(raw, _CHECK_KEYS, where)
    check_id = _name(raw.get("id"), f"{where}.id")
    where = f"{where} ({check_id!r})"
    title = _text(raw.get("title"), f"{where}.title")
    why = _text(raw.get("why"), f"{where}.why")
    present = [key for key in RULES if key in raw]
    if len(present) != 1:
        found = ", ".join(present) if present else "none"
        raise PackError(f"{where}: a check needs exactly one rule of {', '.join(RULES)} (found: {found})")
    return {"id": check_id, "title": title, "why": why,
            "rule": _parse_rule(present[0], raw[present[0]], f"{where}.{present[0]}"),
            "signal": signal_path(pack, check_id)}


def _parse_rule(kind: str, value: object, where: str) -> Rule:
    if kind == "exists":
        return {"kind": "exists", "path": _relative(value, where)}
    if kind == "glob_count":
        return {"kind": "glob_count", "glob": _glob(value, where)}
    if not isinstance(value, Mapping):
        raise PackError(f"{where}: must be an inline table")
    if kind == "contains":
        _check_keys(value, _CONTAINS_KEYS, where)
        return {"kind": "contains", "glob": _glob(value.get("glob"), f"{where}.glob"),
                "text": _text(value.get("text"), f"{where}.text")}
    _check_keys(value, _KEY_EXISTS_KEYS, where)
    file = _relative(value.get("file"), f"{where}.file")
    # Case-insensitive: ``Service.YAML`` loads, so the collector (#1273) picks its reader the same way.
    if not file.lower().endswith(KEY_FILE_SUFFIXES):
        raise PackError(f"{where}.file: {file!r} must be a {', '.join(KEY_FILE_SUFFIXES)} file")
    key = _text(value.get("key"), f"{where}.key")
    if not _KEY_PATTERN.fullmatch(key):
        raise PackError(f"{where}.key: {key!r} must be a dotted key with no empty segment")
    return {"kind": "key_exists", "file": file, "key": key}


def _check_keys(table: Mapping[str, Any], allowed: frozenset[str], where: str) -> None:
    for key in table:
        if key in CODE_KEYS:
            raise PackError(
                f"{where}.{key}: a pack never runs code. Express the check as one rule: "
                f"{', '.join(RULES)}. Installed-package collectors are out of scope; see #1266.")
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise PackError(f"{where}: unknown key {unknown[0]!r} (allowed: {', '.join(sorted(allowed))})")


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PackError(f"{where}: must be a non-empty string")
    return value


def _name(value: object, where: str) -> str:
    text = _text(value, where)
    if not NAME_PATTERN.fullmatch(text):
        raise PackError(f"{where}: {text!r} must match {NAME_PATTERN.pattern}")
    return text


def _relative(value: object, where: str) -> str:
    """A path or glob relative to the assessed repository root, or ``PackError``."""
    text = _text(value, where)
    if "\\" in text:
        raise PackError(f"{where}: {text!r} must use '/' as the separator")
    if text.startswith("~"):
        raise PackError(f"{where}: {text!r} is a home-directory path; use a path relative to the repository root")
    if PurePosixPath(text).is_absolute() or PureWindowsPath(text).drive:
        raise PackError(f"{where}: {text!r} is absolute; use a path relative to the repository root")
    if any(ord(ch) < 0x20 or ch == "\x7f" for ch in text):
        raise PackError(f"{where}: {text!r} holds a control character")
    segments = text.split("/")
    if ".." in segments:
        raise PackError(f"{where}: {text!r} has a '..' segment; paths stay inside the repository root")
    if any(seg in ("", ".") for seg in segments):
        raise PackError(f"{where}: {text!r} has an empty or '.' segment; write the path in canonical form")
    return text


def _glob(value: object, where: str) -> str:
    """A repository-relative glob that compiles (``glob_regex``), or ``PackError`` naming the check."""
    text = _relative(value, where)
    try:
        glob_regex(text)
    except re.error as exc:
        raise PackError(f"{where}: {text!r} is not a valid glob ({exc})") from exc
    return text


def _segment(part: str) -> str:
    out: list[str] = []
    i = 0
    while i < len(part):
        ch = part[i]
        if ch == "*":
            out.append("[^/]*")
        elif ch == "?":
            out.append("[^/]")
        elif ch == "[" and part.find("]", i + 2) > 0:
            end = part.find("]", i + 2)
            body = part[i + 1:end].replace("\\", "\\\\")
            out.append("[" + ("^" + body[1:] if body.startswith("!") else body) + "]")
            i = end
        else:
            out.append(re.escape(ch))
        i += 1
    return "".join(out)


def glob_regex(glob: str) -> re.Pattern[str]:
    """The pattern a repository-relative POSIX path must fully match for ``glob`` (the pack
    collector, ``lib/pack_checks.py``, matches with it; the loader compiles each glob)."""
    parts = glob.split("/")
    out: list[str] = []
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == "**":
            out.append(".*" if last else "(?:[^/]+/)*")
        else:
            out.append(_segment(part) + ("" if last else "/"))
    return re.compile("".join(out))
