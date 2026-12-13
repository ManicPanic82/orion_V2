"""Windows named-pipe transport with a custom DACL.

Server pipes are created with an explicit security descriptor that grants
full access only to LocalSystem, Administrators and the current user, and
with ``PIPE_REJECT_REMOTE_CLIENTS`` so a remote logon cannot connect even
if it somehow held a granted SID. There is no Everyone / Users / ANONYMOUS
/ NETWORK ACE: every other principal is denied by the kernel.

Messages use the framing in :mod:`orion.infrastructure.ipc.framing`
(4-byte LE length prefix + UTF-8 JSON) and the pipe runs in message mode,
so one WriteFile is one frame.
"""

from __future__ import annotations

import contextlib
import time
from types import TracebackType
from typing import Any

import pywintypes
import win32api
import win32file
import win32pipe
import win32security
import winerror

from orion.infrastructure.ipc import framing

# Callers catch this instead of importing pywintypes: the Windows API
# surface stays inside the infrastructure layer.
PIPE_ERROR = pywintypes.error

PIPE_PREFIX = r"\\.\pipe"
DEFAULT_PIPE_NAME = "orion-resident"
BUFFER_SIZE = 64 * 1024
MAX_INSTANCES = 1


def pipe_path(name: str = DEFAULT_PIPE_NAME) -> str:
    return rf"{PIPE_PREFIX}\{name}"


def current_user_sid_string() -> str:
    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32security.TOKEN_QUERY)
    sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    return str(win32security.ConvertSidToStringSid(sid))


def pipe_sddl(user_sid: str | None = None) -> str:
    """DACL granting full access only to SYSTEM, Administrators, the user.

    Other users, ANONYMOUS, Everyone, Users and NETWORK are not granted
    anything, so the default-deny DACL rejects them.
    """
    sid = user_sid or current_user_sid_string()
    return f"D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GA;;;{sid})"


def _security_attributes(sddl: str) -> Any:
    descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        sddl, win32security.SDDL_REVISION_1
    )
    attributes = win32security.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    attributes.bInheritHandle = False
    return attributes


def describe_pipe_security(handle: Any) -> dict[str, Any]:
    """Read back the DACL actually applied to an open pipe handle.

    Returns ACEs as ``{ace_type, mask, sid}`` plus the owner SID. Used as
    evidence that the created pipe carries exactly the intended DACL.
    """
    info = win32security.GetSecurityInfo(
        handle,
        win32security.SE_KERNEL_OBJECT,
        win32security.DACL_SECURITY_INFORMATION | win32security.OWNER_SECURITY_INFORMATION,
    )
    dacl = info.GetSecurityDescriptorDacl()
    aces: list[dict[str, Any]] = []
    if dacl is not None:
        for index in range(dacl.GetAceCount()):
            ace = dacl.GetAce(index)
            if len(ace) == 4:  # (ace_type, flags, mask, sid) on older pywin32
                ace_type, _flags, mask, sid = ace
            else:  # ((ace_type, flags), mask, sid) on pywin32 312
                (ace_type, _flags), mask, sid = ace
            aces.append(
                {
                    "ace_type": ace_type,
                    "mask": mask,
                    "sid": str(win32security.ConvertSidToStringSid(sid)),
                }
            )
    owner = info.GetSecurityDescriptorOwner()
    return {
        "owner": str(win32security.ConvertSidToStringSid(owner)) if owner is not None else None,
        "aces": aces,
    }


class PipeServer:
    """One-instance message-mode named-pipe server."""

    def __init__(self, name: str = DEFAULT_PIPE_NAME, sddl: str | None = None) -> None:
        self.path = pipe_path(name)
        self.sddl = sddl or pipe_sddl()
        self.handle: Any = None

    def create(self) -> PipeServer:
        self.handle = win32pipe.CreateNamedPipe(
            self.path,
            win32pipe.PIPE_ACCESS_DUPLEX,
            win32pipe.PIPE_TYPE_MESSAGE
            | win32pipe.PIPE_READMODE_MESSAGE
            | win32pipe.PIPE_WAIT
            | win32pipe.PIPE_REJECT_REMOTE_CLIENTS,
            MAX_INSTANCES,
            BUFFER_SIZE,
            BUFFER_SIZE,
            0,
            _security_attributes(self.sddl),
        )
        return self

    def accept(self) -> None:
        """Block until a client connects."""
        win32pipe.ConnectNamedPipe(self.handle, None)

    def recv(self) -> dict[str, Any]:
        _hr, data = win32file.ReadFile(self.handle, BUFFER_SIZE)
        return framing.unpack(data)

    def send(self, envelope: dict[str, Any]) -> None:
        win32file.WriteFile(self.handle, framing.pack(envelope))

    def disconnect(self) -> None:
        """Disconnect so the next accept() can serve another client."""
        with contextlib.suppress(pywintypes.error):
            win32pipe.DisconnectNamedPipe(self.handle)

    def close(self) -> None:
        if self.handle is not None:
            with contextlib.suppress(pywintypes.error):
                win32pipe.DisconnectNamedPipe(self.handle)
            win32file.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self) -> PipeServer:
        return self.create()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()


class PipeClient:
    """Client for the Orion resident pipe."""

    def __init__(self, name: str = DEFAULT_PIPE_NAME) -> None:
        self.path = pipe_path(name)
        self.handle: Any = None

    def connect(self, timeout_s: float = 5.0) -> PipeClient:
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                self.handle = win32file.CreateFile(
                    self.path,
                    win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                    0,
                    None,
                    win32file.OPEN_EXISTING,
                    0,
                    None,
                )
                win32pipe.SetNamedPipeHandleState(
                    self.handle, win32pipe.PIPE_READMODE_MESSAGE, None, None
                )
                return self
            except pywintypes.error as exc:
                retryable = exc.winerror in (
                    winerror.ERROR_PIPE_BUSY,
                    winerror.ERROR_FILE_NOT_FOUND,
                )
                if retryable and time.monotonic() < deadline:
                    time.sleep(0.05)
                    continue
                raise

    def recv(self) -> dict[str, Any]:
        _hr, data = win32file.ReadFile(self.handle, BUFFER_SIZE)
        return framing.unpack(data)

    def send(self, envelope: dict[str, Any]) -> None:
        win32file.WriteFile(self.handle, framing.pack(envelope))

    def close(self) -> None:
        if self.handle is not None:
            win32file.CloseHandle(self.handle)
            self.handle = None

    def __enter__(self) -> PipeClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
