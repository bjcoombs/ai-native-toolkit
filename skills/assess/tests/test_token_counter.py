"""Tests for lib/instructions/token_counter.py: every reading names its counter, ctok when it
imports and the 4-characters estimate otherwise, and the module never needs ctok installed."""
from __future__ import annotations

import importlib.metadata
import math
import re
import sys
import types
from collections.abc import Iterator
from pathlib import Path

import pytest

import lib.instructions.token_counter as tc
from lib.instructions.instruction_placement import est_tokens
from lib.instructions.token_counter import ESTIMATE_FAMILY, count_tokens


@pytest.fixture(autouse=True)
def _fresh_ctok_lookup() -> Iterator[None]:
    """The ctok lookup is cached once per process; each test starts and ends with it cleared."""
    tc._load_ctok.cache_clear()
    yield
    tc._load_ctok.cache_clear()


def _fake_ctok(monkeypatch: pytest.MonkeyPatch, version: str = "9.9.9") -> list[tuple[str, str]]:
    """Put a stand-in ``ctok`` in ``sys.modules`` that records its calls and counts one token
    per word; the real package is never installed or imported."""
    calls: list[tuple[str, str]] = []

    def token_count(text: str, family: str = "3.0") -> int:
        calls.append((text, family))
        return len(text.split())

    fake = types.ModuleType("ctok")
    fake.token_count = token_count  # type: ignore[attr-defined]
    fake.__version__ = version  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctok", fake)
    monkeypatch.setattr(tc, "_package_version", lambda _mod: version)
    return calls


def _no_ctok(monkeypatch: pytest.MonkeyPatch) -> None:
    # A None entry makes ``import ctok`` raise ImportError, as a missing package does.
    monkeypatch.setitem(sys.modules, "ctok", None)


def test_ctok_present_names_the_ctok_family(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _fake_ctok(monkeypatch, "1.4.0")
    reading = count_tokens("three short words")
    assert reading == {"tokens": 3, "family": f"ctok_v{tc.CTOK_FAMILY}:1.4.0"}
    # The family is passed explicitly as a string: ctok rejects a float version.
    assert calls == [("three short words", tc.CTOK_FAMILY)]
    assert isinstance(tc.CTOK_FAMILY, str)


def test_ctok_missing_falls_back_to_the_estimate(monkeypatch: pytest.MonkeyPatch) -> None:
    _no_ctok(monkeypatch)
    text = "x" * 4097
    reading = count_tokens(text)
    assert reading == {"tokens": math.ceil(len(text) / 4), "family": ESTIMATE_FAMILY}
    assert ESTIMATE_FAMILY == "estimate_chars_4"
    assert reading["tokens"] == est_tokens(text)


def test_regex_missing_inside_ctok_falls_back_without_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    # ctok's one dependency, ``regex``, is compiled; when it is absent ``import ctok`` raises
    # ModuleNotFoundError from inside the package.
    def _broken_import(name: str) -> types.ModuleType:
        raise ModuleNotFoundError("No module named 'regex'", name="regex")

    monkeypatch.setattr(tc.importlib, "import_module", _broken_import)
    # ctok is installed but cannot load: the family records it, unlike an absent ctok.
    assert count_tokens("abcdefgh") == {"tokens": 2, "family": f"{ESTIMATE_FAMILY}:ctok_import_error"}


@pytest.mark.parametrize("error", [TypeError, ValueError, KeyError, RuntimeError])
def test_ctok_raising_at_count_time_falls_back(monkeypatch: pytest.MonkeyPatch, error: type[Exception]) -> None:
    _fake_ctok(monkeypatch)

    def _raises(text: str, family: str = "3.0") -> int:
        raise error("ctok failed")

    monkeypatch.setattr(sys.modules["ctok"], "token_count", _raises)
    assert count_tokens("abcd") == {"tokens": 1, "family": f"{ESTIMATE_FAMILY}:ctok_count_error"}


def test_ctok_failing_to_load_its_vocabulary_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    def _broken_import(name: str) -> types.ModuleType:
        raise OSError("vocabulary file missing")

    monkeypatch.setattr(tc.importlib, "import_module", _broken_import)
    assert count_tokens("abcd") == {"tokens": 1, "family": f"{ESTIMATE_FAMILY}:ctok_import_error"}


def test_ctok_lookup_runs_once_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def _broken_import(name: str) -> types.ModuleType:
        calls.append(name)
        raise ModuleNotFoundError("No module named 'ctok'", name="ctok")

    monkeypatch.setattr(tc.importlib, "import_module", _broken_import)
    count_tokens("abcd")
    count_tokens("efgh")
    assert calls == ["ctok"]


def test_ctok_without_token_count_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    # A ctok whose API moved (#1910): the family names it rather than falling back silently.
    monkeypatch.setitem(sys.modules, "ctok", types.ModuleType("ctok"))
    assert count_tokens("abcd") == {"tokens": 1, "family": f"{ESTIMATE_FAMILY}:ctok_api_missing"}


def test_ctok_rejecting_the_call_signature_names_the_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    # A signature change (the family argument dropped) raises TypeError at the call.
    fake = types.ModuleType("ctok")
    fake.token_count = lambda text: len(text)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctok", fake)
    assert count_tokens("abcd") == {"tokens": 1, "family": f"{ESTIMATE_FAMILY}:ctok_count_error"}


@pytest.mark.parametrize("family", [
    f"ctok_v{tc.CTOK_FAMILY}:1.4.0", f"ctok_v{tc.CTOK_FAMILY}:12.345.6789.post1",
    f"{ESTIMATE_FAMILY}:ctok_import_error", f"{ESTIMATE_FAMILY}:ctok_api_missing",
    f"{ESTIMATE_FAMILY}:ctok_count_error",
])
def test_families_survive_counts_only(family: str) -> None:
    # token_family is a counts-only ``token``: a family the slug rule drops would hide the counter.
    from lib.counts_only.counts_only_rules import TOKEN_RE
    assert TOKEN_RE.match(family)


def test_empty_text_carries_the_failure_family(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "ctok", types.ModuleType("ctok"))
    assert count_tokens("") == {"tokens": 0, "family": f"{ESTIMATE_FAMILY}:ctok_api_missing"}


def test_ctok_requirement_pins_an_exact_version_for_its_python_floor() -> None:
    # ctok needs Python 3.12; the marker keeps a 3.11 core run resolvable (it reads the estimate).
    assert re.fullmatch(r"ctok==\d+\.\d+\.\d+; python_version >= '3\.12'", tc.CTOK_REQUIREMENT)


_SKILL_DIR = Path(__file__).resolve().parents[1]


def test_skill_core_runs_declare_ctok() -> None:
    # The map's readings are taken by assess_core.py; the /assess core runs opt in to ctok with
    # ``--with`` so the Assess Gate action and other core callers do not download it (#1910).
    # Every ``uv run`` of the core in the skill's instructions, scoped runs included.
    runs = [(doc.name, line) for doc in [_SKILL_DIR / "SKILL.md", *sorted((_SKILL_DIR / "references").glob("*.md"))]
            for line in doc.read_text(encoding="utf-8").splitlines()
            if line.startswith("uv run ") and "scripts/assess_core.py" in line]
    assert len(runs) >= 3
    for name, line in runs:
        assert line.startswith(f'uv run --with "{tc.CTOK_REQUIREMENT}" '), (name, line)


@pytest.mark.parametrize("present", [True, False])
def test_empty_text_reads_zero_tokens(monkeypatch: pytest.MonkeyPatch, present: bool) -> None:
    if present:
        _fake_ctok(monkeypatch)
    else:
        _no_ctok(monkeypatch)
    assert count_tokens("")["tokens"] == 0


def test_package_version_reads_dunder_version_when_metadata_is_absent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _not_installed(name: str) -> str:
        raise importlib.metadata.PackageNotFoundError(name)

    # Independent of whether ctok happens to be installed in the test environment.
    monkeypatch.setattr(tc.importlib.metadata, "version", _not_installed)
    fake = types.ModuleType("ctok_not_installed_1892")
    fake.__version__ = "2.0.0"  # type: ignore[attr-defined]
    assert tc._package_version(fake) == "2.0.0"
    assert tc._package_version(types.ModuleType("ctok_not_installed_1892")) == "unknown"


def test_module_makes_no_network_call() -> None:
    source = Path(tc.__file__).read_text(encoding="utf-8")
    for name in ("socket", "urllib", "http", "requests", "httpx", "anthropic"):
        assert f"import {name}" not in source
        assert f"from {name}" not in source
