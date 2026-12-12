"""Repair — strict bounded repair of malformed structured output (§6.3).

At most ONE repair attempt; then the raw output is rejected and the task fails
honestly (never papered over).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


def repair_once(produce: Callable[[], T], validate: Callable[[T], bool]) -> T:
    """Call produce(); validate; if invalid, ONE repair call; else raise."""
    value = produce()
    if validate(value):
        return value
    repaired = produce()  # the single allowed repair attempt
    if validate(repaired):
        return repaired
    raise ValueError("Structured output invalid after one repair attempt")
