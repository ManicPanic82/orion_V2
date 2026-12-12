# Orion V2 — Implementation Plan

**Product name:** **Orion** (everywhere in-app and in user-facing strings). Public repository/docs use **"Orion V2"** to distinguish from the legacy V1 repo.
**Source of truth:** `ROADMAP.md` Rev 4 in `ManicPanic82/orion_V2` — the repo contains only this document (4 docs commits, no code); local `F:\WORK_IN_PROGRESS\Orion_V2` was empty before this plan. This is a true greenfield build.
**Scope of this plan:** all phases 0–11, sequenced, with phased exit gates, interfaces, tests, UI contract, risks and ADRs.
**Release cuts:** R1 = phases 0–5, R2 = 6–7, R3 = 8–10, phase 11 hardening repeated at every cut. **No R2/R3 work starts until R1 passes §14 demo and phase 5 criteria.**

---

## 1. Evidence base (verified 12 Dec 2026)

| Evidence | Value | Consequence for the plan |
|---|---|---|
| Local hardware | Windows 10 Pro 19045; Python 3.11.9 + 3.12.10; Git 2.54 | CI matrix on 3.11/3.12, Windows runner |
| GPUs | GTX 1660 6 GB CC 7.5; GTX 980 4 GB CC 5.2; **driver 560.94** | Ollama requires driver **550+ for CC ≥7** (1660 OK) but **570+ for CC 5.0–6.2** → **980 cannot do compute**. Pin inference to the 1660 by UUID; never depend on the 980 or pooled VRAM |
| Ollama | 0.40.21 installed; `qwen3.5:4b` already present as baseline | Phase 0 compares Heretic vs stock on identical cases |
| Context | Default `num_ctx` 4k below 24 GiB VRAM; docs want ≥64k for agents | Real 6 GB ceiling must be measured; gate = **≥8k**; set `num_ctx` explicitly on every request |
| Model artifact | `mradermacher/Qwen3.5-4B-heretic-GGUF` Q4_K_M ≈ 2.7–2.8 GB, separate `mmproj` files, apache-2.0 | Import **text-only** from local shards + Modelfile; record SHA-256; exclude vision projector |
| Toolchain present | PySide6 6.12.0, pywin32 312, SQLAlchemy 2.0.52, pydantic 2.13.5, pytest 9.1.1, mypy 2.4.0, ruff 0.17.1, psutil, httpx, GitPython | Pin exact versions; PySide6 6.12.1 is current PyPI — upgrade only with ADR + re-run |
| SQLite | WAL-reset corruption bug fixed in **3.51.3** (2026-03-13) | **Require SQLite ≥3.51.3**, assert at startup/CI/packaging, bundle tested DLL if needed |
| IPC security | Windows default pipe DACL grants Everyone/anonymous READ and may be remotely reachable; .NET has `CurrentUserOnly`, Python does not; Qt `QLocalServer` has no ACL and allows duplicate listeners | **Reject `QLocalServer` for the elevated resident**; build pipe with pywin32 custom DACL (logon SID allow, NETWORK deny) |
| Licence | PySide6: LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only OR commercial | Decide in ADR before first release; `LICENSE` + `NOTICE` are release blockers |
| Legacy | V1 `ManicPanic82/Orion` branch `integration/vertical-slice` has Python/PySide6 code; it is approval-driven and mock-first; `Heretic-UI` is MIT PySide6 with AGPL engine | **Read-only design reference** (IPC framing, state machine, Job Objects, packaging pattern). Do not port code; CI forbids approval/permission paths |

---

## 2. Non-negotiable rules (enforced by CI, not discipline)

- **RULE-A — mutating capability:** no capability that can change the world exists until Action Records, snapshots and Stop exist. Read-only workspace inspection is allowed in phase 3; file/Git/shell writes land in phases 4–5.
- **RULE-B — nav item:** no navigation entry before its feature. Activity + Settings (phase 1), Chat (phase 2), Workshop entries (phase 3+), Memory (phase 6), Proactive (phase 8), Lab (phase 9), sensor settings (phase 10).
- **RULE-C — release cut:** RULE-A/B/C manifest lives in `src/orion/shared/phase_features.py`; CI tests `test_gateway_dispatch_only.py`, `test_nav_feature_gate.py`, `test_import_boundaries.py`, `test_no_legacy_reference_imports.py` fail on violations.
- **Safety prerequisite ladder:** L0 read-only inspection → L1 action records → L2 snapshots/undo → L3 Stop + secured pipe → L4 unreachable backup → L5 restore drill passed → L6 file/Git writes → L7 shell/build-test. The runtime refuses to register a capability whose prerequisite level is not met.
- **Verification:** only host-code checks or user confirmation produce `completed`; model review yields `completed_unverified`; a model claim alone is never a completion. Verifier is bound at planning time and locked once running.

---

## 3. Naming contract — "Orion"

| Identifier | Standard value |
|---|---|
| Product / About / tray / notifications / installer metadata | `Orion` |
| Window title | `Orion` (optionally `Orion — Chat`) |
| Package / module namespace | `orion`, `orion.*` |
| Executables / dist dir | `Orion.exe`, `OrionResident.exe`, `OrionSupervisor.exe`; `dist/Orion/` |
| IPC pipe | `\\.\pipe\orion-runtime-v1-<user-sid-suffix>` with custom DACL |
| Config/data dir | `%LOCALAPPDATA%\Orion\` — `orion.db`, `orion.json`, `orion.log` |
| Scheduled task | `Orion Resident Logon` (per-user, highest privileges); UI unelevated |
| Mutexes | `Local\Orion_Resident_SingleInstance`, `Local\Orion_UI_SingleInstance` |
| Capability/skill/event ids | `orion.` prefix |
| Public docs / repo title | `Orion V2` + `ManicPanic82/orion_V2` URL |

Test: `tests/architecture/test_naming.py` + built-artifact scan of `dist/Orion/`; denylist V1 implementation paths (`src/orion/core/*`, `permissions/gateway.py`) and approval/permission terminology in shipped strings — the word "Orion" itself is not a legacy marker.

---

## 4. Architecture

### 4.1 Process topology

```
User ──hotkey/tray──► Supervisor (elevated, outside Job Object)
User ──chat─────────► UI (PySide6, UNELEVATED)
                       │ named pipe, custom DACL, versioned JSON, resync by seq
                       ▼
                     Resident (elevated, ONE asyncio loop)
                       ├─ capability workers (child processes IN Job Object)
                       ├─ ModelProvider port → Ollama adapter → Ollama (loopback,
                       │    OLLAMA_NO_CLOUD=1, CUDA_VISIBLE_DEVICES=<1660 UUID>)
                       └─ SQLite ≥3.51.3 WAL, synchronous=FULL, sole writer
Supervisor ──Job Object + stop IPC──► Resident and workers
```

The resident is a **per-user process, not a Windows service** (Session 0 cannot drive the desktop). Optional logon autostart uses a scheduled task with highest privileges; the UI stays unelevated.

### 4.2 Package layout (key modules)

```
src/orion/
  shared/        version, enums, messages, ids, phase_features     # imports nothing internal
  domain/        objective, plan, task, task_machine, action,
                 capability, verifier, event, memory, model, job   # stdlib + shared only
  application/   ports/{model,store,ipc,worker,snapshot,resource},
                 use_cases/*, gateway/action_gateway.py,
                 cognitive/{engine,planner,evaluator,repair},
                 scheduling/*, resource/manager.py                 # no infra/Qt/Ollama
  infrastructure/ persistence/sqlite/{engine,orm,uow,outbox,backup},
                 model/{ollama_adapter,fake_provider,context_budget,template_contracts},
                 ipc/{framing,handshake,pipe_server,pipe_client,dedupe},
                 workers/{job_object,process_worker,runner},
                 os/windows/{notify,stay_awake,autostart,hotkey,paths},
                 observability/{logging,redaction,metrics}
  capabilities/  base, workspace_inspect(P3), file_tools(P4), search,
                 git_tools(P4), test_runner(P5), shell(P5)          # no Qt/Ollama/DB
  verifiers/     file_list_counts, symbol_exists, evidence_citation,
                 exit_code, test_report, no_weakened_tests,
                 mutation_check, schema, git_diff, registry
  resident/      __main__, bootstrap (version check, stop state, migrations, recovery FIRST),
                 runtime, lifecycle, handlers
  ui/            app, client, viewmodel, views/primary/*, views/workshop/*
  supervisor/    __main__, job_object, stop_controller, hotkey, tray
tests/           architecture, unit, integration, e2e, resilience,
                 security, performance, eval, hardware, soak, fakes/
eval_cases/      versioned master + manifest (master ALSO off-machine)
packaging/       orion.spec, autostart XML, sqlite3.dll requirement
docs/adr/        ADR-001 … ADR-028
```

**Import direction:** `shared → domain → application → infrastructure → resident/ui/supervisor`. UI imports `shared` only — never opens SQLite, never imports domain/application/infrastructure, never calls Ollama. Only `infrastructure/model/ollama_adapter.py` imports the Ollama client. Architecture tests enforce this.

### 4.3 Core interfaces

**IPC** — 4-byte little-endian length prefix + UTF-8 JSON, 8 MiB frame cap, larger payloads spilled to disk with `artifact_id`.
```
Envelope{ v, msg_id, session_id, type, name, seq, ts, payload, reply_to?, error? }
Handshake: client{v, build, exe_hash, nonce} → ack{v, build, exe_hash, head_seq,
           server_nonce}; peers echo nonce via HMAC with per-install key
Resync:    Resync{last_applied_seq} → events seq>last → StateSnapshot{head_seq} → live push
Commands:  SubmitIntent, CancelTask, Pause, Resume, RequestStop, Undo,
           RequestExport, GetState, Resync, GetActivity, UpdateSettings, Health
Events:    TaskStateChanged, ActionRecorded, JobBriefPosted, Notification,
           VerificationReport, ContextUsage, Reconciled, Stopped, RuntimeHealth
```
Single instance via named Win32 mutex; server/client validate peer PID + executable path; pipe DACL built with pywin32 `win32security`: allow logon SID + SYSTEM, **deny NETWORK/Everyone/anonymous** (deny ACEs first), verified by `tools/dacl_check.py` from a second process.

**ModelProvider (port):** `name, health, inventory, async generate(ModelRequest) → AsyncIterator[ModelChunk], cancel, close`. `ModelRequest` always carries explicit `num_ctx`, `num_predict`, temperature, `thinking`, `stop`, JSON-Schema `response_format`, task-scoped tools, `keep_alive`, deadline. `LabelledMessage` carries source label `user|local_file|web|tool_output`. Context counted before send and compared with reported `prompt_tokens` afterwards.

**CapabilitySpec:** `id, semver, input/output JSON Schema, effects (READ_ONLY|IDEMPOTENT|RECONCILABLE|NONE), undo (NONE|SNAPSHOT|GIT_STATE), limits (timeout, output bytes, files, concurrency), reconcile flag, entrypoint, user_description`. Registry exposes only task-relevant tools.

**Action Gateway** — the single world-changing path:
1. Validate args, resolve real paths (reparse points) so logs name the real target.
2. Commit `intended` with capability id/version, `args_hash = sha256(canonical_json(args))`, redacted args, resolved target, precondition (e.g. pre-write sha256), limits — plus outbox event.
3. Check stop flag and budgets; blocked → cancel before dispatch.
4. Snapshot before dispatch when `UndoPolicy.SNAPSHOT`.
5. Commit `dispatched` immediately before the call.
6. Invoke via `WorkerRunner` with timeout/output cap/cancellation; evidence = exit code, hashes, counts, `artifact_id`.
7. Commit `succeeded`/`failed` with observed evidence + postcondition.

On restart, `dispatched` → `unknown`; effect-aware reconciliation: READ_ONLY re-observe, IDEMPOTENT safe single re-run, RECONCILABLE inspect target vs marker, NONE → **never blind retry**, become `blocked` + tell the user.

**Task state machine** — the §4.6 transition table verbatim in `domain/task_machine.py`; all other transitions raise `InvalidTransition`. Terminal states immutable; retry creates a new linked task. Every transition commits with its outbox event in one UnitOfWork. Budgets (time/steps/retries/tokens) checked on each transition.

**Verifier registry** — `Verifier{id, level, verify(ctx) → VerificationResult{passed, claims[source=host|user], evidence}}`. Deterministic/user-confirmed → `completed`; model-reviewed → `completed_unverified`; none → never a completion. Factual workspace values are inserted by `ReportComposer` from host code; the model supplies prose only.

**Persistence** — SQLite WAL + `synchronous=FULL`, single writer, state changes + append-only `events` outbox in one transaction. Current-state tables remain authoritative (outbox, not event sourcing). Backups via `sqlite3.Connection.backup()` online API only — never copy a live DB file.

### 4.4 Data flow

**Section 14 demonstration:** launch → handshake/peer verification/resync/SQLite version check → user intent → `interpret_intent` with read-only tools + JSON Schema → `plan_objective` persists Objective + JobBrief + Tasks + bound verifiers → gateway dispatches `workspace.inspect` (intended/dispatched/succeeded, each visible in Activity) → `file.write` with snapshot and atomic rename → `file_list_counts` host verifier checks report against workspace → close UI mid-run, reopen, reconnect <2 s from last seq → kill resident mid-write, bootstrap reconciles `unknown` → Activity shows verified vs reconciled/blocked honestly.

**Coding jobs J1–J5:** job brief recorded and displayed before work with no Approve control → read-only Git snapshot (HEAD, dirty diff, untracked) → capabilities via gateway → host verifiers: J1 `symbol_exists` (existence deterministic; relevance model-reviewed ⇒ unverified), J2 `evidence_citation` (path/line contains quoted snippet; `confirmed` needs evidence, else `suspected`), J3 `exit_code` + parsed JUnit XML, J4 conjunction target-pass ∧ no-regression ∧ `no_weakened_tests` ∧ diff-ready, J5 `mutation_check` in a **disposable copy**. Postlude: diff in Activity detail, away summary, undo/git-restore; commit/push only when the job calls for it.

---

## 5. Sequenced phases

Every phase exit includes the hardening mini-gate: packaging smoke outside dev env, backup/restore check, Stop + Undo smoke, secret-leak log scan, honest status labels, SQLite version assertion.

| Phase | Build order / deliverables | Tests written alongside | Exit evidence | Rollback |
|---|---|---|---|---|
| **0 — Gate & foundation** | 1) ≥3 frozen examples per J1–J5; 2) **Spike A** model import + GPU pin + benchmark + template contract; 3) **Spike B** 20-case eval Heretic vs stock; 4) **Spike C** resident + PySide6 window over custom-DACL pipe, PyInstaller one-folder; 5) gate review; 6) ADRs; 7) Pydantic domain types; 8) config; 9) logging+redaction; 10) SQLite schema/migrations/version guard/backup+restore drill; 11) Windows CI | unit, integration, `ui_smoke` (offscreen), `hardware`, `eval`(20), `security`(DACL), `sqlite_version` | Clean install/launch; migrations empty+previous; **SQLite ≥3.51.3 recorded**; ≥8k ctx on one GPU, ≥10 tok/s, first token ≤3 s @2k, ≥95% valid tool call with one repair, ≥90% correct capability; gate results in repo; DACL denies other users/NETWORK; no secrets in logs | Gate fail → change model/quant/context/scope **before** task engine; additive migrations only |
| **1 — Resident runtime** | Mutex single-instance; handshake/resync; health (incl. startup SQLite assert); pause/resume/shutdown; durable events + scheduler; worker lifecycle with Job Objects, timeouts, cancellation, crash reports; recovery skeleton; optional logon start; tray + 3 notifications + stay-awake; minimal UI **Activity + Settings only** | unit (framing, handshake mismatch, scheduler, recovery mapping); integration (single instance, Job Object termination, DACL round-trip); resilience (kill at each action step, WAL checkpoint/reset + `integrity_check`); performance (idle, reconnect); E2E (close/reopen); `ui_smoke` | UI close does not stop job; reconnect <2 s accurate state; kill at each step loses nothing; idle <1% CPU/<300 MB excluding model; all 3 notifications window-closed; awake released; stopped state survives restart; SQLite assert + DACL verified | Autostart feature-flagged; scheduler additive; revert worker without schema change |
| **2 — Local intelligence** | Provider-neutral interface + Ollama adapter + **test-only fake**; health/stream/cancel/timeouts; persistent conversations + budgeted context; UUID pin + `ollama ps` + recovery; **Chat nav appears** | unit (context budget, request builder); integration (real Ollama, UUID pin, prompt tokens); E2E (conversations, history); resilience (provider loss/restart, OOM, device loss, timeout, CPU fallback, usable without inference) | Real conversations on 1660; cancellation prompt; provider loss/restart tested; history restored; app usable without inference; fakes only in `tests/` | Pin Ollama; stock model or fake behind port |
| **3 — Gateway + vertical slice** | Capability registry; Action Gateway (record/reconcile, **no approval**); action records + audit; elevated startup; **supervisor + global Stop + Job Object + hotkey + tray + secured pipe**; snapshots; workspace inspection (read-only); one objective with deterministic verifier; complete/run 50-case eval; demo steps 1–4 | architecture (gateway-only dispatch, no permission path, no V1 layout, layering, DACL); unit (registry, action record, effects, reconcile); integration (snapshot/restore, gateway+audit transaction, cross-user/remote connect denied); E2E (Stop frozen+hung <2 s, stream+workers ended, persists, demo 1–4); eval(50) | Gateway enforced by architecture test; **no permission gate**; pipe DACL denies non-user/remote; Stop passes UI frozen and resident hung within 2 s and persists; file restored from snapshot; 50 cases run; demo 1–4 host-checked | Gateway `dispatch_enabled` flag; capability version rollback; stop state retained |
| **4 — Task engine + writes** | Plans/deps/criteria/checkpoints; persisted state machine; bounded retries/replanning; file create/edit/delete with snapshots + atomic rename + undo; Git ops; project notes in Activity detail (no Memory nav); job brief; **unreachable backup + restore drill before first real write**; full §14 demo | unit (exhaustive transitions, verifier lock, budgets); integration (atomic rename, undo, Git state incl. uncommitted); E2E (multi-step UI-closed, restart recovery, 5 outcomes, budgets); resilience (kill mid-write, reconcile unknowns, backup restore); performance (demo ≥9/10) | Multi-step objective unattended UI-closed; restart recovers/reconciles; verified/unverified/partial/failed/blocked demonstrated; budgets stop a looping plan; restore from unreachable backup tested **before first real write**; demo ≥9/10 with honest failures | Per-file snapshot + Git state; write feature flag; retry = new task |
| **5 — Shell + coding jobs (R1 cut)** | General shell with timeouts/output limits/process-tree cleanup; build/test execution; repo snapshots + diff; J1–J5 verifiers; "While you were away"; **R1 release with phase 11 gates incl. licence ADR** | unit (output limiting, verifier mapping); integration (process-tree cleanup, repo snapshot/diff); E2E (hostile repos **disposable VM only**); resilience (hang/flood/spawn); eval (≥10 runs/job, 80%, zero false claims, J4/J5 integrity guards) | Hanging/flooding/spawning commands cleaned; repo restored; hostile-VM recovery; backup restore tested; J4/J5 cannot pass by weakening tests; each job ≥10 runs; ≥80% + zero false claims else `Experimental`; J1–J3 supported ⇒ R1 ships; `LICENSE`/`NOTICE` present | Per-job support flags; verifier version pin; **RULE-C blocks R2** |
| **6 — Memory/skills (R2)** | 5 memory types + provenance; FTS5 retrieval (embeddings only on demonstrated failure); consolidation + contradictions; **Memory nav** with correction/export/retention/deletion; experience records; versioned skills + rollback; document search | unit (trust labels, contradiction, inference ≠ user fact, deletion); integration (FTS5 + derived-summary deletion); E2E (source shown, contradictions); resilience (deletion/poisoning); eval (retrieval) | Context persists with source; contradictions surfaced; inferences never user-confirmed; deletion/poisoning tested; skill saved + rolled back | Cascade deletion; skill version pin |
| **7 — Adaptive models/resources** | Benchmarks + capability profiles; routing; VRAM-aware load/unload; optional second instance on 980 only if measured; budgets + activity detection + degradation; specialists | unit (routing, budgets); integration (two instances/UUID pins); resilience (pressure/device loss stable, CPU fallback detected); performance/eval (specialist latency vs score) | Routing explainable/measured; pressure/device loss does not crash; specialist only if eval gain justifies latency | Pin router to single model; never depend on 980 |
| **8 — Proactive** | Opt-in monitors/schedules/event objectives; initiative budget, quiet hours, dedup, categories; **one global pause** | unit (budget, quiet hours, dedup); integration (monitors); E2E (policies only, one-control pause); performance (event storm bounded) | Bounded work; one control pauses all; event storm yields bounded work/notifications | All monitors off by default; global kill switch |
| **9 — Self-improvement lab** | Isolated experiment workspaces; regression/benchmark comparison; reviewable proposals; user-gated promotion + rollback | unit (proposal validation); integration (isolation, live-install change detection); E2E (change detected/reported); resilience (automated rollback) | Experiments isolated; live-install change detected/reported; promotion waits for user; rollback proven | Previous working version + unreachable backup; no auto-promote |
| **10 — Voice/visual** | Speech I/O with interruption; screenshot/image understanding; desktop interaction; accessibility/privacy with **per-sensor toggles** | unit (toggles, no always-on); integration (adapters in resource plan); E2E (bounded/cancellable/verified visual actions, text unaffected); performance | Each sensor own toggle, off by default; visual actions bounded/observable/cancellable/verified; no always-on recording; text unaffected; measured resource plan | Sensors off by default; feature flags |
| **11 — Hardening/release** | Signed installer where practical; upgrade/rollback/uninstall; soak/leak tests; accepted-risk review; diagnostics; docs; **finalise licence** | E2E (install/upgrade/rollback/uninstall, RC without dev env); soak (7-day); security (no secrets, recovery/undo/stop); compliance (licence, no V1 copy) | Clean install/upgrade/rollback/uninstall; 7-day soak no unbounded growth; logs no secrets; RC runs without dev env; licence final + bundled SQLite ≥3.51.3 | Keep previous signed installer; migration down-steps |

---

## 6. UI design contract (written spec — "Polaris")

**Identity:** one steady point of light in a quiet sky — a single blue accent (`#82AAFF`), neutral dark surfaces (`#14161A` / `#1C1F24`), Segoe UI, 4 px spacing scale, stock Qt widgets only (no QML, no custom chrome, native Windows title bar). Contrast ≥4.5:1 for all body text; glyph **and** word for every status; respects reduced motion and Windows DPI up to 200%.

**Shell:**
```
┌──────────────────────────────────────────────────────────────────────────┐
│ ✦ ORION   [ ● Available ▾ ]      [ Ⅱ Pause ] [ ■ Stop ] [ ⋯ ]          │
├──────────────┬───────────────────────────────────────────────────────────┤
│ ◉ Chat       │  Chat — conversation + job brief + one-line progress     │
│ ◷ Activity   │  ─────────────────────────────────────────────────────── │
│ ◈ Memory ¹   │  [ Ask Orion anything…                        Send ↵ ]   │
│ ⚙ Settings   │                                                           │
│ ──────────   │                                                           │
│ Workshop ²   │                                                           │
└──────────────┴───────────────────────────────────────────────────────────┘
  ¹ Phase 6+   ² Optional; Settings → About or Ctrl+Shift+W
```

**Nav gating:** Activity/Settings phase 1; Chat phase 2; Workshop phase 3–4 (entry via Settings, never a peer of the four destinations); Memory phase 6; Proactive/Lab/Sensors are Settings sections or Workshop tabs in phases 8/9/10. Settings sections are omitted, not disabled, until implemented.

**Status vocabulary (exact):** `planned ○`, `running ●`, `waiting ◌` (deferred, with reason — not blocked), `needs input ?` (**never a permission request**), `completed (verified) ✓`, `completed (unverified) ◐`, `partially completed ◑`, `failed ✕`, `blocked ⊘`, plus `paused Ⅱ` and `cancelled`. Model opinion is never labelled verified.

**Key surfaces:** Chat shows the job brief (plan, expected changes, limits — **no Approve button**) and a `needs input` card that collects all questions into one request; Activity is the accountability timeline with plain-language action lines, evidence captions (`counts checked by host code`), Undo buttons named `Undo file changes` / `Restore repository state`, and an `Experimental` badge for sub-80% jobs; Memory shows mandatory source labels + confidence, `~ Unconfirmed` inferences, contradictions, and the backup caveat on delete; Settings is a plain grouped form with section gating.

**Tray/notifications:** tray states idle/working/needs-you/paused/stopped/offline + stay-awake ring; menu separates `Close window (work continues)` from `Stop Orion — ends all work`. **Only three notifications**, sent by the resident so they work with the window closed: done, stuck, needs you — no progress toasts. While work runs, resident requests stay-awake (display never on); low battery pauses/checkpoints with an in-app banner, no toast.

**Stop UX:** top strip, tray, and global hotkey `Ctrl+Shift+Alt+S` (supervisor-owned, conflict-detected), plus brief/row buttons. Mandatory copy: "Stop ends work now. It reverses nothing." Frozen/closed UI still stops; on reopen show `Stopped — no work will resume on restart` and the away summary. "While you were away" (phase 5+) covers finished/needs-you/waiting/changed/unverified plus the caveat that shell effects may be unlisted.

**UI acceptance:** phase-linked checklist (per-phase items in the section 5 table) plus cross-cutting gates: no nav before feature, no forbidden element in everyday view, glyph+word everywhere, no unverified labelled completed, keyboard-only pass, 200% scaling pass, contrast test. Offscreen smoke test every commit.

---

## 7. Tooling, configuration and test strategy

- **Packaging:** PyInstaller one-folder (`dist/Orion/`, `Orion.exe` / `OrionResident.exe` / `OrionSupervisor.exe`), bundle PySide6 plugins + **verified `sqlite3.dll` ≥3.51.3** (or pinned `pysqlite3-binary`), sign where practical. Do not bundle Ollama — external 0.40.21, loopback, `OLLAMA_NO_CLOUD=1`, UUID pin.
- **Dependencies:** exact `==` pins with hashes (`PySide6==6.12.0`, `SQLAlchemy==2.0.52`, `pydantic==2.13.5`, `pywin32==312`, `pytest==9.1.1`, `mypy==2.4.0`, `ruff==0.17.1`, httpx, psutil, GitPython, PyInstaller, alembic); `pip-audit` in CI; offline wheelhouse per release.
- **CI (`windows-2022`, Python 3.11 + 3.12):** PR gate = `ruff format --check`, `ruff check`, `mypy --strict`, `pytest -m "unit or integration or e2e or architecture or security" --strict-markers`, `sqlite_version` assert, `ui_smoke` (`QT_QPA_PLATFORM=offscreen`), `pipe_dacl`, `naming`, packaging smoke. Nightly = `resilience or performance`. On model/prompt/schema/planner change = `eval` (verify off-machine hash manifest; regression blocks). Weekly/release = `soak`. Hardware suite on self-hosted GPU runner.
- **Config:** Pydantic settings, `schema_version`, `ORION_*` overrides, `%LOCALAPPDATA%\Orion\config.json`; sections runtime/model (digest, `num_ctx` ≥8192, parallelism 1, KV cache), resources, ipc, logging, backup, security (source labels, redaction, pipe DACL policy), proactive, ui (theme default system). Secrets never in config — Credential Manager/DPAPI.
- **Logging:** JSON with `ts/level/logger/event/run_id/objective_id/task_id/action_id/capability/digest/source_label/outcome/duration_ms`; redaction at the handler (file/console/IPC/dumps) with denylist regex + `secret=True` marker; hashes and lengths only, never bodies; canary tests.
- **Retention:** logs 50 MB rotate / 30 days / 200 MB; events 90 days or 100k rows; snapshots last 5 versions/file, 30 days, 5 GB; backups daily×7 weekly×4 monthly×12 with ≥1 off-machine; eval artifacts last 20 runs; experiments 30 days post-decision; temp 24 h.
- **Test strategy:** deterministic fake provider only in `tests/fakes/` (scripted malformed JSON, bad args, latency, restart, invented claims); hardware-in-the-loop for real Ollama/GPU; kill-at-every-action-step; Stop with UI frozen + resident hung; undo/git restore; injection canaries in files/web/tool output/repo Git config (GitSpawn) — measured and reported, not called "blocked"; WAL checkpoint/reset cycles + `integrity_check`; 7-day soak sampling RSS/handles/processes/disk.
- **Evaluation harness:** versioned Pydantic case schema, ≥50 cases by phase 3, master + hashes off-machine and re-verified before release results, N=5 repeats in phase 0 / N=10 per job in phase 5, pass rate + variance (stdev, Wilson CI), record model digest/version/sampling/prompt version; Heretic vs stock on identical cases; regression blocks changes.

---

## 8. Risks and ADRs (condensed register)

| ADR | Decision | Default |
|---|---|---|
| 001 | Model artifact + SHA-256 + GPU UUID | Heretic Q4_K_M pinned by digest, 1660 by UUID |
| 002/012 | IPC transport & DACL | pywin32 named pipe, logon-SID allow + NETWORK deny; peer PID/path + nonce; **reject Qt `QLocalServer` and raw TCP** |
| 003 | Gate go/no-go | Recorded in `phase0/gate-results.json`; failure changes model/scope before task engine |
| 004/005 | Packaging / driver | PyInstaller one-folder; hold 58x if both GPUs fitted; **never depend on 980 compute** |
| 006/028 | SQLite runtime | ≥3.51.3 asserted at bootstrap/health/CI/packaging; fail closed; backup via online API |
| 007/008 | Logging / Stop | Redaction at handler; supervisor + Job Object + hotkey + 2 s escalation + persisted stop state |
| 009 | Naming | "Orion" product, "Orion V2" public docs, `orion` namespace; CI naming scan |
| 010 | Legacy references | Read-only clean-room; no V1 code, no approval/permission paths, no mock-first in shipped paths; Heretic-UI packaging pattern only |
| 011 | **Licence** | **Blocks R1** — decide LGPL-3.0 / GPL / commercial; `LICENSE` + `NOTICE`; PySide6 6.12.0 pinned or 6.12.1 with ADR |
| 013–025 | Domain decisions | Outbox not event sourcing; effect-aware reconciliation; §4.6 state machine; verification levels; task-scoped context; FTS5 first; isolated lab; opt-in proactivity; per-sensor privacy; disposable VM for hostile repos |
| 026 | Release ordering | RULE-A/B/C in CI |
| 027 | Naming collision | V1 also "Orion" — public docs say "Orion V2"; denylist V1 paths, not the word |

Other top risks: **small-model reliability** (phase 0 gate + narrow schemas + one repair + host templates + experimental labels), **6 GB VRAM/context** (sweep, ≥8k gate, KV q8_0, page tool output, detect CPU fallback), **full-access blast radius** (unreachable backup + restore drill + snapshots + Stop ≠ Undo + budgets), **injection** (accepted risk, measured and reported, source labels are not a defence), **SQLite corruption** (version pin + regression test), **licence contamination** (clean-room + compliance check).

---

## 9. Verification — how to test end-to-end

1. **Phase 0:** clean VM install/launch; migrations empty + previous; confirm `sqlite3.sqlite_version ≥ 3.51.3`; run Spike A benchmark matrix and record `phase0/gate-results.json`; run 20-case eval on both models; run DACL check from a second user/remote context; CI green including offscreen UI smoke and packaging smoke.
2. **Section 14 demo (phase 4):** launch/connect → inspect workspace → objective+plan persisted with brief → capability calls visible in Activity → report written without prompt and removed by Undo → host verifies file list/counts → close UI mid-run and reconnect <2 s → confirm state → kill resident mid-write and verify reconciliation → Activity distinguishes verified from assumed. Must pass ≥9/10 consecutive runs.
3. **Coding jobs (phase 5):** each J1–J5 ≥10 runs across frozen examples, ≥80% pass and zero false success claims; J4/J5 integrity guards prove no test was deleted/skipped/weakened; hostile repos only in disposable VM; backup restore proven.
4. **Every release cut:** re-run phase 11 gates, verify eval master hashes from off-machine copy, scan logs for secrets, confirm naming scan and licence files, test install/upgrade/rollback/uninstall.
5. **Ongoing:** 7-day soak with no unbounded memory/handle/process/disk growth; nightly resilience/performance; eval on every model/prompt/schema/planner change.

---

## 10. First implementation ticket and rollout order

**Ticket 1 — Phase 0 Spike A:** download the exact Heretic shard set, record SHA-256 and blob digest, import text-only via local Modelfile wildcard (`FROM /path/Qwen3.5-4B-heretic-Q4_K_M-*.gguf`), pin `CUDA_VISIBLE_DEVICES` to the 1660 UUID, verify `ollama ps` shows GPU, sweep `num_ctx` {4k, 8k, 16k, 32k} × KV `f16`/`q8_0` × Q4_K_M/Q5_K_M, measure cold start/warm tok/s/first-token/peak VRAM, run the tool-call/stop-token template contract against Heretic and stock `qwen3.5:4b`, and record the SQLite version. This feeds ADR-001, ADR-002, ADR-024, ADR-028 and the phase 0 gate.

Strict rollout: **0 → 1 → 2 → 3 → 4 → 5 (R1) → gate → 6 → 7 (R2) → 8 → 9 → 10 (R3) → 11**, proving one coherent slice behind stable interfaces before expanding. No parallel subsystem builds.
