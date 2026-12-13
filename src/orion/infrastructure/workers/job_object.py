"""Windows Job Object — owns capability workers; kill-on-close.

The supervisor owns the Job Object for the resident and its workers.
Stop (ROADMAP §5.5) kills the job tree within 2 seconds. Every process a
worker spawns inherits job membership, so terminating the job kills the
whole tree (no orphans from shells or test runners).

Limits set: KILL_ON_JOB_CLOSE always; optionally a per-process memory cap
and an active-process cap.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
from types import TracebackType

_kernel32 = ctypes.windll.kernel32

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x0100
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x0008
_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_ALL_ACCESS = 0x001F0FFF
_PROCESS_TERMINATE = 0x0001


class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_ulonglong),
        ("WriteOperationCount", ctypes.c_ulonglong),
        ("OtherOperationCount", ctypes.c_ulonglong),
        ("ReadTransferCount", ctypes.c_ulonglong),
        ("WriteTransferCount", ctypes.c_ulonglong),
        ("OtherTransferCount", ctypes.c_ulonglong),
    ]


class _BASIC_LIMITS(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wt.ULONG),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wt.ULONG),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wt.ULONG),
        ("SchedulingClass", wt.ULONG),
    ]


class _EXTENDED_LIMITS(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BASIC_LIMITS),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_kernel32.CreateJobObjectW.restype = wt.HANDLE
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
_kernel32.OpenProcess.restype = wt.HANDLE
_kernel32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
_kernel32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
_kernel32.AssignProcessToJobObject.restype = wt.BOOL
_kernel32.SetInformationJobObject.argtypes = [
    wt.HANDLE,
    ctypes.c_int,
    ctypes.c_void_p,
    wt.DWORD,
]
_kernel32.SetInformationJobObject.restype = wt.BOOL
_kernel32.TerminateJobObject.argtypes = [wt.HANDLE, wt.UINT]
_kernel32.TerminateJobObject.restype = wt.BOOL
_kernel32.CloseHandle.argtypes = [wt.HANDLE]
_kernel32.CloseHandle.restype = wt.BOOL


class JobObject:
    """Thin wrapper around a Windows Job Object (kill-on-close)."""

    def __init__(
        self,
        name: str = "OrionJob",
        memory_limit_mb: int | None = None,
        active_process_limit: int | None = None,
    ) -> None:
        self._name = name
        self._memory_limit_mb = memory_limit_mb
        self._active_process_limit = active_process_limit
        self._handle = _kernel32.CreateJobObjectW(None, name)
        if not self._handle:
            raise OSError("CreateJobObjectW failed")
        try:
            self._configure()
        except OSError:
            self.close()
            raise

    def _configure(self) -> None:
        limits = _EXTENDED_LIMITS()
        flags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if self._memory_limit_mb is not None:
            flags |= JOB_OBJECT_LIMIT_PROCESS_MEMORY
            limits.ProcessMemoryLimit = self._memory_limit_mb * 1024 * 1024
        if self._active_process_limit is not None:
            flags |= JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            limits.BasicLimitInformation.ActiveProcessLimit = self._active_process_limit
        limits.BasicLimitInformation.LimitFlags = flags
        result = _kernel32.SetInformationJobObject(
            self._handle,
            _EXTENDED_LIMIT_INFORMATION,
            ctypes.byref(limits),
            ctypes.sizeof(limits),
        )
        if not result:
            raise OSError("SetInformationJobObject failed")

    def assign_process(self, pid: int, access: int = _PROCESS_ALL_ACCESS) -> None:
        proc = _kernel32.OpenProcess(access, False, pid)
        if not proc:
            raise OSError(f"OpenProcess({pid}) failed")
        try:
            if not _kernel32.AssignProcessToJobObject(self._handle, proc):
                raise OSError("AssignProcessToJobObject failed")
        finally:
            _kernel32.CloseHandle(proc)

    def terminate(self, exit_code: int = 1) -> None:
        if self._handle:
            _kernel32.TerminateJobObject(self._handle, exit_code)

    def close(self) -> None:
        if self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None

    @property
    def handle(self) -> int | None:
        return int(self._handle) if self._handle is not None else None

    def __enter__(self) -> JobObject:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
