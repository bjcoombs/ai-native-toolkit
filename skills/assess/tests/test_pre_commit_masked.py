"""A pre-commit hook that masks its own failure is no gate and no secrets guard (issue #1751)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from lib.counts_only.content_free import counts_only
from lib.instructions.guardrails import scan_guardrails
from lib.secrets_guard import scan_secrets_guard

CONFIG = ".pre-commit-config.yaml"


def _local(*hooks: str) -> str:
    return "repos:\n  - repo: local\n    hooks:\n" + "".join(hooks)


def _hook(hook_id: str, entry: str, extra: str = "") -> str:
    return (f"      - id: {hook_id}\n        name: {hook_id}\n        language: system\n"
            f"        entry: {entry}\n{extra}")


MASKED = _hook("sizecheck", """bash -c 'uv run sizecheck || printf "not enforced yet\\n"'""")
UNMASKED = _hook("lintcheck", "uv run lintcheck")
GITLEAKS_MASKED = _hook("gitleaks", "bash -c 'gitleaks protect --staged || true'")
FAILS_AFTER_PRINT = _hook("gitleaks", "bash -c 'gitleaks protect --staged || (echo leak; exit 1)'")


def _repo(root: Path, config: str, extra: dict[str, str] | None = None) -> Path:
    for rel, text in {CONFIG: config, **(extra or {})}.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _gates(root: Path) -> tuple[list[str], list[str]]:
    block = scan_guardrails(root, [], None)
    return [gate["kind"] for gate in block["gates"]], block["masked_hooks"]


@pytest.mark.parametrize(("config", "gates", "masked", "tools"), [
    (_local(MASKED), [], ["sizecheck"], []),
    (_local(MASKED, UNMASKED), ["pre_commit"], ["sizecheck"], []),
    (_local(GITLEAKS_MASKED), [], ["gitleaks"], []),
    (_local(FAILS_AFTER_PRINT), ["pre_commit"], [], ["gitleaks"]),
], ids=["only-masked", "one-unmasked", "masked-gitleaks", "fails-after-printing"])
def test_the_issue_fixtures(tmp_path: Path, config: str, gates: list[str], masked: list[str],
                            tools: list[str]) -> None:
    root = _repo(tmp_path, config)
    assert _gates(root) == (gates, masked)
    guard = scan_secrets_guard(root)
    assert guard["pre_commit"]["tools"] == tools
    assert guard["configured"] is bool(tools)


@pytest.mark.parametrize("entry", [
    "bash -c 'uv run x || true'",
    "bash -c 'uv run x || :'",
    "bash -c 'uv run x || echo skipped'",
    "bash -c 'uv run x || printf skipped'",
    "bash -c 'uv run x || { echo skipped; }'",
    "bash -c 'uv run x || (echo skipped; true)'",
    "bash -c 'uv run x; exit 0'",
    "bash -c 'cd sub && uv run x || true'",
    "sh -c 'uv run x || true'",
    "/usr/bin/env bash -c 'uv run x || true'",
    "bash -ec 'uv run x || true'",
    "uv run x || true",
    "\"bash -c 'uv run x || true'\"",
    "'bash -c \"uv run x || true\"'",
    "|\n          bash -c '\n            uv run x || true\n          '",
    ">-\n          bash -c\n          'uv run x || true'",
    "bash -c\n          'uv run x || true'",
    "bash -euo pipefail -c 'uv run x || true'",
    "bash -c 'for f in \"$@\"; do uv run x \"$f\" || true; done' --",
    "|\n          uv run x\n          exit 0",
])
def test_masked_entry_forms(tmp_path: Path, entry: str) -> None:
    assert _gates(_repo(tmp_path, _local(_hook("x", entry)))) == ([], ["x"])


@pytest.mark.parametrize("entry", [
    "uv run x",
    "bash scripts/x.sh",
    "bash -c 'uv run x'",
    "bash -c 'uv run x || exit 1'",
    "bash -c 'uv run x || { echo failed; false; }'",
    "bash -c 'uv run x || echo failed && exit 1'",
    "bash -c 'uv run x || exit 1; exit 0'",
    "bash -ec 'uv run x; exit 0'",
    "bash -c 'set -e; uv run x; exit 0'",
    "bash -c 'uv run x || true; uv run y'",
    "bash -c 'uv run x || ./notify.sh'",
    "uv run x --message 'a || true'",
    "bash -c 'uv run x \"a || true\"'",
    "echo hello",
    "uv run x  # || true",
    "bash -c 'if [ -z \"$CI\" ]; then exit 0; fi; uv run x'",
    "bash -euo pipefail -c 'uv run x; exit 0'",
    "bash -c 'uv run x || true",
])
def test_entries_that_can_fail(tmp_path: Path, entry: str) -> None:
    assert _gates(_repo(tmp_path, _local(_hook("x", entry)))) == (["pre_commit"], [])


@pytest.mark.parametrize("hook", [
    _hook("x", "bash -c", "        args: ['uv run x || true']\n"),
    _hook("x", "bash", "        args: [-c, \"uv run x || true\"]\n"),
    _hook("x", "bash", "        args:\n          - -c\n          - uv run x || true\n"),
    _hook("x", "bash", "        args:\n        - -c\n        - |\n          uv run x || true\n"),
    _hook("x", "bash", "        args: [\n          '-c',\n          'uv run x || true',\n        ]\n"),
    _hook("x", "uv run x", "        args: [--exit-zero]\n"),
], ids=["script-in-args", "flow-args", "block-args", "block-scalar-arg", "multiline-flow", "exit-zero"])
def test_masks_read_from_args(tmp_path: Path, hook: str) -> None:
    assert _gates(_repo(tmp_path, _local(hook))) == ([], ["x"])


def test_an_args_operator_with_no_shell_is_an_argument(tmp_path: Path) -> None:
    hook = _hook("x", "uv run x", "        args: ['--skip', '||', 'true']\n")
    assert _gates(_repo(tmp_path, _local(hook))) == (["pre_commit"], [])


@pytest.mark.parametrize("language", ["pygrep", "fail"])
def test_an_entry_that_is_not_a_command_is_not_read(tmp_path: Path, language: str) -> None:
    hook = f"      - id: x\n        language: {language}\n        entry: 'foo || true'\n"
    assert _gates(_repo(tmp_path, _local(hook))) == (["pre_commit"], [])


def test_a_remote_hook_with_no_entry_still_counts(tmp_path: Path) -> None:
    config = (_local(MASKED) + "  - repo: https://github.com/gitleaks/gitleaks\n    rev: v8.18.0\n"
              "    hooks:\n      - id: gitleaks\n")
    root = _repo(tmp_path, config)
    assert _gates(root) == (["pre_commit"], ["sizecheck"])
    assert scan_secrets_guard(root)["pre_commit"]["tools"] == ["gitleaks"]


def test_a_remote_secrets_repo_whose_hooks_are_all_masked_is_no_guard(tmp_path: Path) -> None:
    config = ("repos:\n  - repo: https://github.com/gitleaks/gitleaks\n    rev: v8.18.0\n    hooks:\n"
              "      - id: gitleaks\n        entry: bash -c 'gitleaks protect || true'\n")
    assert scan_secrets_guard(_repo(tmp_path, config))["configured"] is False


def test_ci_running_a_masked_secrets_hook_is_no_ci_guard(tmp_path: Path) -> None:
    workflow = ("on: [push, pull_request]\njobs:\n  lint:\n    runs-on: ubuntu-latest\n    steps:\n"
                "      - run: pre-commit run --all-files\n")
    root = _repo(tmp_path, _local(GITLEAKS_MASKED, UNMASKED), {".github/workflows/lint.yml": workflow})
    block = scan_secrets_guard(root)
    assert block["ci"]["present"] is False and block["configured"] is False


def test_counts_only_drops_the_masked_hook_names(tmp_path: Path) -> None:
    block = scan_guardrails(_repo(tmp_path, _local(MASKED, UNMASKED)), [], None)
    kept = counts_only({"guardrails": dict(block)})["guardrails"]
    assert "sizecheck" not in json.dumps(kept)
    assert kept["masked_hooks"] == 1
