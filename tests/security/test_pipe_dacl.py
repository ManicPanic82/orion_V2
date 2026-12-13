"""Pipe DACL: only SYSTEM, Administrators and the current user may connect."""

from __future__ import annotations

import uuid

import pytest
import pywintypes
import win32api
import win32file
import win32security
import winerror

from orion.infrastructure.ipc.pipe import (
    PipeClient,
    PipeServer,
    current_user_sid_string,
    describe_pipe_security,
    pipe_path,
)

pytestmark = pytest.mark.security

SYSTEM_SID = "S-1-5-18"
ADMINS_SID = "S-1-5-32-544"
EVERYONE_SID = "S-1-1-0"


def _unique_pipe() -> str:
    return f"orion-dacl-{uuid.uuid4().hex[:8]}"


def test_dacl_grants_only_system_administrators_and_user() -> None:
    name = _unique_pipe()
    with PipeServer(name) as server:
        description = describe_pipe_security(server.handle)
    sids = {ace["sid"] for ace in description["aces"]}
    assert sids == {SYSTEM_SID, ADMINS_SID, current_user_sid_string()}
    # No Everyone / Users / ANONYMOUS / NETWORK grant.
    for denied in ("S-1-1-0", "S-1-5-32-545", "S-1-5-7", "S-1-5-2"):
        assert denied not in sids
    # Owner is the creating token's default owner (the user unelevated,
    # Administrators when elevated); the DACL above is the boundary.
    assert description["owner"] in {current_user_sid_string(), ADMINS_SID}


def test_restricted_token_without_granted_sid_is_denied() -> None:
    """A token restricted to Everyone (which has no ACE) must be refused."""
    name = _unique_pipe()
    with PipeServer(name):
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(),
            win32security.TOKEN_QUERY | win32security.TOKEN_DUPLICATE,
        )
        everyone = win32security.ConvertStringSidToSid(EVERYONE_SID)
        restricted = win32security.CreateRestrictedToken(token, 0, [], [], [(everyone, 0)])
        win32security.ImpersonateLoggedOnUser(restricted)
        try:
            with pytest.raises(pywintypes.error) as excinfo:
                win32file.CreateFile(
                    pipe_path(name),
                    win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                    0,
                    None,
                    win32file.OPEN_EXISTING,
                    0,
                    None,
                )
            assert excinfo.value.winerror == winerror.ERROR_ACCESS_DENIED
        finally:
            win32security.RevertToSelf()


def test_network_context_is_denied() -> None:
    """PIPE_REJECT_REMOTE_CLIENTS: an SMB (network logon) client is refused."""
    name = _unique_pipe()
    unreachable = (
        winerror.ERROR_BAD_NETPATH,
        winerror.ERROR_BAD_NET_NAME,
        winerror.ERROR_NETWORK_UNREACHABLE,
    )
    with PipeServer(name):
        for path in (rf"\\localhost\IPC$\{name}", rf"\\127.0.0.1\IPC$\{name}"):
            try:
                win32file.CreateFile(
                    path,
                    win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                    0,
                    None,
                    win32file.OPEN_EXISTING,
                    0,
                    None,
                )
            except pywintypes.error as exc:
                if exc.winerror in unreachable:
                    pytest.skip(f"SMB stack unavailable on this host: {exc.winerror}")
                assert exc.winerror == winerror.ERROR_ACCESS_DENIED
            else:
                pytest.fail(f"network client connected to {path}")


def test_normal_client_connects() -> None:
    name = _unique_pipe()
    with PipeServer(name):
        client = PipeClient(name).connect(timeout_s=2.0)
        client.close()
