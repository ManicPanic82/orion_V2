# Orion V2

**Orion** — a persistent, local-first AI companion and capable computer resident.

The user manages intentions. Orion manages the work.

- Turn broad goals into plans and carry them through multiple steps
- Work in the background while the interface is closed
- Inspect its own work, test outcomes, recover from errors, and re-plan
- Build reusable skills from procedures that have been tested

Orion runs with full access to the computer: files, shell, network and administrator rights, with no sandbox and no permission prompts. This is a deliberate owner decision. The design relies on visibility, backups, undo and a stop control.

## Quick start (development)

```powershell
# Prerequisites: Python 3.11 or 3.12, Ollama 0.40.21+, NVIDIA driver 550+ (GTX 1660)
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev]"

# Run tests
pytest -m "unit or integration or architecture or security"

# Type check (strict)
mypy --strict src

# Lint
ruff check src tests
ruff format --check src tests
```

## Documentation

- **Roadmap:** [`ROADMAP.md`](./ROADMAP.md) — product vision, release scope, phases 0–11
- **Implementation plan:** [`PLAN.md`](./PLAN.md) — sequenced phases, interfaces, test strategy, UI contract, ADRs
- **Architecture decisions:** `docs/adr/` (ADR-001 … ADR-028, see plan §8)

## Architecture (summary)

| Process | Role |
|---|---|
| **Orion.exe** (UI) | PySide6, unelevated. Four destinations: Chat, Activity, Memory, Settings. Workshop is separate and optional. |
| **OrionResident.exe** | Elevated, per-user resident. One asyncio loop. Sole SQLite writer. |
| **OrionSupervisor.exe** | Global hotkey, tray, Job Object, Stop. Works when UI/resident are hung. |
| **Workers** | Child processes in the Job Object. Run capability invocations. |

IPC: Windows named pipe with custom DACL (pywin32), length-prefixed versioned JSON, handshake + resync-by-sequence. Qt `QLocalServer` is rejected for the elevated resident (no ACL control).

State: SQLite ≥3.51.3 (WAL-reset bug fix), WAL + `synchronous=FULL`, state + outbox in one transaction, online backup via `Connection.backup()`.

## Naming

- Product (in-app): **Orion**
- Public docs / repo title: **Orion V2** (to distinguish from legacy V1)
- Package: `orion`
- Pipe: `\\.\pipe\orion-runtime-v1-<user-sid>`
- Config/data: `%LOCALAPPDATA%\Orion\`
- Scheduled task: `Orion Resident Logon`
