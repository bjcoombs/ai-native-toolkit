"""Read a Makefile or justfile as text into recipes for the test gate (issue #1819).

``parse_makefile(path, read)`` and ``parse_justfile(path, read)`` return a ``RecipeFile``:
each target's ``Recipe`` (prerequisites, recipe lines with their make or just variables
expanded, an ``ignored`` flag for a ``-`` line, and ``unread`` when the reader cannot settle
it), the default target, the pattern rules and a file-wide ``unread`` reason.
``lib.ci.ci_target_tests`` walks them. Nothing is executed: an expansion the reader cannot
settle (an unset variable, ``$(shell ...)``, a backtick, a recipe parameter) becomes
``UNRESOLVED``, so a recipe line whose program is one reads unread, never "no tests".

- **make**: ``include`` / ``-include`` of a literal path is read in place (four levels);
  ``$(VAR)`` takes the value the files set (``=``, ``:=`` expanded where it is set, ``?=``,
  ``+=``) or a ``make VAR=x`` override; prerequisites expand where the rule is read. An include
  resolves from the directory make runs in (``RecipeFile.cwd``, kept by ``make -f``), and a
  file ``local_reader`` cannot read (it returns an empty text) is unread. A variable set
  inside a conditional, by ``define``, by ``!=`` or per target is never used.
  ``.ONESHELL``, ``.IGNORE``, ``.RECIPEPREFIX``, ``.SHELLFLAGS`` without ``-c``, a ``SHELL``
  that is not a POSIX shell, a ``MAKEFLAGS`` that dry-runs, ignores errors or skips a target
  (``-i``, ``-n``, ``-o``) and an include the reader cannot read make the file unread. A rule
  or recipe line inside a conditional makes that rule unread. ``SHELL``, ``.SHELLFLAGS`` and
  ``MAKEFLAGS`` are checked again as make reads them, expanded and with ``make VAR=x``
  overrides. Each target of a multi-target rule gets its own recipe. A single-colon target
  defined twice keeps the merged prerequisites and only the last recipe with lines, as make
  does; ``::`` rules stay separate. A first rule whose target is a variable makes the default
  goal ``UNRESOLVED``. ``shell_set`` is only recorded, never read: it marks a ``SHELL``,
  ``.SHELLFLAGS``, ``.POSIX`` or just ``set shell`` (the lines may run with errexit or pipefail
  on), and a line masked under one already reads not measured through the masked-line rule of
  ``lib.ci.ci_target_tests``. ``phony`` holds the ``.PHONY`` targets, and ``dynamic`` is set by
  a rule whose target is a variable (``$(TESTS):``), a top-level ``$(eval ...)`` /
  ``$(foreach ...)`` line, ``.SECONDEXPANSION`` (``check: $$(T)``) or a ``.DEFAULT:`` rule,
  which runs for any prerequisite with no rule (#1834).
- **just**: ``name := "literal"`` variables, ``alias``, ``import`` of a literal path (a nested
  import resolves from its own file's directory; a later recipe of the same name replaces an
  earlier one), dependencies before (``check: lint``) and after (``check: && test``) the body,
  and the number of parameters a recipe takes and must be given (``params``, ``required``). A
  parameter's ``{{name}}`` is ``UNRESOLVED``, whatever a variable of that name holds. These are
  unread: a shebang or ``[script]`` recipe, a dependency with arguments, an attribute other
  than ``_SAFE_ATTRIBUTES`` (``[no-cd]`` among them), and a file with ``set shell`` that is not
  a POSIX shell, ``windows-shell``, ``script-interpreter``, ``ignore-errors`` (every line's
  failure ignored), ``working-directory`` or ``no-cd``.

Inward-only imports: ``lib.ci.ci_action_inputs`` (``ReadLocal``) and ``lib.ci.ci_build_follower``
(the make rule reader). Tests: ``tests/test_ci_make_targets.py``.
"""
from __future__ import annotations

import posixpath
import re
from dataclasses import dataclass, field

from lib.ci.ci_action_inputs import ReadLocal
from lib.ci.ci_build_follower import _CONDITIONALS, _DEFAULT_GOAL, _logical_lines, _parse_rule

UNRESOLVED = "__unresolved__"
_POSIX_SHELLS = frozenset({"sh", "bash", "dash", "zsh", "ksh"})
_MAX_INCLUDE = 4


@dataclass
class Recipe:
    """One rule or recipe: what runs before, its lines, what runs after."""

    prereqs: list[str] = field(default_factory=list)
    lines: list[tuple[str, bool]] = field(default_factory=list)   # (command, ignored)
    after: list[str] = field(default_factory=list)
    params: int | None = 0   # just: how many arguments it takes; None for a variadic one
    names: list[str] = field(default_factory=list)   # just: the parameter names
    required: int = 0   # just: the arguments it must be given
    unread: bool = False


@dataclass
class RecipeFile:
    """A parsed Makefile or justfile (module docstring)."""

    path: str
    kind: str
    cwd: str = ""   # the directory recipes run in and includes resolve from
    readings: dict[str, bool | None] = field(default_factory=dict)   # a walk's settled targets
    recipes: dict[str, list[Recipe]] = field(default_factory=dict)
    default: str | None = None
    patterns: list[str] = field(default_factory=list)
    unread: str = ""
    phony: set[str] = field(default_factory=set)   # make: the ``.PHONY`` targets
    dynamic: bool = False   # make: a rule the reader cannot name (``$(T):``, ``$(eval ...)``)
    shell_set: bool = False   # recorded only: the shell or its flags are not the default


def _strip_prefix(command: str) -> tuple[str, bool]:
    """A recipe line without its ``@`` / ``-`` / ``+`` prefixes, and whether ``-`` ignores it."""
    head = re.match(r"^[@+\-\s]*", command)
    prefix = head.group(0) if head else ""
    return command[len(prefix):].strip(), "-" in prefix


# --- make -----------------------------------------------------------------------------------

_ASSIGN = re.compile(r"^(?:(?:override|export|private)\s+)*([A-Za-z_.][\w.-]*)\s*(\+|\?|:{1,3}|!)?=\s*(.*)$")
_TARGET_VAR = re.compile(r"^[^\t#=:][^:=#]*:\s*(?:(?:override|export|private)\s+)*([A-Za-z_][\w.-]*)\s*[:?+!]?=")
_REF = re.compile(r"\$(?:\(([^()$]*)\)|\{([^{}$]*)\}|([^({$]))")


def expand_make(text: str, values: dict[str, str], target: str, *, keep: bool = False) -> str:
    """``text`` with ``$(VAR)``, ``${VAR}``, ``$(MAKE)`` and ``$@`` expanded, ``$$`` read as
    ``$`` (kept as ``$$`` with ``keep``, for a value expanded again later), and anything else
    as ``UNRESOLVED``."""
    text = text.replace("$$", "\0")
    for _ in range(200):
        match = _REF.search(text)
        if match is None:
            break
        name = next((g for g in match.groups() if g is not None), "")
        if name == "MAKE":
            rep = "make"
        elif name == "@":
            rep = target
        else:
            rep = values[name].replace("$$", "\0") if name in values else UNRESOLVED
        text = text[:match.start()] + rep + text[match.end():]
    else:
        text = _REF.sub(UNRESOLVED, text)
    return text.replace("\0", "$$" if keep else "$")


def _include_lines(words: list[str], optional: bool, directory: str, read: ReadLocal,
                   depth: int) -> list[str] | None:
    out: list[str] = []
    for word in words:
        rel = posixpath.normpath(posixpath.join(directory, word))
        text = read(rel) if not re.search(r"[$*?\[]", word) and not rel.startswith("../") else None
        if not text:   # local_reader gives "" for a file it cannot read (too large)
            if optional and "$" not in word:
                continue
            return None
        inner = _make_lines(text, directory, read, depth + 1)
        if inner is None:
            return None
        out += inner
    return out


def _make_lines(text: str, directory: str, read: ReadLocal, depth: int = 0) -> list[str] | None:
    """The logical lines with each ``include`` read in place, or None when one is not read."""
    if depth > _MAX_INCLUDE:
        return None
    out: list[str] = []
    for line in _logical_lines(text):
        words = line.split()
        if not line.startswith("\t") and words and words[0] in ("include", "-include", "sinclude"):
            inner = _include_lines(words[1:], words[0] != "include", directory, read, depth)
            if inner is None:
                return None
            out += inner
        else:
            out.append(line)
    return out


# make options under which a recipe may not run or its failure not count (-n, -q, -t, -i, -e,
# -o / -W / -E and their long forms, which GNU make also takes abbreviated).
NOT_FOLLOWED_LETTERS = frozenset("nqtiepoWEh")
NOT_FOLLOWED_LONG = ("--dry", "--just", "--recon", "--quest", "--touch", "--ignore", "--env",
                     "--old", "--assume", "--what", "--new", "--eval", "--help", "--print-da",
                     "--version")


def _runs_nothing_flag(word: str) -> bool:
    """A ``MAKEFLAGS`` word that dry-runs, ignores errors or skips a target."""
    if word.startswith("--"):
        return word.startswith(NOT_FOLLOWED_LONG)
    letters = word[1:] if word.startswith("-") else word
    return letters.isalpha() and bool(set(letters) & NOT_FOLLOWED_LETTERS)


def _file_unread(name: str, value: str) -> str:
    """Why a special variable leaves the Makefile unread, or empty."""
    if name == ".RECIPEPREFIX":
        return ".RECIPEPREFIX"
    if name == "SHELL" and posixpath.basename(value.split()[0] if value.split() else "") not in _POSIX_SHELLS:
        return "SHELL"
    if name == ".SHELLFLAGS" and not re.search(r"(?:^|\s)-\w*c\w*$", value.strip()):
        return ".SHELLFLAGS"
    if name in ("MAKEFLAGS", "MFLAGS") and any(_runs_nothing_flag(w) for w in value.split()):
        return "MAKEFLAGS"
    return ""


class _MakeReader:
    def __init__(self, path: str, overrides: dict[str, str]) -> None:
        self.file = RecipeFile(path, "make")
        self.values: dict[str, str] = {}
        self.ambiguous: set[str] = set()
        self.overrides = overrides
        self.depth = 0
        self.rules: list[Recipe] | None = None
        self.rule_depth = 0
        self.goal: str | None = None
        self.phony: list[str] = []
        self.double: set[str] = set()

    def assign(self, name: str, op: str | None, value: str) -> None:
        if name in ("SHELL", ".SHELLFLAGS"):
            self.file.shell_set = True   # bash -eo pipefail -c may fail a line sh -c does not
        reason = _file_unread(name, value)
        if reason:
            self.file.unread = reason
        if self.depth or op == "!":
            self.ambiguous.add(name)
        elif op == "+" and name in self.values:
            self.values[name] += " " + value
        elif op in (":", "::", ":::"):   # simply expanded: the values set so far, now
            self.values[name] = expand_make(value, self.known(), "", keep=True)
        elif op != "?" or name not in self.values:
            self.values[name] = value

    def known(self) -> dict[str, str]:
        """The variables the reader trusts at this point of the file."""
        return {k: v for k, v in self.values.items() if k not in self.ambiguous} | self.overrides

    def rule(self, targets: list[str], prereqs: list[str], inline: str, double: bool = False) -> None:
        # One recipe per target: each expands $@ to its own name. make expands a rule's
        # prerequisites when it reads the rule.
        known = self.known()
        self.rules, self.rule_depth = [], self.depth
        for target in targets:
            # $@ is empty in an ordinary prerequisite list (check: prep$@ depends on prep)
            recipe = Recipe(prereqs=[w for p in prereqs for w in expand_make(p, known, "").split()],
                            unread=bool(self.depth))
            if inline:
                recipe.lines.append(_strip_prefix(inline))
            self.rules.append(recipe)
            if double:
                self.double.add(target)
            if "$" in target and self.file.default is None:
                self.file.default = UNRESOLVED   # $(BIN): main.go is the default goal, not read
            if target == ".PHONY":
                self.phony += recipe.prereqs
            # .SECONDEXPANSION (check: $$(T)) and .DEFAULT (a recipe for any prerequisite with no
            # rule): what a prerequisite names is not read (#1834)
            self.file.dynamic = self.file.dynamic or "$" in target or target in (".SECONDEXPANSION", ".DEFAULT")
            if target == ".POSIX":
                self.file.shell_set = True   # make runs recipes with sh -ec
            if target in (".ONESHELL", ".IGNORE"):
                self.file.unread = target
            if "%" in target:
                self.file.patterns.append(target)
            elif not target.startswith(".") and "$" not in target:
                self.file.recipes.setdefault(target, []).append(recipe)
                self.file.default = self.file.default or target

    def line(self, line: str) -> None:
        if line.startswith("\t"):
            command = line.strip()
            if self.rules is not None and command and not _strip_prefix(command)[0].startswith("#"):
                for recipe in self.rules:
                    recipe.lines.append(_strip_prefix(command))
                    recipe.unread = recipe.unread or self.depth != self.rule_depth
            return
        words = line.split()
        if not words or words[0].startswith("#"):
            return
        if words[0].startswith(("$(", "${")):
            self.file.dynamic = True   # $(eval ...), $(foreach ...): rules the reader cannot name
        if words[0] in _CONDITIONALS:
            self.depth += {"endif": -1, "else": 0}.get(words[0], 1)
            return
        goal = _DEFAULT_GOAL.match(line)
        self.goal = goal.group(1) if goal else self.goal
        target_var = _TARGET_VAR.match(line)
        if target_var:
            self.ambiguous.add(target_var.group(1))
            self.rules = None
            return
        rule = _parse_rule(line)
        assign = _ASSIGN.match(line) if rule is None else None
        if rule is not None:
            self.rule(*rule, double=re.match(r"^[^\s:#=][^:#=]*?\s*::(?!=)", line) is not None)
        else:
            self.rules = None
            if assign:
                self.assign(assign.group(1), assign.group(2), assign.group(3).split(" #", 1)[0].strip())

    def _merge(self) -> None:
        """A single-colon target defined twice: make merges the prerequisites and runs only
        the last recipe with lines ("overriding recipe for target"); ``::`` rules stay apart."""
        for target, recipes in self.file.recipes.items():
            if target in self.double or len(recipes) < 2:
                continue
            with_lines = [r for r in recipes if r.lines]
            self.file.recipes[target] = [Recipe(
                prereqs=[p for r in recipes for p in r.prereqs],
                lines=list(with_lines[-1].lines) if with_lines else [],
                unread=any(r.unread for r in recipes))]

    def finish(self) -> RecipeFile:
        self._merge()
        values = self.known()
        for name in ("SHELL", ".SHELLFLAGS", "MAKEFLAGS", "MFLAGS"):   # as make reads them, overrides too
            if name in self.ambiguous and name not in self.overrides:
                self.file.unread = self.file.unread or name
            elif name in values:
                value = expand_make(values[name], values, "")
                unread = _file_unread(name, value) or (name in ("MAKEFLAGS", "MFLAGS") and UNRESOLVED in value)
                self.file.unread = self.file.unread or (name if unread else "")
        for target, recipes in self.file.recipes.items():
            for recipe in recipes:
                # make reads the @ / - / + prefixes after expanding the line ($(Q)pytest, Q = @)
                recipe.lines = [(line, ignored or late) for c, ignored in recipe.lines
                                for line, late in [_strip_prefix(expand_make(c, values, target))]]
        self.file.phony = set(self.phony)
        if self.goal:
            self.file.default = expand_make(self.goal, values, "")
        return self.file


def parse_makefile(path: str, read: ReadLocal, overrides: dict[str, str] | None = None,
                   cwd: str | None = None) -> RecipeFile | None:
    """The Makefile at ``path`` run from ``cwd`` (its own directory by default; ``make -f``
    keeps the invocation directory), or None when it is not read (module docstring)."""
    text = read(path)
    if text is None:
        return None
    reader = _MakeReader(path, overrides or {})
    reader.file.cwd = posixpath.dirname(path) if cwd is None else cwd
    lines = _make_lines(text, reader.file.cwd, read)
    if lines is None:
        reader.file.unread = "include"
        return reader.file
    in_define = False
    for line in lines:
        words = line.split()
        if in_define:
            in_define = words[:1] != ["endef"]
            continue
        if words[:1] == ["define"] or words[1:2] == ["define"]:
            in_define = True
            reader.ambiguous.add(words[words.index("define") + 1] if len(words) > words.index("define") + 1 else "")
            continue
        reader.line(line)
    return reader.finish()


# --- just -----------------------------------------------------------------------------------

_JUST_RECIPE = re.compile(r"^(@)?([A-Za-z_][\w-]*)((?:\s+[^:]*?)?)\s*:(?!=)\s*(.*)$")
_JUST_VAR = re.compile(r"^(?:export\s+)?([A-Za-z_][\w-]*)\s*:=\s*(.*)$")
_JUST_ALIAS = re.compile(r"^alias\s+([\w-]+)\s*:=\s*([\w-]+)\s*$")
_JUST_SET = re.compile(r"^set\s+([\w-]+)(?:\s*:=\s*(.*))?$")
_JUST_IMPORT = re.compile(r"""^import(\?)?\s+(['"])([^'"]+)\2\s*$""")
_INTERPOLATION = re.compile(r"\{\{(.*?)\}\}")
_LITERAL = re.compile(r"""^(?:"([^"\\]*)"|'([^']*)')$""")
_SAFE_ATTRIBUTES = frozenset({
    "private", "no-exit-message", "exit-message", "doc", "group", "no-quiet",
    "positional-arguments", "default", "metadata", "parallel"})


def _just_value(value: str) -> str | None:
    literal = _LITERAL.match(value.split(" #", 1)[0].strip())
    return next((g for g in literal.groups() if g is not None), "") if literal else None


def _just_shell(value: str) -> bool:
    first = re.match(r"""^\[\s*['"]([^'"]+)['"]""", value.strip())
    return bool(first) and posixpath.basename(first.group(1) if first else "") in _POSIX_SHELLS


def _attributes(line: str) -> set[str]:
    return {re.split(r"[(:\s]", a.strip(), maxsplit=1)[0] for a in line.strip()[1:-1].split(",") if a.strip()}


def _param_words(text: str) -> list[str]:
    """A just recipe's parameters, each whole: a default may hold spaces in quotes or
    parentheses (``suite=(flavor + "-tests")``)."""
    words: list[str] = []
    buf, depth, quote = "", 0, ""
    for ch in text:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch.isspace() and depth == 0:
            if buf:
                words.append(buf)
            buf = ""
            continue
        buf += ch
    return words + ([buf] if buf else [])


def _param_names(text: str) -> list[str]:
    return [w.split("=", 1)[0].lstrip("$+*") for w in _param_words(text)]


def _required(text: str) -> int:
    """How many arguments a just recipe must be given: parameters with no default, ``+x`` one."""
    return sum(1 for w in _param_words(text) if "=" not in w and not w.lstrip("$").startswith("*"))


def _params(text: str) -> int | None:
    words = _param_words(text)
    if any(w.lstrip("$").startswith(("+", "*")) for w in words):
        return None
    return len(words)


def _deps(text: str, recipe: Recipe) -> None:
    before, _, after = text.split("#", 1)[0].partition("&&")
    for part, into in ((before, recipe.prereqs), (after, recipe.after)):
        if "(" in part:
            recipe.unread = True
        into += [w for w in part.split() if w not in ("(", ")")]


def _just_lines(text: str, directory: str, read: ReadLocal, depth: int = 0) -> list[str] | None:
    if depth > _MAX_INCLUDE:
        return None
    out: list[str] = []
    for line in _logical_lines(text):
        imported = _JUST_IMPORT.match(line)
        if imported is None:
            out.append(line)
            continue
        rel = posixpath.normpath(posixpath.join(directory, imported.group(3)))
        inner_text = read(rel) or None   # "" is a file local_reader could not read
        if inner_text is None and imported.group(1):
            continue
        # a nested import resolves from the importing file's directory
        inner = _just_lines(inner_text, posixpath.dirname(rel), read, depth + 1) if inner_text is not None else None
        if inner is None:
            return None
        out += inner
    return out


def _just_body(recipe: Recipe, body: list[str], values: dict[str, str]) -> None:
    lines = [b.strip() for b in body if b.strip()]
    if lines[:1] and lines[0].startswith("#!"):
        recipe.unread = True
        return
    for line in lines:
        if line.startswith("#"):
            continue

        def sub(match: re.Match[str]) -> str:
            name = match.group(1).strip()
            return UNRESOLVED if name in recipe.names else values.get(name, UNRESOLVED)
        command, ignored = _strip_prefix(line.replace("{{{{", "\0"))
        recipe.lines.append((_INTERPOLATION.sub(sub, command).replace("\0", "{{"), ignored))


class _JustReader:
    def __init__(self, path: str) -> None:
        self.file = RecipeFile(path, "just", posixpath.dirname(path))
        self.values: dict[str, str] = {}
        self.aliases: dict[str, str] = {}
        self.bodies: list[tuple[Recipe, list[str]]] = []
        self.attrs: set[str] = set()

    def setting(self, name: str, value: str) -> None:
        if name == "shell":
            self.file.shell_set = True
        if name in ("windows-shell", "windows-powershell", "script-interpreter", "ignore-errors",
                    "working-directory", "no-cd") or (
                name == "shell" and not _just_shell(value)):
            self.file.unread = "set " + name

    def recipe(self, match: re.Match[str]) -> list[str]:
        recipe = Recipe(params=_params(match.group(3)), names=_param_names(match.group(3)),
                        required=_required(match.group(3)),
                        unread=bool(self.attrs - _SAFE_ATTRIBUTES) or "script" in self.attrs)
        _deps(match.group(4), recipe)
        name = match.group(2)
        self.file.recipes[name] = [recipe]   # a later definition replaces an earlier one
        if "default" in self.attrs or self.file.default is None:
            self.file.default = name
        body: list[str] = []
        self.attrs = set()
        self.bodies.append((recipe, body))
        return body

    def line(self, stripped: str) -> list[str] | None:
        """Read one column-0 line; the body list a recipe header opens, else None."""
        setting, var, alias = _JUST_SET.match(stripped), _JUST_VAR.match(stripped), _JUST_ALIAS.match(stripped)
        if stripped.startswith("[") and stripped.endswith("]"):
            self.attrs |= _attributes(stripped)
        elif setting:
            self.setting(setting.group(1), setting.group(2) or "")
        elif alias:
            self.aliases[alias.group(1)] = alias.group(2)
        elif var:
            value = _just_value(var.group(2))
            if value is not None:
                self.values[var.group(1)] = value
        else:
            match = _JUST_RECIPE.match(stripped)
            return self.recipe(match) if match else None
        return None

    def finish(self, overrides: dict[str, str]) -> RecipeFile:
        values = self.values | overrides
        for recipe, lines in self.bodies:
            _just_body(recipe, lines, values)
        for recipes in self.file.recipes.values():   # just rejects a bare dependency that needs arguments
            if any(d in self.file.recipes and self.file.recipes[d][0].required
                   for r in recipes for d in (*r.prereqs, *r.after)):
                self.file.unread = self.file.unread or "dependency arguments"
        for alias_name, target in self.aliases.items():
            if target in self.file.recipes and alias_name not in self.file.recipes:
                self.file.recipes[alias_name] = self.file.recipes[target]
        return self.file


def parse_justfile(path: str, read: ReadLocal, overrides: dict[str, str] | None = None) -> RecipeFile | None:
    """The justfile at ``path`` (module docstring), or None when it is not read."""
    text = read(path)
    if text is None:
        return None
    reader = _JustReader(path)
    lines = _just_lines(text, posixpath.dirname(path), read)
    if lines is None:
        reader.file.unread = "import"
        return reader.file
    body: list[str] | None = None
    for line in lines:
        if line[:1] in (" ", "\t") or (not line.strip() and body is not None):
            if body is not None:
                body.append(line)
            continue
        stripped = line.strip()
        body = None if stripped.startswith("#") else reader.line(stripped)
    return reader.finish(overrides or {})
