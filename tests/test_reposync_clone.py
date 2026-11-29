"""Behavioural contract for reposync's clone and sync path.

Runs the real `reposync.sh` offline. `gh` is stubbed on PATH, and
`gh repo clone` runs a real `git clone https://github.com/<org>/<path>.git`,
which a throwaway global git config (`GIT_CONFIG_GLOBAL`) rewrites with
`url.<base>.insteadOf` onto local bare repos. No network, no auth.

Repository paths cover every shape the layout code handles:

- `alpha`: a flat name.
- `dotted.name-x`: a name with dots and dashes.
- `ns/nested`: a nested path. GitHub never returns one, but the stub's repo
  list can, so the provider-agnostic layout is exercised through the GitHub
  provider with no test-only hook.
- `ns/alpha`: shares a basename with `alpha`. Dedupe keyed on the bare name
  would collapse the two; keyed on the path they stay distinct.

Plus three repos that must never be cloned: `arch-one` (archived),
`blocked` and `ns/blocked` (blacklisted by path via REPOSYNC_BLACKLIST).
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from reposync_gitlab_env import HOST as GITLAB_HOST
from reposync_gitlab_env import SYNCED as GITLAB_SYNCED
from reposync_gitlab_env import Env as GitLabEnv
from reposync_gitlab_env import _config as gitlab_config
from gitbash import BASH, base_env, rmtree

REPO = Path(__file__).resolve().parent.parent
REPOSYNC = REPO / "skills" / "reposync" / "scripts" / "reposync.sh"
ORG = "testorg"

SYNCED = ["alpha", "dotted.name-x", "ns/alpha", "ns/nested"]
NEVER_CLONED = ["arch-one", "blocked", "ns/blocked"]
BLACKLIST = "blocked ns/blocked"

# Stub covering the calls the discovery and clone paths make. `gh` ignores
# --jq here, so `api users/*` prints the already-filtered value.
GH_STUB = """\
#!/usr/bin/env bash
echo "gh $*" >> "$GH_LOG"
case "$1" in
  auth) exit 0 ;;
  api)
    case "$2" in
      users/*) echo "Organization" ;;
      *) echo "" ;;
    esac ;;
  repo)
    case "$2" in
      list)
        cat <<'JSON'
[{"name":"alpha","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"dotted.name-x","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"ns/nested","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"ns/alpha","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"alpha","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"blocked","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"ns/blocked","isArchived":false,"defaultBranchRef":{"name":"main"}},
 {"name":"arch-one","isArchived":true,"defaultBranchRef":{"name":"main"}}]
JSON
        ;;
      clone)
        # Forward what follows -- to git clone, as gh does.
        repo=$3; dest=$4; shift 4
        [ "${1:-}" = "--" ] && shift
        # GH_CLONE_TOO_LONG names one repo whose checkout fails as Git for
        # Windows reports a path past MAX_PATH.
        if [ "$repo" = "${GH_CLONE_TOO_LONG:-}" ]; then
          echo "error: unable to create file a/very/deep/path: Filename too long"
          echo "fatal: unable to checkout working tree"
          exit 128
        fi
        exec git clone -q "$@" "https://github.com/$repo.git" "$dest" ;;
      view) echo "main" ;;
    esac ;;
esac
"""

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None
    or shutil.which("jq") is None
    or shutil.which("git") is None,
    reason="requires bash, jq and git on PATH",
)


class Env:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp = tmp_path
        self.bare = tmp_path / "bare"
        self.root = tmp_path / "root"
        self.root.mkdir()
        stub_dir = tmp_path / "bin"
        stub_dir.mkdir()
        gh = stub_dir / "gh"
        gh.write_text(GH_STUB, newline="\n")
        gh.chmod(0o755)
        self.gh_log = tmp_path / "gh.log"
        gitconfig = tmp_path / "gitconfig"
        gitconfig.write_text(
            "[user]\n\tname = Test\n\temail = test@example.com\n"
            "[init]\n\tdefaultBranch = main\n"
            "[commit]\n\tgpgsign = false\n"
            "[uploadpack]\n\tallowFilter = true\n"
            f'[url "{self.bare.as_uri()}/"]\n\tinsteadOf = https://github.com/\n',
            newline="\n",
        )
        self.env = {
            **base_env(),
            "PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(tmp_path),
            "GIT_CONFIG_GLOBAL": str(gitconfig),
            "GIT_CONFIG_NOSYSTEM": "1",
            "GH_LOG": str(self.gh_log),
            "REPOSYNC_BLACKLIST": BLACKLIST,
        }
        for path in SYNCED + NEVER_CLONED:
            self._make_bare(path)

    def git(self, *args: str, cwd: Path) -> str:
        res = subprocess.run(
            ["git", *args], cwd=cwd, env=self.env,
            capture_output=True, text=True, check=True,
        )
        return res.stdout.strip()

    def _make_bare(self, path: str) -> None:
        bare = self.bare / ORG / f"{path}.git"
        bare.parent.mkdir(parents=True, exist_ok=True)
        self.git("init", "-q", "--bare", "-b", "main", str(bare), cwd=self.tmp)
        work = self.tmp / "seed" / path
        self.git("clone", "-q", str(bare), str(work), cwd=self.tmp)
        (work / "README").write_text(f"{path}\n", newline="\n")
        self.git("add", "README", cwd=work)
        self.git("commit", "-q", "-m", "init", cwd=work)
        self.git("push", "-q", "origin", "main", cwd=work)

    def advance(self, path: str, date: str | None = None) -> str:
        """Push a new commit to the bare repo's main; return its SHA."""
        work = self.tmp / "seed" / path
        with (work / "CHANGES").open("a") as fh:
            fh.write("more\n")
        self.git("add", "CHANGES", cwd=work)
        if date:
            subprocess.run(
                ["git", "commit", "-q", "-m", "advance"], cwd=work, check=True,
                env={**self.env, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
            )
        else:
            self.git("commit", "-q", "-m", "advance", cwd=work)
        self.git("push", "-q", "origin", "main", cwd=work)
        return self.git("rev-parse", "HEAD", cwd=work)

    def checkout(self, path: str) -> Path:
        return self.root / path / f"{path.rsplit('/', 1)[-1]}-main"

    def head(self, path: str) -> str:
        return self.git("rev-parse", "HEAD", cwd=self.checkout(path))

    def run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [BASH, str(REPOSYNC), "--org", ORG, "--root", str(self.root),
             "--quiet", *args],
            capture_output=True, text=True, env=self.env, timeout=120,
        )


def _section(output: str, heading: str) -> list[str]:
    """Lines under a summary heading such as 'Uncommitted changes (1):'."""
    lines = output.splitlines()
    for i, line in enumerate(lines):
        if line.startswith(f"{heading} ("):
            body = []
            for entry in lines[i + 1:]:
                if not entry.strip():
                    break
                body.append(entry)
            return body
    return []


@pytest.fixture
def env(tmp_path: Path) -> Env:
    return Env(tmp_path)


def test_porcelain_lists_paths_deduped_and_filtered(env: Env) -> None:
    res = env.run("--porcelain")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == SYNCED
    assert (env.root / ".gh_archived_repos").read_text().split() == ["arch-one"]


def test_dry_run_creates_no_checkout(env: Env) -> None:
    res = env.run("--dry-run")
    assert res.returncode == 0, res.stderr
    created = {p.name for p in env.root.iterdir()} - {".gh_archived_repos"}
    assert created == set(), created
    assert "gh repo clone" not in env.gh_log.read_text()


def test_first_run_clones_into_path_layout(env: Env) -> None:
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    for path in SYNCED:
        checkout = env.checkout(path)
        assert (checkout / ".git").is_dir(), f"{path} not cloned at {checkout}"
        assert (env.root / path / "worktree").is_dir()
        assert env.git("branch", "--show-current", cwd=checkout) == "main"
        assert (checkout / "README").read_text() == f"{path}\n"
    for path in NEVER_CLONED:
        assert not (env.root / path).exists(), f"{path} should not be cloned"
    assert "Up-to-date: 0 | Updated: 4 | Failed: 0" in res.stdout
    assert sorted(_section(res.stdout, "Updated")) == SYNCED
    clones = [ln for ln in env.gh_log.read_text().splitlines()
              if ln.startswith("gh repo clone")]
    assert sorted(ln.split()[3] for ln in clones) == [f"{ORG}/{p}" for p in SYNCED]


def test_the_old_blacklist_variable_still_skips_and_warns(env: Env) -> None:
    """#1717: GHSYNC_BLACKLIST, the variable's name before the rename, is still read."""
    env.env.pop("REPOSYNC_BLACKLIST")
    env.env["GHSYNC_BLACKLIST"] = BLACKLIST
    res = env.run("--porcelain")
    assert res.returncode == 0, res.stderr
    assert res.stdout.splitlines() == SYNCED
    assert "GHSYNC_BLACKLIST is deprecated; use REPOSYNC_BLACKLIST" in res.stderr


def test_the_new_blacklist_variable_prints_no_warning(env: Env) -> None:
    res = env.run("--porcelain")
    assert res.returncode == 0, res.stderr
    assert "deprecated" not in res.stderr


def test_second_run_is_up_to_date(env: Env) -> None:
    assert env.run().returncode == 0
    before = {p: env.head(p) for p in SYNCED}
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    assert {p: env.head(p) for p in SYNCED} == before
    assert "Up-to-date: 4 | Updated: 0 | Failed: 0" in res.stdout
    assert _section(res.stdout, "Updated") == []


def test_behind_uncommitted_and_branch_states(env: Env) -> None:
    """One run, three states: behind, uncommitted edit, non-default branch."""
    assert env.run().returncode == 0

    # Behind: the flat repo fast-forwards.
    alpha_new = env.advance("alpha")

    # Uncommitted: an unstaged edit to a tracked file in the nested checkout.
    # The checkout is fetched (origin/main advances) but not pulled.
    nested = env.checkout("ns/nested")
    nested_head = env.head("ns/nested")
    nested_new = env.advance("ns/nested")
    (nested / "README").write_text("local edit\n", newline="\n")

    # Non-default branch: the dotted name is on a feature branch.
    dotted = env.checkout("dotted.name-x")
    env.git("checkout", "-q", "-b", "feature", cwd=dotted)

    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr

    assert env.head("alpha") == alpha_new
    assert _section(res.stdout, "Updated") == ["alpha"]

    assert env.head("ns/nested") == nested_head
    assert env.git("rev-parse", "origin/main", cwd=nested) == nested_new
    assert (nested / "README").read_text() == "local edit\n"
    assert _section(res.stdout, "Uncommitted changes") == ["ns/nested"]

    assert env.git("branch", "--show-current", cwd=dotted) == "feature"
    assert _section(res.stdout, "Not on default branch") == ["dotted.name-x (feature)"]

    # The basename twin of alpha is untouched and still current.
    assert "Up-to-date: 1 | Updated: 1 | Failed: 0 | Uncommitted: 1 | Branch issues: 1" in res.stdout


def test_staged_change_is_also_uncommitted(env: Env) -> None:
    assert env.run().returncode == 0
    checkout = env.checkout("ns/alpha")
    head = env.head("ns/alpha")
    env.advance("ns/alpha")
    (checkout / "README").write_text("staged edit\n", newline="\n")
    env.git("add", "README", cwd=checkout)
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    assert env.head("ns/alpha") == head
    assert _section(res.stdout, "Uncommitted changes") == ["ns/alpha"]


def test_failed_clone_removes_only_its_own_directories(env: Env) -> None:
    """A failed nested clone leaves its sibling under the shared parent."""
    rmtree(env.bare / ORG / "ns" / "nested.git")
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    assert _section(res.stdout, "Failed") == ["ns/nested"]
    assert not (env.root / "ns" / "nested").exists()
    assert (env.checkout("ns/alpha") / ".git").is_dir()


def test_quiet_clone_passes_q_to_git(env: Env) -> None:
    """Under --quiet, gh repo clone forwards -q so git prints no Cloning line,
    and reposync prints no Cloning / Cloned line of its own."""
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    clones = [ln for ln in env.gh_log.read_text().splitlines()
              if ln.startswith("gh repo clone")]
    assert clones and all(ln.endswith(" -- -c core.longpaths=true -q") for ln in clones), clones
    assert "*** Cloning" not in res.stdout
    assert "*** Cloned" not in res.stdout


# ---- Windows long paths (core.longpaths) -----------------------------------


def test_github_clone_carries_core_longpaths(env: Env) -> None:
    """Every clone passes -c core.longpaths=true to git clone, so the first
    checkout already has it; the clone keeps it in its config."""
    res = env.run()
    assert res.returncode == 0, res.stdout + res.stderr
    for path in SYNCED:
        assert " -- -c core.longpaths=true " in _clone_line(env, path) + " "
        assert _config(env, env.checkout(path), "core.longpaths") == "true"


def test_gitlab_clone_carries_core_longpaths(tmp_path: Path) -> None:
    gl = GitLabEnv(tmp_path)
    trace = tmp_path / "git-trace.log"
    res = gl.run("--host", GITLAB_HOST, "--quiet", root=gl.root,
                 env={"GIT_TRACE": str(trace)})
    assert res.returncode == 0, res.stdout + res.stderr
    clones = [ln for ln in trace.read_text().splitlines()
              if "built-in: git clone " in ln]
    assert len(clones) == len(GITLAB_SYNCED), clones
    assert all(" clone -q -c core.longpaths=true " in ln for ln in clones), clones
    for path in GITLAB_SYNCED:
        assert gitlab_config(gl, gl.checkout(path), "core.longpaths") == "true"


def test_filename_too_long_is_named_in_failed_summary(env: Env) -> None:
    res = subprocess.run(
        [BASH, str(REPOSYNC), "--org", ORG, "--root", str(env.root), "--quiet"],
        capture_output=True, text=True, timeout=120,
        env={**env.env, "GH_CLONE_TOO_LONG": f"{ORG}/ns/nested"},
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert _section(res.stdout, "Failed") == [
        "ns/nested (failed: path too long, see core.longpaths)"
    ]
    assert "Filename too long" in res.stdout
    assert not (env.root / "ns" / "nested").exists()


# ---- analysis-only mirrors: --partial / --filter, --shallow-since ----------


def _config(env: Env, cwd: Path, key: str) -> str | None:
    res = subprocess.run(
        ["git", "config", "--get", key], cwd=cwd, env=env.env,
        capture_output=True, text=True,
    )
    return res.stdout.strip() if res.returncode == 0 else None


def _missing_objects(env: Env, cwd: Path) -> list[str]:
    out = env.git("rev-list", "--objects", "--missing=print", "--all", cwd=cwd)
    return [ln for ln in out.splitlines() if ln.startswith("?")]


def _clone_line(env: Env, path: str) -> str:
    return next(ln for ln in env.gh_log.read_text().splitlines()
                if ln.startswith(f"gh repo clone {ORG}/{path} "))


def test_partial_clone_keeps_history_without_historic_blobs(env: Env) -> None:
    env.advance("alpha")
    env.advance("alpha")
    res = env.run("--partial")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "filtering not recognized" not in res.stdout + res.stderr
    assert _clone_line(env, "alpha").endswith(" -- -c core.longpaths=true --filter=blob:none -q")
    checkout = env.checkout("alpha")
    assert _config(env, checkout, "remote.origin.partialclonefilter") == "blob:none"
    # The first CHANGES blob is history-only, so the partial clone lacks it.
    assert _missing_objects(env, checkout)
    seed = env.tmp / "seed" / "alpha"
    log = ("log", "--name-only", "--format=%H %s")
    assert env.git(*log, cwd=checkout) == env.git(*log, cwd=seed)


def test_filter_spec_is_passed_through(env: Env) -> None:
    res = env.run("--filter=tree:0", "--limit", "1")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _clone_line(env, "alpha").endswith(" -- -c core.longpaths=true --filter=tree:0 -q")


def test_shallow_since_truncates_history(env: Env) -> None:
    new = env.advance("alpha", date="2099-01-01T00:00:00")
    res = env.run("--shallow-since", "2098-01-01")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _clone_line(env, "alpha").endswith(" -- -c core.longpaths=true --shallow-since=2098-01-01 -q")
    checkout = env.checkout("alpha")
    assert env.git("rev-parse", "--is-shallow-repository", cwd=checkout) == "true"
    assert env.git("rev-list", "HEAD", cwd=checkout).split() == [new]


def test_clone_flags_never_convert_an_existing_full_clone(env: Env) -> None:
    assert env.run().returncode == 0
    new = env.advance("alpha", date="2099-01-01T00:00:00")
    res = env.run("--partial", "--shallow-since", "2098-01-01")
    assert res.returncode == 0, res.stdout + res.stderr
    checkout = env.checkout("alpha")
    assert env.head("alpha") == new
    assert env.git("rev-parse", "--is-shallow-repository", cwd=checkout) == "false"
    assert _config(env, checkout, "remote.origin.partialclonefilter") is None
    assert _config(env, checkout, "remote.origin.promisor") is None
    assert _missing_objects(env, checkout) == []


@pytest.mark.parametrize(
    "args",
    [["--filter="], ["--shallow-since="], ["--filter"], ["--filter", "--limit"],
     ["--shallow-since", "--dry-run"]],
)
def test_clone_flag_without_value_fails(env: Env, args: list[str]) -> None:
    res = env.run(*args)
    assert res.returncode != 0
    assert "needs a" in res.stdout + res.stderr
    assert not env.gh_log.exists()


def test_partial_without_quiet_omits_q(env: Env) -> None:
    res = subprocess.run(
        [BASH, str(REPOSYNC), "--org", ORG, "--root", str(env.root),
         "--partial", "--limit", "1"],
        capture_output=True, text=True, env=env.env, timeout=120,
    )
    assert res.returncode == 0, res.stdout + res.stderr
    assert _clone_line(env, "alpha").endswith(" -- -c core.longpaths=true --filter=blob:none")
    checkout = env.checkout("alpha")
    assert _config(env, checkout, "remote.origin.partialclonefilter") == "blob:none"
