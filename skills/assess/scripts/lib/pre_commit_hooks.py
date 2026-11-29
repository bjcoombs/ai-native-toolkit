"""Pre-commit hook items, and which of them cannot fail (#1751).

``hook_items(lines)`` yields each list item of a pre-commit config (``code_lines`` output) as key
name -> line. ``masked(lines, keys)`` says whether a hook discards its own failure, so it
enforces nothing: ``lib.instructions.guardrails`` reads no gate from it and
``lib.secrets_guard_hooks`` no secrets guard. ``hooks_and_masked(lines)`` is every hook id beside
the masked ones. No YAML parser: the forms read are plain, quoted and block scalars for
``entry``, and flow or block lists for ``args``.

Only a hook that declares an ``entry`` is read (a ``repo: local`` hook, or one that overrides a
remote hook's entry); its ``args`` follow it. The script is the ``-c`` argument of ``bash`` /
``sh`` / ``dash`` / ``zsh`` (``env`` skipped), else the entry as written, so a bare ``x || true``
reads as masked although pre-commit starts it with no shell; ``args`` are then plain arguments,
never operators. A shell running a script file is not followed, and a ``pygrep`` or ``fail``
hook's ``entry`` is a pattern or a message, not a command.

A hook is masked when the CI mask rules drop something from its script and nothing left can fail:
``lib.ci.ci_masking`` (``|| true``, ``|| :``, a later ``exit 0`` with errexit off, exit-zero
flags), with the shell's own ``-e`` and ``pipefail`` flags, plus a ``||`` arm that only prints
(``|| echo``, ``|| printf``), which CI reads as not measured. An arm that fails after printing
(``|| (echo msg; exit 1)``) is kept, and so is any arm this does not read (``|| ./notify.sh``, a
``{`` group closed on a later line). A masked check inside ``if`` or ``while`` reads as able to
fail. So do a check piped on without ``pipefail`` (``x | tee log``: the last command counts as
able to fail) and a trailing ``; true``, which the CI rules do not drop.

Inward-only: ``lib.ci`` and ``lib.secrets_guard_lines``. Tests: ``tests/test_pre_commit_masked.py``.
"""
from __future__ import annotations

import re
import shlex
from collections.abc import Iterator
from pathlib import PurePosixPath

from lib.ci.ci_masking import mask_lines, split_statements
from lib.ci.ci_statements import or_arms
from lib.ci.ci_unsure import or_arm_unsure
from lib.secrets_guard_lines import STEP_START, block_end

_SHELLS = frozenset({"bash", "sh", "dash", "zsh"})
_NOT_COMMANDS = frozenset({"pygrep", "fail"})   # ``language:`` values whose entry is not run
_PRINTS = frozenset({"echo", "printf"})
# Commands that are not the hook's check: what is left once the check is masked.
_TRIVIAL = _PRINTS | {"", "true", "/bin/true", ":", "set", "cd", "export", "fi", "done", "esac"}
_ASSIGNMENT = re.compile(r"^[A-Za-z_]\w*=(?!.*(?:\$\(|`))\S*$")
_BLOCK = re.compile(r"^[|>][-+0-9]*$")
_FLOW_ITEM = re.compile(r"""'(?:''|[^'])*'|"(?:\\.|[^"\\])*"|[^,\[\]\s][^,\[\]]*|[\[\]]""")
_ESCAPES = {"n": "\n", "t": "\t"}
# The script as one GitHub ``run:`` body, so the CI rules read it under the shell's own flags.
_STEP = "jobs:\n  hook:\n    steps:\n      - shell: bash {flags} {{0}}\n        run: |\n"


def hook_items(lines: list[str]) -> Iterator[dict[str, int]]:
    """Each list item's own keys, as key name -> line. The keys sit at the column of the item's
    first key, after the dash: ``- id:`` (dash + 2) or the ``-   id:`` that ``pre-commit
    sample-config`` writes (dash + 4)."""
    for i, line in enumerate(lines):
        item = STEP_START.match(line)
        if not item:
            continue
        dash = len(item.group(1))
        end = block_end(lines, i, dash)
        key_col = len(line) - len(line[dash + 1:].lstrip())
        keys: dict[str, int] = {}
        for k, text in [(i, line[dash + 1:].strip())] + [(k, lines[k].strip()) for k in range(i + 1, end)
                                                          if _indent(lines[k]) == key_col]:
            m = re.match(r"([\w-]+)\s*:", text)
            if m:
                keys.setdefault(m.group(1), k)
        yield keys


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _deeper(lines: list[str], at: int, column: int) -> list[str]:
    """The lines after ``at`` that belong to the value opened at ``column``."""
    return lines[at + 1:block_end(lines, at, column)]


def _key_value(lines: list[str], at: int) -> tuple[str, int]:
    """The text after the key on line ``at``, and the key's column."""
    line = lines[at]
    return line.split(":", 1)[1].strip(), len(line) - len(line.lstrip(" -"))


def _scalar(first: str, more: list[str]) -> str:
    """One YAML scalar: a block (``|`` keeps its lines, ``>`` folds them), else the flow lines
    folded and the quotes removed."""
    if _BLOCK.match(first):
        width = min((_indent(x) for x in more if x.strip()), default=0)
        body = [x[width:].rstrip() for x in more]
        if first.startswith("|"):
            return "\n".join(body).strip("\n")
        return _fold(body)
    return _unquote(_fold([first, *(x.strip() for x in more)]))


def _fold(lines: list[str]) -> str:
    """Adjacent non-blank lines joined by a space, a blank line kept as a line break."""
    return "\n".join(" ".join(part.split("\n")) for part in "\n".join(lines).strip("\n").split("\n\n"))


def _unquote(value: str) -> str:
    if len(value) < 2 or value[0] != value[-1] or value[0] not in "'\"":
        return value
    if value[0] == "'":
        return value[1:-1].replace("''", "'")
    return re.sub(r"\\(.)", lambda m: _ESCAPES.get(m.group(1), m.group(1)), value[1:-1])


def _args(lines: list[str], at: int) -> list[str]:
    """The ``args:`` list on line ``at``: inline (``[a, b]``, over several lines too) or a block."""
    first, column = _key_value(lines, at)
    if not first:   # a block list, its dashes at the key's column or deeper
        first = next((x.strip() for x in lines[at + 1:] if x.strip()), "")
        if first.startswith("["):
            at = next(k for k in range(at + 1, len(lines)) if lines[k].strip())
        else:
            return _block_args(lines, at, column)
    if not first.startswith("["):
        return []
    text = first
    end = at + 1
    while not _closed(text) and end < len(lines):
        text += " " + lines[end].strip()
        end += 1
    items = [m.group(0).strip() for m in _FLOW_ITEM.finditer(text)]
    return [_unquote(item) for item in items[1:] if item not in ("[", "]")]


def _closed(flow: str) -> bool:
    items = [m.group(0) for m in _FLOW_ITEM.finditer(flow)]
    return items.count("[") <= items.count("]")


def _block_args(lines: list[str], at: int, column: int) -> list[str]:
    out: list[str] = []
    k = at + 1
    while k < len(lines):
        line = lines[k]
        if not line.strip():
            k += 1
            continue
        if _indent(line) < column or not line.lstrip().startswith("-"):
            break
        end = block_end(lines, k, _indent(line))
        out.append(_scalar(line.lstrip()[1:].strip(), lines[k + 1:end]))
        k = end
    return out


def _shell_script(words: list[str]) -> tuple[bool, str | None, list[str]]:
    """``(is a shell, its -c script or None, its other flags)``."""
    while words and (PurePosixPath(words[0]).name == "env" or _ASSIGNMENT.match(words[0])):
        words = words[1:]
    if not words or PurePosixPath(words[0]).name not in _SHELLS:
        return False, None, []
    flags: list[str] = []
    command = takes_value = False
    for word in words[1:]:
        if takes_value:
            flags.append(word)
            takes_value = False
        elif len(word) > 1 and word[0] in "-+":
            if not word.startswith("--") and "c" in word:
                command = True
                word = word.replace("c", "")
            takes_value = word.endswith("o")
            if len(word) > 1:
                flags.append(word)
        else:
            return True, word if command else None, flags
    return True, None, flags


def _script(entry: str, args: list[str]) -> tuple[str, str] | None:
    """The shell text a hook runs and the shell's flags, or None when it is not read."""
    try:
        words = shlex.split(entry)
    except ValueError:
        words = []
    shell, script, flags = _shell_script([*words, *args])
    if shell:
        return None if script is None else (script, " ".join(flags))
    return " ".join([entry, *(shlex.quote(a) for a in args)]), ""


def _text(statement: list[tuple[str, str]]) -> str:
    """One ``split_statements`` statement written back as shell text."""
    return " ".join(f"{op} {segment}" if op else segment for op, segment in statement)


def _drop_printed(script: list[str]) -> tuple[list[str], bool]:
    """``script`` with each check whose ``||`` arm only prints replaced by ``true``."""
    out = list(script)
    changed = False
    for n, line in enumerate(script):
        statements = split_statements(line)
        hit = False
        for s, statement in enumerate(statements):
            tail = " ; ".join([*(_text(x) for x in statements[s + 1:]), *script[n + 1:]])
            unsure = or_arm_unsure(statement, tail)
            for span, arm in or_arms(statement):
                words = arm.lstrip("({ ").split()
                if not words or words[0] not in _PRINTS or span.stop - 2 not in unsure:
                    continue
                for k in range(span.start, span.stop - 1):
                    op, segment = statement[k]
                    head = segment[:len(segment) - len(segment.lstrip("({ "))]
                    statement[k] = (op, head + "true" + segment[len(segment.rstrip(")} ")):])
                hit = True
        if hit:
            out[n] = "; ".join(_text(s) for s in statements)
            changed = True
    return out, changed


def _can_fail(text: str) -> bool:
    """Whether one line of what the CI rules kept still runs something that can fail."""
    for statement in split_statements(text):
        for _, segment in statement:
            words = segment.strip("(){} ").split()
            while words and words[0] in ("then", "else", "do", "!", "{"):
                words = words[1:]
            head = words[0] if words else ""
            if head not in _TRIVIAL and head != "for" and words != ["exit", "0"] and not _ASSIGNMENT.match(" ".join(words)):
                return True
    return False


def masked(lines: list[str], keys: dict[str, int]) -> bool:
    """Whether the hook with ``keys`` discards its own failure (module docstring)."""
    if "entry" not in keys:
        return False
    if "language" in keys and _unquote(_key_value(lines, keys["language"])[0]) in _NOT_COMMANDS:
        return False
    first, column = _key_value(lines, keys["entry"])
    found = _script(_scalar(first, _deeper(lines, keys["entry"], column)),
                    _args(lines, keys["args"]) if "args" in keys else [])
    if found is None:
        return False
    body, dropped = _drop_printed(found[0].replace("\\\n", " ").split("\n"))
    head = _STEP.format(flags=found[1])
    text = head + "".join(f"          {line}\n" for line in body)
    unmasked, unsure = mask_lines(text)
    start = head.count("\n")
    if not dropped and unmasked[start:] == text.splitlines()[start:]:
        return False
    return not any(_can_fail(line) for line in [*unmasked[start:], *unsure[start:]])


def hooks_and_masked(lines: list[str]) -> tuple[list[str], list[str]]:
    """``(every hook id, the masked ones)``, in file order."""
    hooks: list[str] = []
    found: list[str] = []
    for keys in hook_items(lines):
        if "id" not in keys:
            continue
        hook = _unquote(_key_value(lines, keys["id"])[0])
        hooks.append(hook)
        if masked(lines, keys):
            found.append(hook)
    return hooks, found
