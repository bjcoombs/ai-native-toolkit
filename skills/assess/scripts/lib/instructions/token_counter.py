"""An offline Claude token count for text that names its counter on every reading (#1892).

``count_tokens(text)`` returns a ``TokenReading`` of ``{tokens, family}``. When the optional
package ctok (MIT, PyPI ``ctok``) imports, the count is ctok's reconstruction of Claude's
tokenizer for the ``CTOK_FAMILY`` family and ``family`` reads ``ctok_v<family>:<package
version>`` (a colon, not ``@``, so the counts-only ``token`` rule keeps it). Otherwise the
count is ``instruction_placement.est_tokens`` (``ceil(len(text) / 4)``) and ``family`` says
why (#1910):

- ``estimate_chars_4``: ctok is not installed.
- ``estimate_chars_4:ctok_import_error``: ctok is installed but raised while loading (its
  compiled dependency ``regex`` missing, a vocabulary file it cannot read).
- ``estimate_chars_4:ctok_api_missing``: ctok has no callable ``token_count``.
- ``estimate_chars_4:ctok_count_error``: ``token_count`` raised on the text, as a changed
  signature does.

So a ctok release that moves its API reads as a named failure, not as a quiet estimate. The
fallback never raises. The ctok lookup runs once per process.

ctok is an optional import, not a dependency of the deterministic core: the core declares
``networkx`` and ``grimp`` only, so the Assess Gate action and other core callers never
download it. The /assess skill opts in: its ``assess_core.py`` runs pass
``uv run --with "<CTOK_REQUIREMENT>"`` (``SKILL.md``; a test pins the two together), which
pins the version and, through a marker, skips ctok on Python 3.11, where it does not install.
No network call: ctok counts offline, and this module imports nothing that reaches the
network. Existing readings (``skill_disclosure``, ``instruction_budget``, the code heatmap) do
not call this module and are unchanged.

Tests: ``tests/test_token_counter.py``.
"""

from __future__ import annotations

import functools
import importlib
import importlib.metadata
from types import ModuleType

from lib.instructions.instruction_placement import est_tokens
from lib.run_context_types_tokens import TokenReading

__all__ = ["CTOK_FAMILY", "CTOK_REQUIREMENT", "ESTIMATE_FAMILY", "TokenReading", "count_tokens"]

# The ctok tokenizer family: "4.8" covers Opus 4.8, Sonnet 5 and later models. A string,
# because ctok rejects a float version (4.10 would read as 4.1).
CTOK_FAMILY = "4.8"
# The fallback's name: the 4-characters-per-token estimate the always-on budget uses.
ESTIMATE_FAMILY = "estimate_chars_4"
# What the /assess skill passes to ``uv run --with`` for its core runs: an exact pin, so a ctok
# release cannot change the readings unannounced, and the Python floor ctok itself requires.
CTOK_REQUIREMENT = "ctok==1.4.0; python_version >= '3.12'"


def _package_version(module: ModuleType) -> str:
    """ctok's installed version from package metadata, else its ``__version__``, else
    ``unknown``."""
    try:
        return importlib.metadata.version("ctok")
    except importlib.metadata.PackageNotFoundError:
        return str(getattr(module, "__version__", "unknown"))


@functools.cache
def _load_ctok() -> ModuleType | str:
    """The ctok module, or the fallback family naming why it is unusable; looked up once per
    process, so a missing or failing ctok is not searched for or reloaded on every count."""
    try:
        return importlib.import_module("ctok")
    except ModuleNotFoundError as exc:
        if exc.name == "ctok":  # not installed: the plain estimate, nothing failed
            return ESTIMATE_FAMILY
        return f"{ESTIMATE_FAMILY}:ctok_import_error"  # ``regex`` absent inside ctok
    except Exception:  # ctok fails to load its vocabulary, or any other load-time failure
        return f"{ESTIMATE_FAMILY}:ctok_import_error"


def _ctok_reading(text: str) -> TokenReading | str:
    """ctok's count of ``text``, or the fallback family naming why ctok could not count it."""
    ctok = _load_ctok()
    if isinstance(ctok, str):
        return ctok
    token_count = getattr(ctok, "token_count", None)
    if not callable(token_count):
        return f"{ESTIMATE_FAMILY}:ctok_api_missing"
    try:
        tokens = int(token_count(text, CTOK_FAMILY))
    except Exception:  # any ctok failure on the text, a changed signature among them
        return f"{ESTIMATE_FAMILY}:ctok_count_error"
    return {"tokens": tokens, "family": f"ctok_v{CTOK_FAMILY}:{_package_version(ctok)}"}


def count_tokens(text: str) -> TokenReading:
    """The token count of ``text`` with the counter that produced it: ctok when it imports,
    the 4-characters estimate otherwise, its family naming any ctok failure. Empty text reads
    0 tokens under either counter."""
    reading = _ctok_reading(text)
    if isinstance(reading, str):
        return {"tokens": est_tokens(text), "family": reading}
    return {"tokens": reading["tokens"] if text else 0, "family": reading["family"]}
