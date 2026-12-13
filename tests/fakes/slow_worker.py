"""Test-only worker entrypoint: sleeps, then reports success."""

from __future__ import annotations

import time
from typing import Any

from orion.capabilities.base import CapabilityResult


def main(args: dict[str, Any]) -> CapabilityResult:
    time.sleep(float(args.get("seconds", 30)))
    return CapabilityResult(success=True, output={"slept": True})
