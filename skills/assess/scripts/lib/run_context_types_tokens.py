"""The token reading ``lib/instructions/token_counter.py`` returns (#1892).

``TokenReading`` pairs a count with the counter that produced it, so no caller sees a bare number.
"""
from __future__ import annotations

from typing import TypedDict

__all__ = ["TokenReading"]


class TokenReading(TypedDict):
    tokens: int  # the token count of the text, 0 for empty text
    family: str  # the counter: "ctok_v<family>:<package version>", "estimate_chars_4" or "estimate_chars_4:ctok_<failure>"
