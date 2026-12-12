"""Windows Job Object — owns capability workers; kill-on-close.

The supervisor owns the Job Object for the resident and its workers.
Stop (ROADMAP §5.5) kills the job tree within 2 seconds.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt

_kernel32 = ctypes.windll.kernel32
_kernel32.CreateJobObjectW.restype = wt.HANDLE
_kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wt.LPCWSTR]
_kernel32.AssignProcessToJobObject.argtypes = [wt.HANDLE, wt.HANDLE]
_kernel32.SetInformationJobObject.argtypes = [wt.HANDLE, ctypes.c_int, ctypes.c_void_p, wt.DWORD]
_kernel32.TerminateJobObject.argtypes = [wt.HANDLE, wt.UINT]
_kernel32.CloseHandle.argtypes = [wt.HANDLE]

JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000


class JobObject:
    """Thin wrapper around a Windows Job Object."""

    def __init__(self, name: str = "OrionJob"):
        self._name = name
        self._handle = _kernel32.CreateJobObjectW(None, name)
        if not self._handle:
            raise OSError("CreateJobObjectW failed")
        self._configure()

    def _configure(self) -> None:
        class _Limits(ctypes.Structure):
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

        limits = _Limits()
        limits.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        result = _kernel32.SetInformationJobObject(
            self._handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)
        )  # 9 == JobObjectExtendedLimitInformation
        if not result:
            raise OSError("SetInformationJobObject failed")

    def assign_process(self, pid: int) -> None:
        proc = _kernel32.OpenProcess(0x001F0FFF, False, pid)  # PROCESS_ALL_ACCESS
        if not proc:
            raise OSError(f"OpenProcess({pid}) failed")
        try:
            if not _kernel32.AssignProcessToJobObject(self._handle, proc):
                raise OSError("AssignProcessToJobObject failed")
        finally:
            _kernel32.CloseHandle(proc)

    def terminate(self, exit_code: int = 1) -> None:
        _kernel32.TerminateJobObject(self._handle, exit_code)

    def close(self) -> None:
        if self._handle:
            _kernel32.CloseHandle(self._handle)
            self._handle = None

    @property
    def handle(self) -> int | None:
        return int(self._handle) if self._handle is not None else None
