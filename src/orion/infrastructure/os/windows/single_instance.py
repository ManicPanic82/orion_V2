"""Single-instance guard — named Windows mutex (Phase 1).

The name is version-scoped (``Local\\OrionV2Resident`` by default) so it
cannot collide with a running legacy Orion V1 process (ADR-027). The mutex
is per logon session (``Local`` namespace), matching the per-user resident.
"""

from __future__ import annotations

from types import TracebackType

import win32api
import win32event
import winerror


class AlreadyRunning(RuntimeError):
    """Another Orion resident owns the singleton mutex."""


class SingleInstance:
    """Own a named mutex for the lifetime of the process/context."""

    def __init__(self, name: str = "Local\\OrionV2Resident") -> None:
        self.name = name
        self.handle: object | None = None

    def acquire(self) -> SingleInstance:
        if self.handle is not None:
            raise RuntimeError(f"Mutex already acquired by this object: {self.name}")
        handle = win32event.CreateMutex(None, False, self.name)
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            win32api.CloseHandle(handle)
            raise AlreadyRunning(f"Another instance owns {self.name}")
        self.handle = handle
        return self

    def release(self) -> None:
        if self.handle is not None:
            win32api.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self) -> SingleInstance:
        return self.acquire()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()
