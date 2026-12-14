"""Safety prerequisite ladder (PLAN §Safety prerequisite ladder).

    L0 read-only inspection -> L1 action records -> L2 snapshots/undo ->
    L3 Stop + secured pipe -> L4 unreachable backup -> L5 restore drill ->
    L6 file/Git writes -> L7 shell/build-test

Each capability declares the level it needs. The capability registry refuses
to register a capability until the runtime's satisfied level covers it, so the
first write is structurally impossible before a backup + restore drill passed.
"""

from __future__ import annotations

from enum import IntEnum


class SafetyLevel(IntEnum):
    READ_ONLY_INSPECTION = 0
    ACTION_RECORDS = 1
    SNAPSHOTS_UNDO = 2
    STOP_SECURED_PIPE = 3
    UNREACHABLE_BACKUP = 4
    RESTORE_DRILL = 5
    FILE_GIT_WRITES = 6
    SHELL_BUILD_TEST = 7


CAPABILITY_LEVELS: dict[str, SafetyLevel] = {
    "workspace.inspect": SafetyLevel.READ_ONLY_INSPECTION,
    "file.read": SafetyLevel.READ_ONLY_INSPECTION,
    "file.write": SafetyLevel.FILE_GIT_WRITES,
    "file.delete": SafetyLevel.FILE_GIT_WRITES,
    "git.snapshot": SafetyLevel.FILE_GIT_WRITES,
    "git.diff": SafetyLevel.FILE_GIT_WRITES,
    "shell.exec": SafetyLevel.SHELL_BUILD_TEST,
    "test.run": SafetyLevel.SHELL_BUILD_TEST,
}


def level_for(capability_id: str) -> SafetyLevel:
    """Required safety level; unknown capabilities are treated as read-only."""
    return CAPABILITY_LEVELS.get(capability_id, SafetyLevel.READ_ONLY_INSPECTION)
