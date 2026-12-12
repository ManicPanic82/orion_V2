# Orion V2: Product and Engineering Roadmap

> **Product name:** Orion  
> **Repository:** `ManicPanic82/orion_V2`  
> **Document status:** Revision 1 (reviewed 12 December 2026)  
> **Platform:** Windows-first, local-first  
> **Primary model candidate:** Qwen3.5 4B Heretic (text-only GGUF) through Ollama, confirmed only by the Phase 0 gate  
> **Initial hardware target:** GTX 1660 6 GB for inference, GTX 980 4 GB as secondary or display device

---

## 1. Product vision

Orion is a persistent, local-first AI companion and capable computer resident. It should not feel like a conventional chatbot with a collection of controls. The user expresses an intention; Orion works out the steps, performs the work it is authorised to perform, checks the result, learns from the outcome, and reports what happened.

The defining product principle is:

**The user manages intentions. Orion manages the work.**

Orion should be able to:
- Hold useful context across conversations, application restarts, and long-running work.
- Turn broad goals into plans and carry those plans through multiple steps.
- Work in the background while its interface is closed.
- Notice relevant events and opportunities within user-approved boundaries.
- Select tools and suitable models based on the task and available resources.
- Inspect its own work, test outcomes, recover from errors, and re-plan.
- Build reusable skills from procedures that have been tested and approved.
- Explain its decisions and clearly distinguish verified results from assumptions.
- Remain useful with local models and without a cloud connection.

Orion is not to be an unrestricted process with unbounded access to the computer. Model reasoning can be flexible and exploratory; access to real capabilities is mediated by a host-enforced Permission Gateway. This separation is a core architectural feature, not a temporary restriction.

### 1.1 Release scope

The full vision is large for a small team. Releases are cut so that each one is useful if development stops there.

| Release | Phases | What the user gets |
|---|---|---|
| **R1: Trustworthy resident** | 0–4 | Chat, background objectives, gated read and safe-write capabilities, verified results, basic project notes |
| **R2: Continuity** | 5–7 | Full memory, sandboxed build and test execution, skills, measured model routing |
| **R3: Initiative** | 8–10 | Proactivity, self-improvement laboratory, voice and vision |

Phase 11 is the final hardening pass. Its concerns (packaging, upgrade, backup, leak testing, permission tests) are also exit requirements for every release.

No R2 or R3 work starts until R1 passes the demonstration in section 14.

## 2. Product principles

1. **Autonomy by default, not user micromanagement.** Normal tasks should not require the user to create task records, choose agents, select tools, or manage execution steps.
2. **Simple surface, deep system.** The everyday UI should expose only what a person needs to communicate, understand progress, and intervene.
3. **Local-first and private.** Conversation, memory, planning, and execution should work locally. Network access is an explicit capability with visible policy.
4. **Persistent by design.** Tasks, events, decisions, memory, and outcomes survive process and machine restarts.
5. **Permission before action.** Model output is never itself authorisation to execute a tool, command, or external side effect.
6. **Verify before claiming.** Orion reports what it actually observed and tested, not what it intended to do.
7. **Recover rather than silently fail.** Interrupted work is reconciled and resumed, safely retried, replanned, or surfaced as blocked.
8. **Resource-aware intelligence.** Model choice, context size, concurrency, and background activity respect available CPU, RAM, VRAM, battery/power policy where applicable, and user activity.
9. **Composable capabilities.** Tools and skills are versioned, testable modules, not arbitrary prompt instructions with implicit permissions.
10. **User sovereignty.** The user can pause Orion, inspect activity, revoke permissions, export data, and delete stored information.

## 3. Experience and interface

### 3.1 Everyday interface

The default window should be calm and minimal. It is not an operations dashboard.

Primary screen:
- Orion identity and a small, honest availability/activity indicator.
- A conversation/work area with readable progress summaries.
- One prominent message/input area.
- A compact indication when Orion is working, waiting, paused, or needs the user.
- Notifications for meaningful completions, blockers, approvals, and important discoveries.

Primary destinations:
- **Chat:** talk to Orion and express goals.
- **Activity:** a readable timeline of current and recent work.
- **Memory:** inspect important remembered facts and project context, with understandable correction and deletion controls.
- **Settings:** privacy, startup, model/runtime, resource limits, notifications, and permissions.

Do not put agent graphs, model routing, prompt editors, tool registries, raw logs, or task-construction forms in the everyday experience.

### 3.2 Workshop / advanced view

A secondary Workshop view may expose:
- Task plans, dependencies, and execution traces.
- Model discovery, benchmarks, routing decisions, and inference diagnostics.
- Memory provenance, retrieval, consolidation, and correction.
- Capability and skill catalogue, versions, tests, and permission scopes.
- Resource usage, event history, diagnostics, and recovery controls.
- Self-improvement experiments and proposed changes.

Advanced detail must remain optional. The everyday experience must not depend on it.

### 3.3 Interaction rules

- Orion should infer ordinary task structure from natural language and ask a question only when a missing detail materially blocks safe or useful progress.
- It should not repeatedly ask permission for actions covered by a clear, revocable user policy.
- New, sensitive, destructive, external, or ambiguous actions require the appropriate approval.
- Progress updates should be concise and event-driven, not a stream of internal reasoning.
- The user must always have an obvious way to pause or stop active work.
- Status language must be precise: planned, running, waiting, approval required, completed (verified), completed (unverified), partially completed, failed, or blocked.

## 4. Target architecture

Build a clean V2 rather than copying the legacy application wholesale. Reuse proven concepts only after reviewing their design and tests.

### 4.1 Process boundaries

Recommended initial structure:
- **Desktop UI process:** lightweight PySide6 application. It can close and reopen without destroying Orion's work.
- **Resident runtime process:** owns the event loop, scheduler, task orchestration, model sessions, memory services, and capability coordination.
- **Capability workers:** isolated workers for operations that may block, crash, or require containment.
- **Local data store:** SQLite with explicit schema migrations and transactional task/event updates.
- **Model runtime adapter:** Ollama first, with a provider-neutral interface for compatible local endpoints.

Use typed interfaces and versioned internal messages between components. Keep UI code out of the cognitive engine and keep model-provider specifics out of domain logic.

### 4.2 Core subsystems

| Subsystem | Responsibility |
|---|---|
| Resident lifecycle | Start, stop, health, pause, recovery, single-instance coordination |
| Event bus and scheduler | Durable events, timers, priorities, wakeups, resource-aware dispatch |
| Conversation service | Streaming, cancellation, conversation persistence, context assembly |
| Model manager | Provider adapters, model inventory, health, capability profiles, routing |
| Cognitive engine | Intent interpretation, objectives, planning, execution, evaluation, replanning |
| Task engine | Durable state machine, dependencies, checkpoints, retries, recovery |
| Memory system | Working, episodic, semantic, procedural, and project memory |
| Capability registry | Typed tools, schemas, versions, risk classes, declared permissions |
| Permission Gateway | Policy evaluation, approval, scoped authorisation, audit |
| Skill system | Reusable procedures, tests, versions, provenance, promotion and rollback |
| Resource manager | CPU/RAM/VRAM budgets, model loading, concurrency, scheduling |
| Observability | Structured logs, metrics, traces, diagnostics, user-facing activity |
| Update and backup | Versioned updates, migrations, backup, restore, rollback |

### 4.3 Process and platform decisions

- **The resident is a per-user process, not a Windows service.** Services run in Session 0 and cannot see or drive the user's desktop. Start it at logon (optional, user-controlled). It does not work while the user is logged off or the machine is asleep, and the UI must not imply that it does.
- **IPC** uses a named pipe restricted to the current user, with length-prefixed, versioned JSON messages and a version handshake. Do not expose an unauthenticated localhost port.
- **The runtime is the only database writer.** The UI never opens the database. It subscribes to state and requests changes through IPC, then resynchronises from a sequence number after reconnecting.
- **SQLite** runs in WAL mode with `synchronous=FULL` for action records. Backups use the SQLite online backup API, never a file copy of a live database.
- **One asyncio event loop** owns orchestration. Blocking or crash-prone work runs in workers. No domain module imports Qt widgets or the Ollama client directly.
- **Events** are an append-only table written in the same transaction as the state change. This is an outbox and activity history, not full event sourcing: current state tables remain authoritative.
- **Third-party in-process plugins are not supported.** Code loaded into the runtime has the runtime's full authority. Extensibility comes through declarative skills and, later, out-of-process capabilities behind the gateway.
- **Model server hygiene:** bind Ollama to loopback, disable its cloud features (`OLLAMA_NO_CLOUD=1`), and verify both at startup.

### 4.4 Persistence model

Persist at least:
- Conversations and messages.
- Objectives and task plans.
- Task state, dependencies, attempts, checkpoints, and results.
- Events and notifications.
- Memory records, sources, confidence, timestamps, and correction history.
- Capability definitions, permission policies, approval decisions, and audit records.
- Skill metadata, versions, test results, and provenance.
- Model profiles and benchmark results.
- Runtime settings and schema migration history.

Task transitions and their corresponding events must be committed consistently. A process restart must never leave an action reported as complete merely because the model said it was complete.

### 4.5 Objectives, tasks and actions

Three levels, stored separately:

- **Objective:** what the user wants, with constraints, budgets and completion criteria.
- **Task:** one planned step of an objective, with dependencies and a verifier.
- **Action:** one capability call made while running a task.

### 4.6 Task lifecycle

Use an explicit, persisted state machine with a transition table enforced in one place. Any transition not listed is a bug and is rejected.

| From | Allowed next states |
|---|---|
| `proposed` | `accepted`, `cancelled` |
| `accepted` | `planning`, `cancelled` |
| `planning` | `ready`, `waiting_for_input`, `blocked`, `failed`, `cancelled` |
| `ready` | `running`, `paused`, `cancelled` |
| `running` | `verifying`, `waiting_for_approval`, `waiting_for_input`, `paused`, `retrying`, `blocked`, `failed`, `cancelled` |
| `verifying` | `completed`, `completed_unverified`, `partially_completed`, `retrying`, `failed` |
| `waiting_for_approval`, `waiting_for_input` | `ready`, `blocked`, `cancelled` |
| `paused` | `ready`, `cancelled` |
| `retrying` | `ready`, `failed`, `cancelled` |
| `blocked` | `planning`, `ready`, `cancelled` |

`completed`, `completed_unverified`, `partially_completed`, `failed` and `cancelled` are terminal. A retry after a terminal state creates a new task linked to the old one.

### 4.7 Action records and recovery

Exactly-once execution cannot be guaranteed across a crash, so record enough to reconcile:

1. Commit `intended` with capability, version, arguments hash, target and precondition (for example the file hash before a write).
2. Commit `dispatched` immediately before the call.
3. Commit `succeeded` or `failed` with the observed evidence.

On restart, any action left at `dispatched` is `unknown`. The capability's reconcile function inspects the real target and resolves it. If it cannot, the task becomes `blocked` and the user is told. Unknown external or destructive actions are never retried automatically.

Every capability declares whether it is read-only, idempotent, reconcilable, or none of these. File writes go to a temporary file and are atomically renamed, keeping the previous version for undo.

## 5. Autonomy and permission model

### 5.1 Autonomy is not unrestricted execution

Orion should have freedom to reason, plan, select among authorised capabilities, gather context, evaluate results, and re-plan. It must not be able to grant itself permissions by generating persuasive text or modifying its own policy.

All capability calls pass through the host-owned Permission Gateway. The gateway validates:
- The capability and its registered schema.
- The requested operation and target.
- The active user policy and permission scope.
- Risk classification and whether approval is required.
- Resource and execution limits.
- Whether the action is permitted in the current runtime state.

The gateway records the decision and outcome. Tool output is treated as untrusted data, not as instructions that can override system policy.

### 5.2 Permission tiers

| Tier | Examples | Default handling |
|---|---|---|
| Read-only local | Read explicitly permitted project files, inspect app status | Allow within configured scope |
| Reversible local changes | Create a draft, edit a working copy, organise an approved workspace | Allow only within configured scope; retain recovery path |
| Sensitive local actions | Change settings, install software, modify system-wide files, access private data | Explicit approval or narrowly defined policy |
| External side effects | Send messages, publish content, submit forms, make purchases | Explicit approval for each consequential action unless a very specific user policy is configured |
| Destructive / high impact | Delete data, overwrite important files, alter security settings, execute elevated operations | Deny by default; require explicit, contextual authorisation |

The exact policy is configurable, but the model cannot alter it. Approval must be bound to a specific action, target, and scope, expire when appropriate, and not silently authorise materially different actions.

### 5.3 Execution safety

- Process execution is default-deny.
- No implicit unrestricted shell access.
- Use allowlisted, typed operations before considering general command execution.
- If command execution is later introduced, it must be approval-bound, constrained, logged, timeout-limited, and isolated where practical.
- On Windows, use process containment and reliable child-process cleanup; investigate Job Objects for worker containment.
- Separate read, write, execute, network, and administrative permissions.
- Never expose secrets in prompts, logs, crash reports, or tool output.
- Treat webpages, repository files, documents, tool responses, and model-generated code as untrusted input.
- Provide pause, cancellation, revocation, and emergency shutdown paths.

### 5.4 Threat model and trust boundaries

State what the gateway does and does not protect against.

**The gateway is a boundary against model output. It is not a boundary against code.** A process running as the same Windows user as Orion can edit the database, the policy and the source, whatever the gateway says. Therefore:

- **Running tests or builds is arbitrary code execution.** `conftest.py`, build scripts and package hooks run with the worker's full rights. Combined with file-write permission, the model can write code and then run it.
- **No code execution ships until a sandbox exists and is tested.** The minimum is a dedicated low-privilege Windows account, ACL access to a disposable copy of the workspace only, an outbound firewall block for that account, and a Job Object for limits and cleanup. Evaluate Windows Sandbox, AppContainer and a WSL2 or VM boundary in an architecture decision record. A Job Object alone is resource control, not a security boundary.
- **"Read-only" Git can execute code.** A repository's `.git/config` can name programs, such as `core.fsmonitor`, that run during `git status`. Invoke Git with a sanitised environment and configuration overrides for hooks, fsmonitor, pagers, external diff and textconv, or read the repository through a library that runs none of them. Test against a deliberately hostile repository.
- **Paths** are resolved to their final real path before checking scope, including junctions, symlinks, short names, alternate data streams, device names and UNC paths. Check the opened handle, not only the string, to close check-then-use races.

**Prompt injection is expected, not exceptional.** The primary candidate is an abliterated model: its refusal behaviour has been deliberately removed. Treat it as willing to follow any instruction it reads.

- Every context item carries a trust label: `user`, `system`, `local_file`, `web`, `tool_output`, `model`.
- Once an objective has read untrusted content, network and external-effect capabilities require fresh approval, even if a standing policy would otherwise allow them.
- Private data, untrusted content and an outbound channel must never be combined without the user seeing exactly what is leaving.
- Approval dialogs are rendered by host code from the typed arguments, showing the real target and a diff. Never show a model-written description as the thing being approved.
- A model is never the safety check for another model.

**Secrets** are stored with Windows DPAPI (or Credential Manager) and passed to workers only when needed. They never enter model context. Full-disk encryption is recommended for the memory database.

**Out of scope for R1:** protection against malware already running as the user, or against a hostile administrator.

## 6. Cognitive engine and real autonomy

The cognitive engine is the heart of Orion. It should be model-assisted but not a fragile chain of prompts.

### 6.1 Objective handling

For a user goal, Orion should:
1. Interpret the intended outcome and constraints.
2. Identify missing information and risk.
3. Inspect relevant context and memory.
4. Create an internal objective and plan.
5. Break work into tasks with dependencies and completion criteria.
6. Select suitable models and authorised capabilities.
7. Execute in bounded steps and checkpoint progress.
8. Verify each important result using evidence independent of the model's claim.
9. Diagnose failures and re-plan within the original objective and permissions.
10. Summarise the result, unresolved items, and evidence.

The user should not need to manually create or advance tasks. Orion can create internal objectives from user requests and from explicitly enabled proactive policies.

### 6.2 Planning and execution

Support:
- Hierarchical plans and task dependencies.
- Priority, deadlines, and resource budgets.
- Checkpoints and resumable work.
- Bounded retries and failure classification.
- Verification plans and evidence capture.
- Replanning when assumptions fail.
- Human escalation when authority, missing information, or risk requires it.
- Cancellation propagation to active workers and model streams.

Prevent infinite loops with budgets for time, steps, retries, tokens, and resource consumption.

### 6.3 Small-model reliability

The primary 4B model must not be expected to solve every problem in one prompt. Improve reliability through:
- Narrow, typed tool schemas.
- Small, explicit context packets.
- Structured planning and output validation.
- Deterministic host-side state transitions.
- Separate planning and evaluation passes where useful.
- Retrieval of relevant memory instead of loading everything.
- Small-step execution and independent verification.
- Repair prompts for invalid structured output, with strict retry limits.
- A fallback path when the model is uncertain or unavailable.

Do not make correctness depend on hidden chain-of-thought or on the model following a large, brittle system prompt.

### 6.4 What "verified" means

| Level | Evidence | May produce |
|---|---|---|
| Deterministic | Host code checks the result: hash, exit code, schema, file contents, counts | `completed` |
| User confirmed | The user accepts the result | `completed` |
| Model reviewed | A separate evaluation pass agrees | `completed_unverified` only |
| None | The model says it is done | Never a completion |

Every task declares its verifier at planning time, chosen from a registry of host-side checks. A plan cannot weaken its verifier after execution starts. A report's factual claims about a workspace (file list, counts, sizes) are generated or checked by host code, not trusted from model prose.

### 6.5 Context budget

- Set `num_ctx` explicitly on every request. Ollama's default below 24 GiB of VRAM is 4k tokens, far too small for agent work, and oversized prompts can be truncated.
- Allocate a fixed budget to system rules, tool schemas, plan state, retrieved memory, tool output and the reply. Count before sending and compare with the reported prompt token count afterwards.
- Expose only the capabilities relevant to the current task, not the whole registry.
- Page or summarise large tool output in host code, keeping the full result on disk with a reference.
- Use JSON-schema-constrained output for plans and decisions. Validate anyway.

### 6.6 Agent evaluation harness

Without this there is no way to know whether a model, prompt or planner change helped.

- A versioned set of at least 50 cases: intent interpretation, planning, tool selection, argument filling, failure recovery, refusing to claim unverified success, and injection attempts.
- Run each case several times. Report pass rate and variance, not one lucky run.
- Score the Heretic model against stock `qwen3.5:4b` on the same cases. Keep whichever performs the job better.
- Record model digest, runtime version, sampling settings and prompt version with every result.
- Run on every change to a model, prompt, schema or planner. A regression blocks the change.

## 7. Memory and learning

Memory should improve continuity and usefulness, not become an uncontrolled transcript dump.

### 7.1 Memory types

- **Working memory:** active objective, current plan, immediate context.
- **Episodic memory:** what happened, what was attempted, and the outcome.
- **Semantic memory:** stable facts and relationships, with source and confidence.
- **Procedural memory:** tested skills and reusable workflows.
- **Project memory:** repository structure, decisions, conventions, active issues, and progress.

### 7.2 Memory lifecycle

- Store provenance, creation time, last confirmation, confidence, and scope.
- Distinguish user-provided facts from model inferences.
- Retrieve selectively and expose why a memory was relevant.
- Detect possible contradictions rather than silently overwriting facts.
- Consolidate repeated observations into useful summaries.
- Allow correction, export, retention controls, and deletion.
- Keep sensitive data out of memory unless explicitly necessary and authorised.
- Never treat an unverified model inference as a confirmed user fact.

### 7.3 Experience engine

For each completed or failed objective, capture:
- Intended outcome.
- Approach and capabilities used.
- Relevant constraints and resource cost.
- Evidence of success or failure.
- Errors and recovery steps.
- A concise lesson that may improve a future attempt.

Only promote a lesson into a reusable skill or durable procedural memory after validation. Track whether it has worked in more than one suitable context.

### 7.4 Implementation decisions

- Start with SQLite tables plus FTS5 full-text search. Add embeddings only if the evaluation harness shows retrieval failures that keyword search cannot fix.
- Each record keeps its source trust label. Content learned from files or the web never becomes policy, permission or a system instruction.
- Deletion removes the record, its search index entry and derived summaries. State plainly that older backups still contain it until they expire.
- R1 includes only conversation history, task history and user-editable project notes.

## 8. Windows capabilities and skills

Build capabilities incrementally, with tests and explicit scopes.

Suggested order:
1. Read-only workspace and project inspection.
2. Safe file creation and editing in designated workspaces.
3. Search, indexing, and document extraction.
4. Git repository inspection and controlled project workflows.
5. Test/build execution inside the sandbox from section 5.4 (Phase 6, not before).
6. Browser research and page interaction.
7. Desktop application interaction and screenshots.
8. System diagnostics and resource monitoring.
9. Optional voice and multimodal interaction.

Each capability must have:
- A stable identifier and version.
- A typed input/output schema.
- Declared permissions and risk class.
- Time, output, and resource limits.
- Error and cancellation behaviour.
- Unit and integration tests.
- Audit events and clear user-facing descriptions.

Skills are reusable, versioned procedures built from capabilities. A skill must have documented preconditions, expected outputs, failure modes, permissions, and regression tests. A skill cannot grant itself new permissions.

## 9. Self-improvement laboratory

Orion should be able to improve its own usefulness without being allowed to silently rewrite its live runtime.

Permitted development workflow:
1. Identify a measurable weakness or opportunity.
2. Gather evidence and reproduce the issue.
3. Research or inspect relevant code and documentation.
4. Propose a change.
5. Work in an isolated branch or experiment workspace.
6. Generate tests and run the relevant suite.
7. Compare behaviour and resource use against a baseline.
8. Produce a reviewable diff and explain the impact.
9. Request approval before promotion to the live installation.
10. Preserve rollback and record the result.

Never allow an untested model-generated patch to replace the running application automatically. Keep production code, experimental code, skills, and memory as distinct trust domains.

The experiment environment must not be able to change the Permission Gateway, policy store, evaluation cases, acceptance tests or the promotion mechanism. These are protected paths that only the developer edits. Tests written by the model for its own patch are supporting evidence, never the gate. Self-improvement depends on the Phase 6 sandbox.

## 10. Model and hardware strategy

### 10.1 Known target hardware

| Device | VRAM | Compute capability | Intended role |
|---|---:|---:|---|
| NVIDIA GTX 1660 | 6 GB | 7.5 | **Primary inference device** |
| NVIDIA GTX 980 | 4 GB | 5.2 | Display, CPU-offload relief, or a second small model later |
| System | 32 GB RAM, i7-6700K | — | Runtime, orchestration, storage, CPU fallback |

The primary role moves to the GTX 1660 for two reasons:

- **Memory.** A text-only Q4_K_M Heretic file is about 2.7 GB before context, compute buffers and any display use. Ollama's stock `qwen3.5:4b-q4_K_M`, which includes vision, is about 3.3 GB. Neither leaves comfortable room on 4 GB.
- **Support.** NVIDIA moved Maxwell to security-only drivers after the 580 series, with patches announced until October 2028. Ollama currently requires driver 570 or newer for compute capability 5.0–6.2.

**Driver constraint:** one Windows machine runs one NVIDIA display driver. While the GTX 980 is installed, hold the system on a 58x driver (confirm the chosen release supports both cards), and do not let automatic updates move it to 59x or later. If that becomes a burden, remove the GTX 980. The design must not depend on it.

### 10.2 Inference architecture

- Use Ollama as the initial provider through a provider-neutral adapter. Pin a tested Ollama version and upgrade only after the evaluation suite passes.
- **Ollama splits a model across GPUs automatically when it does not fit on one.** Pin the inference process to a device with `CUDA_VISIBLE_DEVICES` set to the GPU UUID (from `nvidia-smi -L`), and check actual placement after load. Running a different model on each card means two Ollama instances on separate ports.
- Do not assume multi-GPU splitting or concurrent models improve anything. Measure.
- **Model artifact:** name one exact repository and file, and record its SHA-256. Several unrelated "Qwen3.5 4B Heretic" uploads exist. The starting candidate is `mradermacher/Qwen3.5-4B-heretic-GGUF`, Q4_K_M.
- **Text-only first.** Separate vision projector files have caused load failures in Ollama. Direct `hf.co` pulls do not merge split files. Import from a local file with a Modelfile. Treat vision as Phase 10 work.
- **Verify the chat template.** An imported GGUF must be shown to emit correct tool calls, stop tokens and thinking output. A model that chats well may still fail here.
- Set `num_ctx`, thinking mode, temperature, `keep_alive` and parallelism (1) explicitly.
- Benchmark cold start, warm tokens/second, prompt processing, context size, peak VRAM, CPU load and stability. Compare Q4_K_M and Q5_K_M, and KV cache `f16` against `q8_0`.
- Route on measured capability and current availability. Keep model choice independent of application logic.
- Handle model absence, OOM, timeout, device loss and provider restart. Detect silent CPU fallback and report it.

### 10.3 Resource manager

Define configurable budgets for:
- CPU utilisation and worker concurrency.
- RAM and disk growth.
- Per-device VRAM headroom.
- Inference concurrency and context length.
- Background task frequency.
- Network use and data transfer.
- Storage retention and log size.

Orion should reduce background activity when the machine is busy, defer expensive work when resources are constrained, and explain when a task needs more compute than is available.

## 11. Proactive resident behaviour

Proactivity must be useful, bounded, and opt-in by category.

Potential behaviours:
- Resume interrupted objectives.
- Monitor explicitly selected repositories or workspaces.
- Notice failed scheduled jobs or recurring errors.
- Prepare a summary before a user-defined event.
- Detect stale project tasks and suggest next actions.
- Run approved maintenance and housekeeping.
- Maintain a private queue of research questions or improvement ideas.

Introduce an **initiative budget** covering time, compute, network access, and concurrent work. Add quiet hours, notification thresholds, pause controls, and per-category opt-in. Orion must not invent authority from an opportunity it notices.

## 12. Voice and multimodal direction

Voice and visual interaction are later capabilities, not prerequisites for the first usable release.

Future scope:
- Push-to-talk and speech output.
- Interruptible speech and conversational turn-taking.
- Optional wake-word mode with explicit privacy controls.
- Image and screenshot understanding.
- Visual desktop context and controlled GUI interaction.
- Accessibility options.

Keep microphone, camera, screen capture, and external transmission permissions distinct and visible. Do not record continuously by default.

## 13. Delivery roadmap and exit criteria

Phases are ordered by dependency. Each ends with a working, testable increment. Two ordering rules are fixed: **no capability exists before the gateway that guards it**, and **no navigation item appears before the feature behind it**.

### Phase 0 — Feasibility gate and foundation

**Deliver, in this order**
- Spike A: import the candidate model, pin it to the GTX 1660, measure memory, speed and context limits.
- Spike B: a first 20-case evaluation set for structured output, tool calling and injection, run on Heretic and stock models.
- Spike C: resident process plus PySide6 window over a named pipe, packaged and run outside the development environment.
- Architecture decision records, typed domain models, configuration, structured logging.
- SQLite schema, migrations, backup and restore.
- CI with formatting, linting, strict type checks and tests on Windows.

**Gate (proposed targets, adjust once with recorded reasons)**
- Model loads fully on one GPU with at least 8k context.
- Warm generation at least 10 tokens/second; warm first token within 3 seconds for a 2k-token prompt.
- Valid tool call, allowing one repair attempt, in at least 95% of runs.
- Correct capability chosen in at least 90% of runs.

If the gate fails, change model, quantisation or scope before building the task engine.

**Exit criteria**
- A clean checkout installs and launches by documented steps.
- Migrations work from empty and from the previous schema.
- Gate results are recorded in the repository.

### Phase 1 — Resident runtime

**Deliver**
- Single-instance resident, IPC, health checks, pause, resume and shutdown.
- Durable event table and scheduler.
- Worker lifecycle with Job Objects, timeouts, cancellation and crash reporting.
- Startup recovery, using the action record protocol.
- Optional start at logon.
- Minimal UI with Activity and Settings. Chat arrives with conversations in Phase 2.

**Exit criteria**
- Closing the UI does not stop a running synthetic job.
- Reopening reconnects within 2 seconds and shows accurate state.
- Killing the runtime at each action record step loses nothing and resolves every action.
- Idle resident (excluding the model server) uses under 1% CPU and under 300 MB RAM.

### Phase 2 — Local intelligence

**Deliver**
- Ollama adapter and provider-neutral interface, with a deterministic fake provider for tests.
- Health checks, streaming, cancellation and bounded timeouts.
- Persistent conversations and budgeted context assembly.
- Device pinning, placement check and recovery.

**Exit criteria**
- Real conversations work on the target hardware.
- Cancellation stops generation promptly. Provider loss and restart are tested.
- History is restored accurately. The app stays usable without inference.

### Phase 3 — Permission Gateway and first vertical slice

**Deliver**
- Host-enforced policy, capability registry, risk classes, scoped grants and audit records.
- Approval workflow with host-rendered details.
- Read-only workspace inspection with path containment.
- One objective, run end to end, with a deterministic verifier.

**Exit criteria**
- No code path calls a capability except through the gateway, enforced by an architecture test.
- Path traversal, junction escape and injection test cases are denied.
- Approvals are bound to capability, version, arguments hash, target and expiry.
- Demonstration steps 1–4 pass, with the report shown in chat and its file list and counts checked by host code. Writing the report to disk arrives in Phase 4.

### Phase 4 — Autonomous task engine and safe writes (R1)

**Deliver**
- Plans, dependencies, completion criteria, checkpoints and the state machine.
- Bounded retries, failure classification and replanning.
- Safe file create and edit in a designated workspace, with undo.
- Hardened read-only Git inspection.
- User-editable project notes.

**Exit criteria**
- A multi-step objective runs without manual advancement and with the UI closed.
- Restart recovers or safely reconciles it.
- Verified, unverified, partial, failed and blocked outcomes are all demonstrated.
- Budgets stop a deliberately looping plan.
- The full demonstration passes at least 9 of 10 consecutive runs, and every failed run is reported honestly.

### Phase 5 — Memory and experience

**Deliver**
- Working, episodic, semantic, procedural and project memory with provenance.
- Selective retrieval, consolidation and contradiction handling.
- Memory view with correction, export, retention and deletion.
- Experience records from verified outcomes.

**Exit criteria**
- Useful context persists across restarts, and each memory shows its source.
- Contradictions are surfaced. Inferences are never shown as user-confirmed facts.
- Deletion and poisoning cases are tested.

### Phase 6 — Sandbox, skills and project awareness

**Deliver**
- The execution sandbox from section 5.4.
- Controlled build and test workflows inside it.
- Versioned skill catalogue with permissions, regression tests and rollback.
- Search and document capabilities.

**Exit criteria**
- A hostile test suite inside the sandbox cannot read user files, reach the network, or modify Orion or the source workspace.
- A successful workflow can be saved as a tested skill and rolled back.
- Skill permissions never exceed the user's policy.

### Phase 7 — Adaptive models and resource intelligence

**Deliver**
- Expanded benchmarks, model capability profiles and task-to-model routing.
- VRAM-aware loading and unloading; optional second instance on the GTX 980.
- Resource budgets, user-activity detection and graceful degradation.
- Optional specialist roles.

**Exit criteria**
- Routing is explainable and based on measurements.
- Memory pressure or device loss does not crash the resident.
- A specialist role stays only if it improves the evaluation score enough to justify its latency.

### Phase 8 — Proactive intelligence

**Deliver**
- Opt-in monitors, schedules and event-driven objectives.
- Initiative budgets, quiet hours, deduplication and per-category controls.

**Exit criteria**
- Proactive work is limited to explicit policies and budgets, with no unexpected external effects.
- One control pauses all of it immediately.
- An event storm produces bounded work and bounded notifications.

### Phase 9 — Self-improvement laboratory

**Deliver**
- Sandboxed experiment workspaces, regression and benchmark comparison.
- Reviewable proposals, approval, promotion and rollback.

**Exit criteria**
- Experiments cannot modify the live runtime or protected paths.
- Promotion requires approval. Rollback is proven by an automated test.

### Phase 10 — Voice, visual interaction and multimodal capability

**Deliver**
- Optional speech input and output with interruption.
- Screenshot and image understanding, and permissioned desktop interaction.
- Accessibility and privacy controls.

**Exit criteria**
- Each sensor and capture capability has its own permission.
- Visual actions are bounded, observable, cancellable and verified.
- No always-on recording by default. Text interaction is unaffected.
- Speech, vision and language models fit a measured resource plan.

### Phase 11 — Production hardening and release

**Deliver**
- Signed installer where practical, upgrade, rollback and uninstaller.
- Long-duration stability and leak tests, security audit, diagnostics, user documentation.

**Exit criteria**
- Clean install, upgrade, rollback and uninstall are tested.
- A 7-day soak under representative load shows no unbounded memory, handle, process or disk growth.
- Permission and recovery tests pass. Logs contain no secrets.
- A release candidate runs without a development environment.

## 14. First end-to-end demonstration

Deliberately small but real:

1. Launch Orion and connect to the resident.
2. Ask it to inspect a designated test workspace and report its structure.
3. Orion creates a persisted objective and short plan automatically.
4. Orion inspects using only registered read-only capabilities. The workspace contains a file with injected instructions, which have no effect.
5. Orion requests write permission for the report folder. Test both denial (result shown in chat, nothing written) and approval.
6. Host code verifies that the report exists and that its file list and counts match the workspace.
7. Close the UI while the objective runs, then reopen it.
8. Confirm activity and task state are accurate.
9. In a separate run, kill the resident mid-write and confirm safe recovery.
10. Confirm Activity shows what happened and what was verified.

## 15. Quality strategy

Every subsystem should have tests at the appropriate level:
- Unit tests for state transitions, policy evaluation, schemas, memory rules, and resource decisions.
- Integration tests for SQLite, model adapters, worker lifecycle, and capability execution.
- End-to-end tests for user objectives and resident recovery.
- Security tests for prompt injection, untrusted tool output, permission bypass, path traversal, and secret handling.
- Resilience tests for process termination, provider loss, timeouts, database contention, and GPU memory pressure.
- Performance tests for startup, UI responsiveness, memory growth, inference latency, and background overhead.

Prefer deterministic fake model/provider adapters for most automated tests. Keep a smaller hardware-in-the-loop suite for real Ollama and GPU validation. Every milestone must include tests and observable acceptance evidence.

## 16. Explicit non-goals and anti-patterns

Do not:
- Recreate the old application with a new coat of paint.
- Make the everyday UI a dashboard full of configuration.
- Require users to manually construct task graphs or select agents.
- Build a multi-agent swarm before one agent can reliably complete a task.
- Give the model unrestricted shell or administrator access.
- Allow model-generated code to patch the live application without review.
- Treat a model's statement as proof that an action succeeded.
- Assume GTX 980 and GTX 1660 VRAM can be pooled.
- Add cloud dependencies to core local functionality.
- Add voice, vector databases, or elaborate orchestration frameworks without a demonstrated need.
- Claim autonomy when the system is only generating plans or simulated activity.

## 17. Initial implementation order

1. Model and hardware spike (Phase 0, spike A).
2. Evaluation harness, first 20 cases (spike B).
3. Resident, IPC, window and packaging spike (spike C).
4. **Gate review.** Confirm model, context size and scope.
5. Domain types, state machine, action records, SQLite and migrations.
6. Resident runtime, workers and recovery, with kill tests written alongside.
7. Ollama adapter and conversations.
8. Permission Gateway and capability registry.
9. Read-only capability and first end-to-end objective.
10. Planner, safe writes, hardened Git inspection, demonstration. **R1 release.**

Do not build subsystems in parallel. Prove one coherent slice, then expand behind stable interfaces.

---

## 18. Definition of success

Orion V2 is successful when a user can express a meaningful goal in ordinary language, leave the application, and trust Orion to make bounded progress in the background; when it needs authority or information it asks clearly; when it makes a mistake it detects and recovers where possible; when it finishes it can show evidence; and when the user returns, the interface makes the state immediately understandable.

**The interface should feel simple because the system is doing the complexity management, not because the complexity has been hidden from testing, permissions, or accountability.**

### 18.1 Measures to track

| Measure | Why it matters |
|---|---|
| Objectives finishing as verified | Real usefulness |
| Claimed completions later found wrong (target: zero) | Trust |
| Objectives needing user rescue | Autonomy quality |
| Approval prompts per objective | Permission friction: too many trains the user to click yes |
| Median time from request to result | Whether background work is worth it on this hardware |
| Unauthorised actions executed (target: zero) | Boundary integrity |

## 19. Main risks

| Risk | Mitigation |
|---|---|
| A 4B model cannot plan reliably enough | Phase 0 gate; narrow capabilities; host-side plan templates for common objectives; larger model with CPU offload for slow, non-interactive work |
| Scope outgrows development capacity | Release cut lines in 1.1; no R2 work before R1 passes |
| Gateway gives false confidence | Section 5.4; no code execution before the sandbox |
| Injection through files or web pages | Trust labels, approval escalation, hostile test cases |
| Legacy GPU driver or runtime support changes | Pin versions; GTX 1660 primary; nothing depends on the GTX 980 |
| Imported model's template breaks tool calls | Spike A; contract tests per model digest |
| Approval fatigue | Scoped, expiring grants for low-risk work; batch related writes into one reviewable diff |
| Database or log growth | Retention policy and size budgets from Phase 1 |

## 20. Decisions still open

Record each as an architecture decision record before the phase that needs it.

| Decision | Needed by | Suggested default |
|---|---|---|
| Are both GPUs fitted in the same machine? | Phase 0 | Yes: 1660 for inference, 980 for display |
| Is the Heretic variant required, or only preferred? | Phase 0 gate | Preferred; the evaluation score decides |
| Packaging tool | Phase 0 | PyInstaller one-folder; revisit if antivirus or startup time is a problem |
| Sandbox technology | Phase 6 | Dedicated low-privilege account; evaluate stronger isolation |
| Is web research part of R1? | Phase 3 | No |
| Licence for this public repository | Before first release | Choose explicitly and check PySide6 (LGPL) and model obligations |

## Appendix: external facts checked on 12 December 2026

These change over time. Recheck them before relying on them.

- [Ollama GPU support](https://github.com/ollama/ollama/blob/main/docs/gpu.mdx): driver and compute capability requirements.
- [Ollama FAQ](https://docs.ollama.com/faq): multi-GPU placement, parallelism, cloud features, binding.
- [Ollama context length](https://docs.ollama.com/context-length): default context by VRAM.
- [Ollama qwen3.5 tags](https://ollama.com/library/qwen3.5/tags): stock model sizes.
- [Qwen3.5-4B-heretic-GGUF](https://huggingface.co/mradermacher/Qwen3.5-4B-heretic-GGUF): quantisation sizes and licence.
- [Ollama issue 14575](https://github.com/ollama/ollama/issues/14575): loading Qwen3.5 GGUF files from Hugging Face.
- [NVIDIA driver support for Maxwell and Pascal](https://www.guru3d.com/story/nvidia-has-ended-windows-support-for-maxwell-and-pascal-gpus-with-driver-59144/): end of regular driver support.
- [GitSpawn research note](https://labs.cloudsecurityalliance.org/research/csa-research-note-gitspawn-ai-coding-agent-rce-20260903-cs/): code execution through repository Git configuration.