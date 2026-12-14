"""Elevation state (ROADMAP §5.1).

The installed resident is launched by the logon scheduled task with
highest privileges; the UI stays unelevated. Development runs (CI, tests,
one-folder verify) are not elevated, so elevation is only *required* when
explicitly requested (``--require-elevation``, used by the installed task).

UAC consent itself is interactive and cannot be automated; what is
testable is the decision: refuse installed-mode startup when unelevated.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ElevationStatus:
    required: bool
    elevated: bool
    ok: bool
    reason: str


def is_elevated() -> bool:
    """True when the current process token is elevated (UAC admin)."""
    import win32api
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    return bool(win32security.GetTokenInformation(token, win32security.TokenElevation))


def check_elevation(required: bool, elevated: bool | None = None) -> ElevationStatus:
    """Decide whether startup may proceed. ``elevated`` is injectable for tests."""
    actual = is_elevated() if elevated is None else elevated
    if not required:
        return ElevationStatus(False, actual, True, "elevation not required (development)")
    if actual:
        return ElevationStatus(True, True, True, "elevated")
    return ElevationStatus(
        True,
        False,
        False,
        "elevation required for installed mode: start from the logon task "
        "or an elevated shell (UAC)",
    )
