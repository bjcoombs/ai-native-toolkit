"""Judge a ``make`` or ``just`` CI step on the recipe it runs, for the test gate (issue #1819).

``target_tests(text, read_local, tracked, cwd)`` reads the Makefile or justfile a CI command
uses (``lib.ci.ci_recipe_files``, as text: nothing is executed, no build tool runs) and
returns true when a recipe line in the targets' closure (prerequisites, the recipe, a just
recipe's later dependencies, ``$(MAKE) <target>`` and ``just <recipe>`` lines followed in
turn) runs tests and fails the run when they fail, false when every line runs none, and null
when it is not followed or not settled. Each recipe line runs in its own shell, so a line is
read as a script body with errexit off (``lib.script_body.body_runs``): ``pytest`` and
``cd tests && pytest`` hold, and so does a test in a last statement joined only by ``&&``
(``pytest && coverage report``), ``pytest; echo done`` and ``pytest || true`` do not, and a ``-``
line (its failure ignored) never does. A line that runs a test ``body_runs`` does not show
fails it (a masked line, or a shape it does not model such as ``(pytest)``) reads null, never
false, and that null stands in place of the name reading (``target_reading``), so
``make test`` whose recipe is ``-pytest`` reads not measured, not held. A line is classified with
``lib.ci.ci_test_command.test_verdict``. The reading is null, never false, for:

- a compound line (``for``, ``if``), or a program the reader cannot expand (``$(PYTEST)``
  unset, a shell ``$$PYTEST``);
- a target that is not ``.PHONY`` and names a tracked file or directory (make may find it up
  to date and run nothing);
- a script the tree does not hold, or one command run from two directories on a line;
- an interpreter given a script file (``python tools/run_suite.py``, ``node scripts/run.js``)
  that its name does not settle: its body is not read (#1834);
- a prerequisite with no rule in a file with rules the reader cannot name (``$(TESTS):``,
  ``$(eval ...)``, ``.SECONDEXPANSION``, ``.DEFAULT:``), or one that still holds a ``$``;
- several ``-f`` files, a prerequisite chain deeper than ``_MAX_CHAIN``, or a walk past
  ``_MAX_VISITS`` targets (each target is read once per walk, so shared prerequisites cost no
  more);
- a just recipe called without an argument it needs;
- anything ``ci_recipe_files`` leaves unread.

A recipe's committed shell script (``bash tools/run_suite.sh``) is followed through ``runs``
(``ScriptTree.runs``, resolved from the recipe's directory): a body that fails on a failing
test reads true (#1834).

Which file is read: the step's ``cd <dir>`` (``cwd``), ``make -C`` / ``-f`` and ``just -d`` /
``-f`` pick it. A recipe's ``cd sub && $(MAKE) test`` reads ``sub/``, and ``make -f`` keeps
the directory make runs in for includes, nested runs and the up-to-date check. With ``exact``
(a step's settled ``working-directory:``, ``lib.ci.ci_workdirs``, #1834) only the file in that
directory is read. Otherwise the working directory an earlier line sets is not on the line, so
every tracked build file the step may use (the path itself, or the same path under any
directory) is read, and the readings must agree; a file read in full with no recipe for an
asked target is not one the step uses. When the line is known to start at the step start
(``prefer_home``: no key, no earlier ``cd``), the readings disagree, and the file in the named
directory has an explicit recipe for every asked target and reads true, a file that supplies
one only through a pattern rule is left out (a Sphinx ``docs/Makefile``'s ``%:``); a false or
null home reading keeps it, so the reading stays null.

A run is not followed when it lists, dry-runs, ignores errors, overrides the environment or
marks a target done: ``make -n``, ``-i``, ``-q``, ``-e``, ``-o lint``, a long option outside
``_MAKE_LONG_FOLLOWED`` (``--dry``), an environment assignment before the runner
(``MAKEFLAGS=-n make``), or an unknown ``just`` option. ``next_cwd`` gives the directory after
a ``cd`` segment, and ``settled_commands`` how many of a CI line's commands run before a ``cd``
the reader cannot settle (``make check && cd "$WORKDIR"`` keeps ``make check``, #1834).

Callers (``lib.ci.ci_lines`` through ``lib.ci.ci_scripts.ScriptTree.target``) use a definite
reading in place of the name reading, so ``make check`` that runs pytest holds the gate and
``make test`` that only lints does not; a null reading keeps the name's.

Inward-only imports: ``lib.ci.ci_action_inputs``, ``lib.ci.check_command``,
``lib.ci.ci_build_follower``, ``lib.ci.ci_lint_gates``, ``lib.ci.ci_masking``,
``lib.ci.ci_step_paths``, ``lib.ci.ci_recipe_files``, ``lib.ci.ci_test_command``,
``lib.command_flags``, ``lib.instructions.command_resolver`` and ``lib.script_body``.
Tests: ``tests/test_ci_make_targets.py``.
"""
from __future__ import annotations

import posixpath
import re
from collections.abc import Callable
from pathlib import PurePosixPath

from lib.ci.ci_action_inputs import ReadLocal
from lib.ci.ci_build_follower import _MAKEFILES, _make_options
from lib.ci.check_command import is_info_invocation
from lib.ci.ci_lint_gates import line_commands
from lib.ci.ci_recipe_files import NOT_FOLLOWED_LETTERS, UNRESOLVED, Recipe, RecipeFile, parse_justfile, parse_makefile
from lib.ci.ci_step_paths import script_path
from lib.ci.ci_test_command import test_verdict
from lib.command_flags import make_args
from lib.instructions.command_resolver import command_words
from lib.ci.ci_masking import split_statements
from lib.script_body import body_runs

__all__ = ["UNSETTLED_CD", "next_cwd", "settled_commands", "target_reading", "target_tests"]

_MAX_CANDIDATES = 16
_MAX_DEPTH = 8
# MAKEFLAGS=-n make test, PYTEST=echo make test: the environment may change what runs.
_ENV_PREFIX = re.compile(r"^\s*[A-Za-z_]\w*=")
_MAX_VISITS = 2000   # targets read per command; past it the reading is null
_MAX_CHAIN = 150   # prerequisite depth, well inside Python's recursion limit
# A cd the reader cannot settle (cd /x, cd .., cd "$DIR", a bare cd): later commands are not followed.
# A path that climbs (cd sub/../.., cd ./../x) is not settled either (#1834).
UNSETTLED_CD = re.compile(r"(?:^|[;&|({)]\s*|\b(?:then|do|else)\s+)(?:cd|pushd)(?:\s+[\"']?(?:[/~$-]|\.\.|\S*/\.\.(?:[/\"'\s;&|)]|$))"
                          r"|\s*(?:$|[;&|)]))")
_COMPOUND = re.compile(r"(?:^|[;&|(]\s*)(?:if|for|while|until|case|select|function|\{|\()(?:\s|$)")
# Long make options that leave what runs as the files say; any other one is not followed.
_MAKE_LONG_FOLLOWED = frozenset({
    "--keep-going", "--silent", "--quiet", "--no-print-directory", "--print-directory", "--jobs",
    "--load-average", "--max-load", "--always-make", "--directory", "--file", "--makefile",
    "--warn-undefined-variables", "--no-builtin-rules", "--no-builtin-variables", "--output-sync",
    "--debug", "--trace", "--no-silent", "--no-keep-going", "--stop", "--shuffle"})
_JUST_FLAGS = frozenset({"-q", "--quiet", "-v", "-vv", "--verbose", "--yes", "--timestamp"})
_JUST_VALUED = frozenset({"--color", "--set", "-f", "--justfile", "-d", "--working-directory"})
_JUST_FILES = ("justfile", ".justfile")

Verdict = bool | None
# ``ScriptTree.runs``: does the committed script a command runs, resolved from a directory,
# fail on a failing test command (#1834)
ScriptRuns = Callable[[str, Callable[[str], bool], str], bool]
# An interpreter running a script file: ``python tools/run_suite.py``, ``node scripts/run.js``.
_INTERPRETERS = frozenset({"python", "python3", "python2", "node", "ruby", "perl", "php", "bun"})
_SCRIPT_SUFFIX = re.compile(r"\.(?:py|js|mjs|cjs|ts|rb|pl|php)$")


def next_cwd(cwd: str | None, words: list[str]) -> str | None:
    """The directory after ``cd <dir>`` from ``cwd``; None once it is not settled."""
    if cwd is None or len(words) < 2 or words[1].startswith(("/", "~", "$", "-")):
        return None
    joined = posixpath.normpath(posixpath.join(cwd, words[1]))
    return None if joined == ".." or joined.startswith("../") else "" if joined == "." else joined


def settled_commands(text: str) -> int:
    """How many of ``line_commands(text)`` run before the first ``cd`` the reader cannot settle
    (``make check && cd "$WORKDIR"`` keeps ``make check``, #1834): all of them with no such
    ``cd``, none on a line with a loop, function, ``if``, ``case`` or ``{ }`` group (which
    command runs after the ``cd`` is not read) or when the text before
    the ``cd`` does not split into the same leading commands."""
    commands = [c.text for c in line_commands(text)]
    match = UNSETTLED_CD.search(text)
    if match is None:
        return len(commands)
    if re.search(r"(?:^|[;&|(]\s*)(?:for|while|until|select|function|if|case|\{)(?:\s|$)|\(\s*\)", text):
        return 0
    before = [c.text for c in line_commands(text[:match.start()].rstrip(" ;&|("))]
    return len(before) if before == commands[:len(before)] else 0


def _combine(verdicts: list[Verdict]) -> Verdict:
    if any(v is True for v in verdicts):
        return True
    return False if all(v is False for v in verdicts) else None


def _agree(verdicts: list[Verdict]) -> Verdict:
    return verdicts[0] if verdicts and len(set(verdicts)) == 1 else None


def _runner(words: list[str]) -> str:
    name = PurePosixPath(words[0]).name if words else ""
    return "make" if name in ("make", "gmake") else "just" if name == "just" else ""


class _Walk:
    def __init__(self, read: ReadLocal, tracked: frozenset[str], runs: ScriptRuns | None = None,
                 prefer_home: bool = False) -> None:
        self.read, self.tracked, self.runs, self.prefer_home = read, tracked, runs, prefer_home
        self.visits = 0   # targets walked: a shared-prerequisite graph is read once per target
        self.masked = False   # a recipe line ran a test that body_runs cannot show fails it

    # --- which file ---------------------------------------------------------------------

    def _candidates(self, directory: str, names: tuple[str, ...], exact: bool,
                    fold: bool = False) -> list[str] | None:
        """The build file in ``directory`` and, unless ``exact``, under any directory."""
        def key(p: str) -> str:
            return p.lower() if fold else p
        by_dir: dict[str, list[str]] = {}
        for path in self.tracked:
            d, base = posixpath.split(path)
            if key(base) not in names or not (d == directory or not exact and (
                    directory == "" or d.endswith("/" + directory))):
                continue
            by_dir.setdefault(d, []).append(path)
        picked = [sorted(paths, key=lambda p: names.index(key(posixpath.basename(p))))[0]
                  for paths in by_dir.values()]
        return sorted(picked) if len(picked) <= _MAX_CANDIDATES else None

    def invoke(self, words: list[str], cwd: str, exact: bool, stack: frozenset[tuple[str, str]]) -> Verdict:
        """``make ...`` or ``just ...`` run from ``cwd``."""
        if len(stack) > _MAX_DEPTH:
            return None
        kind = _runner(words)
        if kind == "make":
            return self._make(words[1:], cwd, exact, stack)
        if kind == "just":
            return self._just(words[1:], cwd, exact, stack)
        return None

    def _make(self, args: list[str], cwd: str, exact: bool, stack: frozenset[tuple[str, str]]) -> Verdict:
        if sum(w in ("-f", "--file", "--makefile") or w.startswith(("--file=", "--makefile="))
               or w.startswith("-f") and len(w) > 2 for w in args) > 1:
            return None   # make -f a.mk -f b.mk reads both files together
        directory, named, rest = _make_options(args)
        for word in rest:
            if word.startswith("--") and word.split("=", 1)[0] not in _MAKE_LONG_FOLLOWED:
                return None   # --dry, --old-file=x, an abbreviation GNU make accepts
            if word[:1] == "-" and word[1:2] != "-" and not re.fullmatch(r"-[jl][\d.]*", word) \
                    and set(word[1:].split("=")[0]) & NOT_FOLLOWED_LETTERS:
                return None   # -n, -ik, -o lint (make never remakes lint)
        base = next_cwd(cwd, ["cd", directory]) if directory else cwd
        if base is None:
            return None
        overrides = dict(w.split("=", 1) for w in make_args(rest) if "=" in w and not w.startswith("-"))
        targets = [w for w in make_args(rest) if not w.startswith("-") and "=" not in w]
        if named:
            rel = posixpath.normpath(posixpath.join(base, named))
            paths = self._candidates(posixpath.dirname(rel), (posixpath.basename(rel),), exact)
            # make -f keeps the directory make runs in: the part of the path above the -f name
            dirs = [posixpath.normpath(posixpath.join(p[:len(p) - len(rel)], base or ".")) for p in paths or []]
        else:
            paths = self._candidates(base, _MAKEFILES, exact)
            dirs = [posixpath.dirname(p) for p in paths or []]
        if not paths:
            return None
        home = posixpath.dirname(rel) if named else base
        files = _plausible([parse_makefile(p, self.read, overrides, "" if d == "." else d)
                            for p, d in zip(paths, dirs, strict=True)], targets, exact)
        verdicts = [self._file(f, targets, stack) for f in files]
        return _settle(files, verdicts, targets, home) if self.prefer_home else _agree(verdicts)

    def _just(self, args: list[str], cwd: str, exact: bool, stack: frozenset[tuple[str, str]]) -> Verdict:
        options: dict[str, str] = {}
        overrides: dict[str, str] = {}
        positional: list[str] = []
        i = 0
        while i < len(args):
            word = args[i]
            if word == "--set" and i + 2 < len(args):
                overrides[args[i + 1]] = args[i + 2]
                i += 3
                continue
            if word in _JUST_VALUED and i + 1 < len(args):
                options[word], i = args[i + 1], i + 2
                continue
            if word.startswith("-") and word not in _JUST_FLAGS:
                return None
            if not word.startswith("-"):
                positional.append(word)
            i += 1
        while positional and "=" in positional[0]:
            name, _, value = positional.pop(0).partition("=")
            overrides[name] = value
        directory = options.get("-d", options.get("--working-directory", ""))
        named = options.get("-f", options.get("--justfile"))
        base = next_cwd(cwd, ["cd", directory]) if directory else cwd
        if base is None or any("::" in w or "/" in w for w in positional[:1]):
            return None
        if named:
            rel = posixpath.normpath(posixpath.join(base, named))
            paths = self._candidates(posixpath.dirname(rel), (posixpath.basename(rel),), exact)
        else:
            paths = self._candidates(base, _JUST_FILES, exact, fold=True)
        if not paths:
            return None
        home = posixpath.dirname(rel) if named else base
        files = _plausible([parse_justfile(p, self.read, overrides) for p in paths], positional[:1], exact)
        verdicts = [self._just_file(f, positional, stack) for f in files]
        return _settle(files, verdicts, positional[:1], home) if self.prefer_home else _agree(verdicts)

    def _just_file(self, file: RecipeFile | None, words: list[str], stack: frozenset[tuple[str, str]]) -> Verdict:
        if file is None:
            return None
        targets: list[str] = []
        rest = list(words)
        if not rest and file.default and file.recipes.get(file.default, [None])[0] is not None \
                and file.recipes[file.default][0].required:
            return None   # just with a default recipe that needs an argument fails
        while rest:
            name = rest.pop(0)
            recipes = file.recipes.get(name)
            if not recipes or len(rest) < recipes[0].required:
                return None   # no such recipe, or one missing an argument: just fails
            targets.append(name)
            takes = recipes[0].params
            rest = [] if takes is None else rest[takes:]
        return self._file(file, targets, stack)

    # --- what runs ----------------------------------------------------------------------

    def _file(self, file: RecipeFile | None, targets: list[str], stack: frozenset[tuple[str, str]]) -> Verdict:
        if file is None or file.unread:
            return None
        asked = targets or ([file.default] if file.default else [])
        return _combine([self._target(file, t, stack) for t in asked]) if asked else None

    def _target(self, file: RecipeFile, name: str, stack: frozenset[tuple[str, str]]) -> Verdict:
        key = (file.path, name)
        recipes = file.recipes.get(name)
        if name in file.readings:
            return file.readings[name]
        self.visits += 1
        if key in stack or not recipes or self._up_to_date(file, name) or self.visits > _MAX_VISITS \
                or len(stack) > _MAX_CHAIN:
            return None
        inner = stack | {key}
        verdicts: list[Verdict] = []
        for recipe in recipes:
            verdicts += self._recipe(file, recipe, inner)
        file.readings[name] = _combine(verdicts)
        return file.readings[name]

    def _recipe(self, file: RecipeFile, recipe: Recipe, stack: frozenset[tuple[str, str]]) -> list[Verdict]:
        if recipe.unread:
            return [None]
        out = [self._prereq(file, p, stack) for p in recipe.prereqs]
        out += [self._line(file, text, ignored, stack) for text, ignored in recipe.lines]
        return out + [self._prereq(file, p, stack) for p in recipe.after]

    def _plain(self, command: str, directory: str, follow: bool = True) -> Verdict:
        """``test_verdict`` of a recipe command; a script the tree does not hold reads null,
        as a CI line's missing script does (``./scripts/run_tests.sh`` with no such file). A
        committed shell script whose body fails on a failing test reads true (``runs``, as
        ``ScriptTree.runs`` reads one on a CI line), and an interpreter running a script file
        the name does not settle (``python tools/run_suite.py``) reads null, never false (#1834)."""
        path = script_path(command)
        if path is not None and posixpath.normpath(posixpath.join(directory, path)) not in self.tracked:
            return None
        verdict = test_verdict(command)
        if verdict is not True and path is not None and self.runs is not None and follow \
                and self.runs(command, lambda c: test_verdict(c) is True, directory):
            return True
        return None if verdict is False and _interpreter_script(command) else verdict

    def _up_to_date(self, file: RecipeFile, name: str) -> bool:
        """A make target, not ``.PHONY``, that names a tracked file or directory: make may
        report it up to date and run nothing (``test:`` beside a ``test/`` directory)."""
        if file.kind != "make" or name in file.phony:
            return False
        path = posixpath.normpath(posixpath.join(file.cwd, name))
        return path in self.tracked or any(p.startswith(path + "/") for p in self.tracked)

    def _prereq(self, file: RecipeFile, name: str, stack: frozenset[tuple[str, str]]) -> Verdict:
        if name in file.recipes:
            if file.kind == "just" and file.recipes[name][0].required:
                return None   # a bare dependency on a recipe that needs an argument fails
            return self._target(file, name, stack)
        if UNRESOLVED in name or "$" in name or file.kind == "just" or any(_matches(p, name) for p in file.patterns):
            return None
        return None if file.dynamic else False   # a file the rule depends on

    def _line(self, file: RecipeFile, text: str, ignored: bool, stack: frozenset[tuple[str, str]]) -> Verdict:
        """One recipe line, run in its own shell from the build file's directory."""
        parsed = line_commands(text)
        commands = [command_words(c.text) for c in parsed]
        if any(UNRESOLVED in w[0] or w[0].startswith("$") for w in commands if w):
            return None   # $(PYTEST) unset, $$PYTEST: the program is not read
        if any(w and _runner(w) for w in commands) and UNSETTLED_CD.search(text):
            return None   # cd "$DIR" && make: which file is not followed
        follow = UNSETTLED_CD.search(text) is None   # cd "$DIR" && bash tools/ci.sh: not the root script
        places = {(c.text, posixpath.normpath(posixpath.join(file.cwd, c.cwd))) for c in parsed}
        if len(places) > len({text for text, _ in places}):
            return None   # make check; cd svc && make check: one text, two directories
        where = dict(places)
        cache: dict[str, tuple[bool, Verdict]] = {}

        def inner(command: str) -> tuple[bool, Verdict]:
            """``(is a make / just run, its reading)``; a plain command reads as ``test_verdict``.
            A nested run starts in the directory make (or just) runs in, after the line's ``cd``."""
            if command not in cache:
                words = command_words(command)
                directory = where.get(command, file.cwd)
                if _runner(words) and _ENV_PREFIX.match(command):
                    cache[command] = (True, None)
                    return cache[command]
                cache[command] = ((True, self.invoke(words, "" if directory == "." else directory, True, stack))
                                  if words and _runner(words) else (False, self._plain(command, directory, follow)))
            return cache[command]

        def runs(command: str) -> bool:
            return inner(command)[1] is True

        compound = _COMPOUND.search(text) is not None
        if not ignored and not compound and (body_runs(text, errexit=False, pipefail=False, test=runs)
                                             or _and_chain(text, runs)):
            return True
        verdicts = [inner(c.text)[1] for c in line_commands(text)]
        if True in verdicts:
            # a test runs, but body_runs does not show it fails the line (-pytest, pytest || true,
            # a shape it does not model): not measured, and the name reading does not stand
            self.masked = True
            return None
        return False if not compound and verdicts and all(v is False for v in verdicts) else None


_CHAIN_REFUSED = re.compile(r"<<|(?<![&>])&(?![&>])|(?:^|[;&|]\s*)(?:exec|eval|trap|source|exit|return|\.)(?:\s|$|;)")


def _and_chain(text: str, runs: Callable[[str], bool]) -> bool:
    """A test in the last statement joined by ``&&`` alone (``pytest && coverage report``,
    ``go test ./... && go vet``): the line exits non-zero when the test fails."""
    statements = split_statements(text)
    if not statements or _CHAIN_REFUSED.search(text):
        return False
    last = statements[-1]
    return all(op == "&&" for op, _ in last[1:]) and any(
        runs(seg.strip()) and not seg.strip().startswith("!") for _, seg in last)


def _plausible(files: list[RecipeFile | None], targets: list[str], exact: bool) -> list[RecipeFile | None]:
    """The candidate files the step may use: with the directory not settled, a file read in
    full that has no recipe for an asked target, and no pattern rule or rule the reader cannot
    name that may supply it, is left out (the step would fail there)."""
    if exact:
        return files
    return [f for f in files if f is None or f.unread or f.dynamic
            or all(t in f.recipes or any(_matches(p, t) for p in f.patterns) for t in targets)]


def _explicit(file: RecipeFile | None, targets: list[str]) -> bool:
    """A file read in full with an explicit recipe for every asked target."""
    return file is not None and not (file.unread or file.dynamic) and all(t in file.recipes for t in targets)


def _settle(files: list[RecipeFile | None], verdicts: list[Verdict], targets: list[str], home: str) -> Verdict:
    """``_agree`` over the candidates; when they disagree and the file in ``home`` (the
    directory the line names) has an explicit recipe for every asked target and reads true,
    a candidate that supplies a target only through a pattern rule is left out (a Sphinx
    ``docs/Makefile`` with its ``%:`` catch-all, #1834). A false or null home reading keeps
    them, so a catch-all that may run a test never turns not measured into unmet."""
    agreed = _agree(verdicts)
    if agreed is not None or not targets:
        return agreed
    own = [v for f, v in zip(files, verdicts, strict=True)
           if f is not None and posixpath.dirname(f.path) == home and _explicit(f, targets)]
    if own[:1] != [True]:
        return None
    # a file the reader could not read (None) stays: its reading is unknown, never dropped
    return _agree([v for f, v in zip(files, verdicts, strict=True)
                   if f is None or f.unread or f.dynamic or all(t in f.recipes for t in targets)])


def _interpreter_script(command: str) -> bool:
    """``python tools/run_suite.py``: an interpreter given a script file, whose body is not read."""
    words = command_words(command)
    if not words or PurePosixPath(words[0]).name not in _INTERPRETERS:
        return False
    for word in words[1:]:
        if word in ("-m", "-c", "-e", "--eval", "-r", "--require"):
            return False   # python -m mypy, node -e '...': no script file
        if not word.startswith("-"):
            return _SCRIPT_SUFFIX.search(word) is not None
    return False


def _matches(pattern: str, name: str) -> bool:
    head, _, tail = pattern.partition("%")
    return len(name) > len(head) + len(tail) - 1 and name.startswith(head) and name.endswith(tail)


def target_reading(text: str, read_local: ReadLocal, tracked: frozenset[str], cwd: str = "",
                   runs: ScriptRuns | None = None, exact: bool = False,
                   prefer_home: bool = False) -> tuple[Verdict, bool]:
    """``(reading, replaces)`` of one ``make`` / ``just`` command: ``replaces`` is true when the
    reading stands in place of the name reading, a null one too (a test the recipe runs but
    cannot be shown to fail on). ``exact`` reads only the build file in ``cwd`` (a step's
    settled ``working-directory:``); ``runs`` reads a recipe's committed script; ``prefer_home``
    is true when the line is known to run in ``cwd`` (``_settle``)."""
    words = command_words(text)
    if not _runner(words) or is_info_invocation(text) or _ENV_PREFIX.match(text):
        return None, False
    walk = _Walk(read_local, tracked, runs, prefer_home)
    verdict = walk.invoke(words, cwd, exact, frozenset())
    return verdict, verdict is not None or walk.masked


def target_tests(text: str, read_local: ReadLocal, tracked: frozenset[str], cwd: str = "") -> Verdict:
    """The reading of one ``make`` / ``just`` command (module docstring); null when not followed."""
    return target_reading(text, read_local, tracked, cwd)[0]

