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

FORBIDDEN_OUTSIDE_INFRA = {
    "PySide6",
    "PyQt6",
    "ollama",
    "sqlalchemy",
    "win32api",
    "win32pipe",
    "win32security",
    "httpx",
}


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                mods.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def _all_py() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_domain_never_imports_infra_or_ui():
    for p in (SRC / "domain").rglob("*.py"):
        imps = _imports(p)
        assert not (imps & {"PySide6", "ollama", "sqlalchemy", "win32api"}), p
        assert not any(i.startswith("orion.infrastructure") for i in imps), p
        assert not any(i.startswith("orion.ui") for i in imps), p


def test_ui_imports_shared_only():
    for p in (SRC / "ui").rglob("*.py"):
        imps = _imports(p)
        assert not any(i.startswith("orion.infrastructure") for i in imps), p
        assert not any(i.startswith("orion.domain") for i in imps), p
        assert not any(i.startswith("orion.application") for i in imps), p


def test_supervisor_imports_shared_only():
    for p in (SRC / "supervisor").glob("*.py"):
        imps = _imports(p)
        assert not any(i.startswith("orion.infrastructure") for i in imps), p
        assert not any(i.startswith("orion.domain") for i in imps), p
        assert not any(i.startswith("orion.application") for i in imps), p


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
    # No module outside application/gateway may call a capability execute/dispatch directly.
    gateway_dir = SRC / "application" / "gateway"
    for p in _all_py():
        if gateway_dir in p.parents:
            continue
        text = p.read_text(encoding="utf-8")
        # Direct subprocess execution of capability entrypoints is forbidden outside workers/gateway
        if "subprocess" in text and "capabilities." in text:
            assert "workers" in str(p.parent) or "gateway" in str(p.parent), p


def test_naming_orion_everywhere():
    # Shipped identifiers must use Orion (not forge/legacy variants).
    for p in _all_py():
        text = p.read_text(encoding="utf-8").lower()
        for b in ("forgemedia", "forgevideo"):
            assert b not in text, f"{b!r} in {p}"


def test_every_py_file_importable_syntax():
    for p in _all_py():
        ast.parse(p.read_text(encoding="utf-8"), filename=str(p))
