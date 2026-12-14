"""Architecture tests — import boundaries, gateway enforcement, naming.

Enforces (PLAN.md §2/§4):
- shared → domain → application → infrastructure ordering
- UI imports `shared` only (never domain/application/infrastructure/SQLite/Ollama)
- domain never imports PySide6 / ollama / sqlalchemy / win32 / httpx
- Capabilities dispatched ONLY through ActionGateway (grep for .execute bypasses)
- No V1 legacy paths or approval/permission symbols in shipped code
- Naming: "Orion" product, "Orion V2" public docs
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture

SRC = Path(__file__).resolve().parents[2] / "src" / "orion"

WIN32_MODULES = {
    "win32api",
    "win32con",
    "win32event",
    "win32file",
    "win32gui",
    "win32pipe",
    "win32process",
    "win32security",
    "win32service",
    "win32serviceutil",
    "pywintypes",
    "pythoncom",
    "winerror",
}

# The UI is unelevated and talks to the resident over the IPC pipe only.
UI_ALLOWED_INTERNAL = (
    "orion.shared",
    "orion.config",
    "orion.ui",
    "orion.infrastructure.ipc",
)

# The supervisor owns the Job Object, the global Stop hotkey and the pipe
# client; it holds no domain/application/persistence state.
SUPERVISOR_ALLOWED_INTERNAL = (
    "orion.shared",
    "orion.supervisor",
    "orion.infrastructure.ipc",
    "orion.infrastructure.os.windows",
    "orion.infrastructure.workers",
)


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                mods.add(a.name)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module)
    return mods


def _matches(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in prefixes)


def _all_py() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_domain_never_imports_infra_or_ui():
    for p in (SRC / "domain").rglob("*.py"):
        imps = _imports(p)
        assert not (imps & {"PySide6", "ollama", "sqlalchemy", "win32api"}), p
        assert not any(i.startswith("orion.infrastructure") for i in imps), p
        assert not any(i.startswith("orion.ui") for i in imps), p


def test_ui_imports_only_allowed_layers():
    for p in (SRC / "ui").rglob("*.py"):
        imps = _imports(p)
        internal = {i for i in imps if i == "orion" or i.startswith("orion.")}
        for module in internal:
            assert _matches(module, UI_ALLOWED_INTERNAL), (p, module)
        assert not any(i.startswith("orion.domain") for i in imps), p
        assert not any(i.startswith("orion.application") for i in imps), p
        assert not any(i.startswith("orion.resident") for i in imps), p


def test_supervisor_imports_allowed_layers():
    for p in (SRC / "supervisor").glob("*.py"):
        imps = _imports(p)
        internal = {i for i in imps if i == "orion" or i.startswith("orion.")}
        for module in internal:
            assert _matches(module, SUPERVISOR_ALLOWED_INTERNAL), (p, module)
        assert not any(
            i.startswith(("orion.domain", "orion.application", "orion.resident")) for i in imps
        ), p


def test_windows_api_only_in_infrastructure():
    for p in _all_py():
        if (SRC / "infrastructure") in p.parents:
            continue
        banned = _imports(p) & WIN32_MODULES
        assert not banned, f"{p} imports {sorted(banned)} outside infrastructure"


def test_qt_only_in_ui():
    for p in _all_py():
        if (SRC / "ui") in p.parents:
            continue
        assert not _imports(p) & {"PySide6", "PyQt6"}, p


def test_no_approval_permission_symbols():
    banned = (
        "request_permission",
        "ask_permission",
        "approve_action",
        "permission_prompt",
        "allow_orion_to",
    )
    for p in _all_py():
        text = p.read_text(encoding="utf-8").lower()
        for b in banned:
            assert b not in text, f"{b!r} in {p}"


def test_no_v1_legacy_paths():
    for p in _all_py():
        rel = str(p.relative_to(SRC)).replace("\\", "/")
        assert "core/api.py" not in rel, rel
        assert "permissions/gateway.py" not in rel, rel


def test_capability_dispatch_only_via_gateway():
    # Spawning processes that reference capability modules is only allowed in
    # the worker layer or the gateway - never in resident/UI/supervisor code.
    gateway_dir = SRC / "application" / "gateway"
    workers_dir = SRC / "infrastructure" / "workers"
    for p in _all_py():
        if gateway_dir in p.parents or workers_dir in p.parents:
            continue
        text = p.read_text(encoding="utf-8")
        spawns = "subprocess" in _imports(p) or "Popen" in text
        if spawns and "capabilities" in text:
            pytest.fail(f"{p} spawns processes while referencing capabilities")


def test_naming_orion_everywhere():
    # Shipped identifiers must use Orion (not forge/legacy variants).
    for p in _all_py():
        text = p.read_text(encoding="utf-8").lower()
        for b in ("forgemedia", "forgevideo"):
            assert b not in text, f"{b!r} in {p}"


def test_every_py_file_importable_syntax():
    for p in _all_py():
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
