"""An offline Claude token count for text that names its counter on every reading (#1892).

``count_tokens(text)`` returns a ``TokenReading`` of ``{tokens, family}``. When the optional
package ctok (MIT, PyPI ``ctok``) imports, the count is ctok's reconstruction of Claude's
tokenizer for the ``CTOK_FAMILY`` family and ``family`` reads ``ctok_v<family>@<package
version>``. Otherwise, or when ctok's compiled dependency ``regex`` is missing, or ctok raises
any exception while loading or counting, the count is ``instruction_placement.est_tokens``
(``ceil(len(text) / 4)``) and ``family`` reads ``estimate_chars_4``. The fallback never raises. The ctok lookup runs once per
process.

ctok is an optional import, not a dependency of the deterministic core: the core runs with
``networkx`` and ``grimp`` only, and the scripts that render the instruction-file map (#1850)
declare ctok themselves. No network call: ctok counts offline, and this module imports nothing
that reaches the network. Existing readings (``skill_disclosure``, ``instruction_budget``, the
code heatmap) do not call this module and are unchanged.

Tests: ``tests/test_token_counter.py``.
"""

from __future__ import annotations

import functools
import importlib
import importlib.metadata
from types import ModuleType

from lib.instructions.instruction_placement import est_tokens
from lib.run_context_types_tokens import TokenReading

__all__ = ["CTOK_FAMILY", "ESTIMATE_FAMILY", "TokenReading", "count_tokens"]

# The ctok tokenizer family: "4.8" covers Opus 4.8, Sonnet 5 and later models. A string,
# because ctok rejects a float version (4.10 would read as 4.1).
CTOK_FAMILY = "4.8"
# The fallback's name: the 4-characters-per-token estimate the always-on budget uses.
ESTIMATE_FAMILY = "estimate_chars_4"


def _package_version(module: ModuleType) -> str:
    """ctok's installed version from package metadata, else its ``__version__``, else
    ``unknown``."""
    try:
        return importlib.metadata.version("ctok")
    except importlib.metadata.PackageNotFoundError:
        return str(getattr(module, "__version__", "unknown"))


@functools.cache
def _load_ctok() -> ModuleType | None:
    """The ctok module, or None when it cannot be imported; looked up once per process, so a
    missing or failing ctok is not searched for or reloaded on every count."""
    try:
        return importlib.import_module("ctok")
    except Exception:  # ctok or its ``regex`` dependency absent, or ctok fails to load its vocabulary
        return None


def _ctok_reading(text: str) -> TokenReading | None:
    """ctok's count of ``text``, or None when ctok cannot be imported or cannot count it."""
    ctok = _load_ctok()
    if ctok is None:
        return None
    token_count = getattr(ctok, "token_count", None)
    if not callable(token_count):
        return None
    try:
        tokens = int(token_count(text, CTOK_FAMILY))
    except Exception:  # any ctok failure on the text: the reading names the estimate instead
        return None
    return {"tokens": tokens, "family": f"ctok_v{CTOK_FAMILY}@{_package_version(ctok)}"}


def count_tokens(text: str) -> TokenReading:
    """The token count of ``text`` with the counter that produced it: ctok when it imports,
    the 4-characters estimate otherwise. Empty text reads 0 tokens under either counter."""
    if not text:
        reading = _ctok_reading(text)
        return {"tokens": 0, "family": reading["family"] if reading else ESTIMATE_FAMILY}
    return _ctok_reading(text) or {"tokens": est_tokens(text), "family": ESTIMATE_FAMILY}
