# -*- mode: python ; coding: utf-8 -*-
"""Orion one-folder build.

Three executables share one `_internal` folder (names per PLAN.md/README):

- ``Orion.exe``           unelevated PySide6 UI (never opens SQLite)
- ``OrionResident.exe``   elevated resident (owns SQLite + the pipe)
- ``OrionSupervisor.exe`` supervisor CLI (Stop owns the persisted state)

The SQLite runtime is replaced with the vendored, hash-verified
``vendor/sqlite3/sqlite3.dll`` (>= 3.51.3 floor, ADR-006/028) so the shipped
app does not inherit the host Python's older SQLite.
"""

import os
from pathlib import Path

ROOT = Path(SPECPATH).resolve().parent
SRC = ROOT / "src"
VENDORED_SQLITE = ROOT / "vendor" / "sqlite3" / "sqlite3.dll"


def swap_sqlite(toc):
    """Drop Python's bundled sqlite3.dll and install the vendored one."""
    toc = [entry for entry in toc if os.path.basename(entry[0]).lower() != "sqlite3.dll"]
    toc.append(("sqlite3.dll", str(VENDORED_SQLITE), "BINARY"))
    return toc


a_ui = Analysis(
    [str(ROOT / "packaging" / "entry_ui.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
a_ui.binaries = swap_sqlite(a_ui.binaries)

a_supervisor = Analysis(
    [str(ROOT / "packaging" / "entry_supervisor.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
a_supervisor.binaries = swap_sqlite(a_supervisor.binaries)

a_resident = Analysis(
    [str(ROOT / "packaging" / "entry_resident.py")],
    pathex=[str(SRC)],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
a_resident.binaries = swap_sqlite(a_resident.binaries)

pyz_ui = PYZ(a_ui.pure)
pyz_resident = PYZ(a_resident.pure)
pyz_supervisor = PYZ(a_supervisor.pure)

exe_ui = EXE(
    pyz_ui,
    a_ui.scripts,
    [],
    exclude_binaries=True,
    name="Orion",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

exe_resident = EXE(
    pyz_resident,
    a_resident.scripts,
    [],
    exclude_binaries=True,
    name="OrionResident",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

exe_supervisor = EXE(
    pyz_supervisor,
    a_supervisor.scripts,
    [],
    exclude_binaries=True,
    name="OrionSupervisor",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe_ui,
    a_ui.binaries,
    a_ui.datas,
    exe_resident,
    a_resident.binaries,
    a_resident.datas,
    exe_supervisor,
    a_supervisor.binaries,
    a_supervisor.datas,
    strip=False,
    upx=False,
    name="Orion",
)
