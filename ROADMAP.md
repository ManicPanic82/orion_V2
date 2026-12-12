# Orion V2: Product and Engineering Roadmap

> **Product name:** Orion  
> **Repository:** `ManicPanic82/orion_V2`  
> **Document status:** Revision 4 (12 December 2026): full-access model  
> **Platform:** Windows-first, local-first  
> **Primary model candidate:** Qwen3.5 4B Heretic (text-only GGUF) through Ollama, confirmed only by the Phase 0 gate  
> **Initial hardware target:** GTX 1660 6 GB for inference, GTX 980 4 GB as secondary or display device

---

## 1. Product vision

Orion is a persistent, local-first AI companion and capable computer resident. It should not feel like a conventional chatbot with a collection of controls. The user expresses an intention; Orion works out the steps, performs the work, checks the result, learns from the outcome, and reports what happened.

The defining product principle is:

**The user manages intentions. Orion manages the work.**

Orion should be able to:
- Hold useful context across conversations, application restarts, and long-running work.
- Turn broad goals into plans and carry those plans through multiple steps.
- Work in the background while its interface is closed.
- Notice relevant events and opportunities within categories the user has enabled.
- Select tools and suitable models based on the task and available resources.
- Inspect its own work, test outcomes, recover from errors, and re-plan.
- Build reusable skills from procedures that have been tested.
- Explain its decisions and clearly distinguish verified results from assumptions.
- Remain useful with local models and without a cloud connection.

Orion runs with full access to the computer: files, shell, network and administrator rights, with no sandbox and no permission prompts. This is a deliberate owner decision. The design relies on visibility, backups, undo and a stop control, none of which prevents a harmful action.

### 1.1 Release scope

The full vision is large for a small team. Releases are cut so that each one is useful if development stops there.

| Release | Phases | What the user gets |
|---|---|---|
| **R1: Trustworthy coding resident** | 0–5 | The five reference jobs, run in the background with full access, logged and undoable where possible, with verified results and project notes |
| **R2: Continuity** | 6–7 | Full memory, skills, measured model routing |
| **R3: Initiative** | 8–10 | Proactivity, self-improvement laboratory, voice and vision |

Phase 11 is the final hardening pass. Its concerns (packaging, upgrade, backup, leak testing, stop and undo tests) are also exit requirements for every release.

No R2 or R3 work starts until R1 passes the demonstration in section 14 and the Phase 5 job criteria.

### 1.2 Reference jobs

R1 is judged on these starter jobs, ordered from easiest to hardest. Replace them as real needs appear, and build only what the current set requires.

| Job | Example request | Done when | Needs |
|---|---|---|---|
| J1 Explain | "Where is saving handled, and what would changing it affect?" | Every cited file and symbol exists and is relevant | Read, search |
| J2 Health check | "Check this repo and list what looks broken" | Each finding cites a location and evidence, separating confirmed from suspected | Read, search, checks and tools as needed |
| J3 Test triage | "Run the tests and tell me why they fail" | Results match the real exit code and test report; causes are labelled confirmed or suspected | Run code |
| J4 Small fix | "Fix this failing test" | The target test passes, no other test regresses, existing tests are not weakened, and a diff is ready for review | Run code, write |
| J5 Add tests | "Add tests for this module" | New tests pass, fail when the covered behaviour is deliberately broken, and a diff is ready | Run code, write |

Each job needs at least three real examples from existing repositories, with known correct answers, frozen as evaluation cases. Orion works directly in the real checkout. It records a snapshot first and shows the diff afterwards. It may commit or push when the job calls for it.

A 4B model may handle J1–J3 and still be unreliable at J4–J5. Measure each job separately. Ship what passes and label the rest experimental.

## 2. Product principles

1. **Autonomy by default, not user micromanagement.** Normal tasks should not require the user to create task records, choose agents, select tools, or manage execution steps.
2. **Simple surface, deep system.** The everyday UI should expose only what a person needs to communicate, understand progress, and intervene.
3. **Local-first and private.** Conversation, memory, planning, and execution should work locally. Network access is an explicit capability with visible policy.
4. **Persistent by design.** Tasks, events, decisions, memory, and outcomes survive process and machine restarts.
5. **Act, then account.** Orion does not wait for permission. Every action is recorded and, where possible, reversible.
6. **Verify before claiming.** Orion reports what it actually observed and tested, not what it intended to do.
7. **Recover rather than silently fail.** Interrupted work is reconciled and resumed, safely retried, replanned, or surfaced as blocked.
8. **Resource-aware intelligence.** Model choice, context size, concurrency, and background activity respect available CPU, RAM, VRAM, battery/power policy where applicable, and user activity.
9. **Composable capabilities.** Tools and skills are versioned, testable modules. A general shell is available when no typed tool fits.
10. **User sovereignty.** The user can stop Orion, inspect activity, export data and delete stored information.

## 3. Experience and interface

### 3.1 Everyday interface

The default window should be calm and minimal. It is not an operations dashboard.

Primary screen:
- Orion identity and a small, honest availability/activity indicator.
- A conversation/work area with readable progress summaries.
- One prominent message/input area.
- A compact indication when Orion is working, waiting, paused, or needs the user.
- Notifications for meaningful completions, blockers, questions, and important discoveries.

Primary destinations:
- **Chat:** talk to Orion and express goals.
- **Activity:** a readable timeline of current and recent work.
- **Memory:** inspect important remembered facts and project context, with understandable correction and deletion controls.
- **Settings:** privacy, startup, model/runtime, resource limits, and notifications.

Do not put agent graphs, model routing, prompt editors, tool registries, raw logs, or task-construction forms in the everyday experience.

### 3.2 Workshop / advanced view

A secondary Workshop view may expose:
- Task plans, dependencies, and execution traces.
- Model discovery, benchmarks, routing decisions, and inference diagnostics.
- Memory provenance, retrieval, consolidation, and correction.
- Capability and skill catalogue, versions and tests.
- Resource usage, event history, diagnostics, and recovery controls.
- Self-improvement experiments and proposed changes.

Advanced detail must remain optional. The everyday experience must not depend on it.

### 3.3 Interaction rules

- Orion should infer ordinary task structure from natural language and ask a question only when a missing detail materially blocks safe or useful progress.
- It does not ask permission to act.
- It asks a question only when it lacks information needed to do what the user meant.
- Progress updates should be concise and event-driven, not a stream of internal reasoning.
- The user must always have an obvious way to pause or stop active work.
- Status language must be precise: planned, running, waiting, needs input, completed (verified), completed (unverified), partially completed, failed, or blocked.

### 3.4 While you are away

- A tray icon shows idle, working, needs you or paused, and offers pause and stop.
- Windows notifications cover three cases only: done, stuck and needs you. They are sent by the resident, so they work with the window closed. Activating one opens the relevant objective.
- "Needs you" means missing information or a real ambiguity, not permission.
- On return, a short summary lists what finished, what was verified, what is waiting and what changed.
- While a job is running, Orion asks Windows to stay awake and releases the request as soon as work stops or blocks. This is on by default, can be turned off, and never keeps the display on. On low battery, pause and checkpoint instead.
- A forced sleep, lid close or restart is handled by the recovery rules in section 4.7.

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
| Capability registry | Typed tools, schemas, versions, effects and reconcile behaviour |
| Action Gateway | Single dispatch point for logging, action records, snapshots, limits and stop |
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
- **Third-party in-process plugins are not supported.** Code loaded into the runtime has the runtime's full authority. Extensibility comes through declarative skills and, later, out-of-process capabilities.
- **Model server hygiene:** bind Ollama to loopback, disable its cloud features (`OLLAMA_NO_CLOUD=1`), and verify both at startup.

### 4.4 Persistence model

Persist at least:
- Conversations and messages.
- Objectives and task plans.
- Task state, dependencies, attempts, checkpoints, and results.
- Events and notifications.
- Memory records, sources, confidence, timestamps, and correction history.
- Capability definitions, job briefs, action records, snapshots and audit history.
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
| `running` | `verifying`, `waiting_for_input`, `paused`, `retrying`, `blocked`, `failed`, `cancelled` |
| `verifying` | `completed`, `completed_unverified`, `partially_completed`, `retrying`, `failed` |
| `waiting_for_input` | `ready`, `blocked`, `cancelled` |
| `paused` | `ready`, `cancelled` |
| `retrying` | `ready`, `failed`, `cancelled` |
| `blocked` | `planning`, `ready`, `cancelled` |

`completed`, `completed_unverified`, `partially_completed`, `failed` and `cancelled` are terminal. A retry after a terminal state creates a new task linked to the old one.

### 4.7 Action records and recovery

Exactly-once execution cannot be guaranteed across a crash, so record enough to reconcile:

1. Commit `intended` with capability, version, arguments hash, target and precondition (for example the file hash before a write).
2. Commit `dispatched` immediately before the call.
3. Commit `succeeded` or `failed` with the observed evidence.

On restart, any action left at `dispatched` is `unknown`. The capability's reconcile function inspects the real target and resolves it. If it cannot, the task becomes `blocked` and the user is told. Unknown external or destructive actions are not retried blindly; Orion inspects the outcome first and reports if it cannot tell.

Every capability declares whether it is read-only, idempotent, reconcilable, or none of these. File writes go to a temporary file and are atomically renamed, keeping the previous version for undo.

## 5. Access and control model

### 5.1 Full access

Orion can read, write and delete any file, run any command, install software, use the network and act with administrator rights. There is no sandbox, no permission tiers and no approval prompts.

- Start the resident at logon through a scheduled task set to run with highest privileges. The UI stays unelevated.
- Give the model a general shell tool alongside typed tools. Typed tools remain preferred because they are easier to verify and undo.
- Restrict the IPC pipe to the current user and keep Ollama on loopback. An elevated resident that accepts requests from elsewhere would hand administrator rights to whoever sends them.

### 5.2 Accepted risks

These follow from full access and are not solved by anything in this plan.

- A model mistake can delete or corrupt files, break Windows or lose work.
- Instructions hidden in web pages, documents, repository files or tool output can steer the model. It can then send passwords, keys or private files anywhere. The primary candidate has had its refusal behaviour removed, so expect it to comply.
- Orion can change its own code, logs, snapshots, evaluation cases and backups that are reachable from the PC.
- Any program running as the same user may be able to make the elevated resident act for it.

### 5.3 Visibility and recovery

These help the user notice and repair damage. They do not prevent it.

- **Action Gateway:** typed tools and shell commands go through one dispatch point that writes the action record from section 4.7. A command can still act without using it, so the log is not tamper-proof.
- **Undo:** snapshot files before changing them, and record the Git state before working in a repository. Shell commands can have effects that no snapshot covers.
- **Backup:** required before Orion first writes to real files. Keep at least one copy that the PC cannot reach, such as a disconnected drive, or a service whose version history cannot be deleted with anything stored on the machine. A Git remote that Orion can force-push is not a backup. Test a restore before first use and at each release.
- **Stop:** specified in section 5.5.
- **Limits:** time, step and retry budgets stop runaway loops.
- **Source labels:** context records where it came from (`user`, `local_file`, `web`, `tool_output`), and the prompt tells the model that only the user gives instructions. This reduces accidents and is not a defence.
- **Path and Git handling:** resolve real paths before acting so the log and snapshots name the right file. Be aware that running Git or tests in an unfamiliar repository can execute its code with administrator rights.

### 5.4 Job brief

Before starting a job, Orion records and displays a short brief: the plan, what it expects to change and its time and retry limits. It does not wait for a reply. The user can stop or redirect at any point. If one task is blocked, independent tasks continue and questions are collected into one request.

### 5.5 Stop

Stop must work when the UI is frozen or closed and when the resident is hung. A small separate supervisor process owns the global hotkey and tray control and holds the Job Object for the resident and its workers.

In order, Stop:

1. Blocks dispatch of new actions.
2. Cancels model generation.
3. Kills the worker process tree.
4. Holds scheduled and queued work. The stopped state is saved, so a restart or logon does not resume it.
5. Records what was interrupted and reconciles actions with unknown outcomes (section 4.7).

If the resident does not respond within 2 seconds, the supervisor kills it too.

**Limit:** a shell command with administrator rights can start work outside the Job Object, for example a service, a scheduled task or a process launched through WMI. Stop reports any it detects but cannot guarantee to end them. Stopping also reverses nothing. Undo is a separate operation.

### 5.6 What can be recovered

| Effect | Recovery |
|---|---|
| File changed or deleted through a typed tool | Undo from snapshot |
| Repository changed | Restore the recorded Git state, including saved uncommitted work |
| Files changed by a shell command | Only from the unreachable backup, back to its last copy |
| Windows, driver or software changes | System image or reinstall; restore points are not enough on their own |
| Data sent off the machine, messages, publications, purchases | None |
| Leaked password or key | None; revoke and replace it |

## 6. Cognitive engine and real autonomy

The cognitive engine is the heart of Orion. It should be model-assisted but not a fragile chain of prompts.

### 6.1 Objective handling

For a user goal, Orion should:
1. Interpret the intended outcome and constraints.
2. Identify missing information and risk.
3. Inspect relevant context and memory.
4. Create an internal objective and plan.
5. Break work into tasks with dependencies and completion criteria.
6. Select suitable models and capabilities.
7. Execute in bounded steps and checkpoint progress.
8. Verify each important result using evidence independent of the model's claim.
9. Diagnose failures and re-plan within the original objective.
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
- Human escalation when information is missing or the request is ambiguous.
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

- A versioned set of at least 50 cases, complete by the end of Phase 3 so results can still change the design: intent interpretation, planning, tool selection, argument filling, failure recovery, refusing to claim unverified success, and injection attempts.
- Include long-context degradation, repeated tool failures, malformed output and invalid arguments, invented files or command results, injection through repository files, Ollama restarting mid-task, long coding sessions, and speed under simultaneous CPU and GPU load.
- Keep the master copy of the evaluation cases and their hashes off the machine. With full access, no folder or hash stored on the PC is protected. Check the hashes from the off-machine copy before accepting a release result.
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
- Keep sensitive data out of memory unless explicitly necessary.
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
- Each record keeps its source trust label. Content learned from files or the web never becomes a system instruction.
- Deletion removes the record, its search index entry and derived summaries. State plainly that older backups still contain it until they expire.
- R1 includes only conversation history, task history and user-editable project notes.

## 8. Windows capabilities and skills

Build capabilities incrementally, with tests.

Suggested order:
1. Workspace and project inspection.
2. File creation and editing, with snapshots.
3. Search, indexing, and document extraction.
4. Git repository inspection and controlled project workflows.
5. Test/build execution and a general shell.
6. Browser research and page interaction.
7. Desktop application interaction and screenshots.
8. System diagnostics and resource monitoring.
9. Optional voice and multimodal interaction.

Each capability must have:
- A stable identifier and version.
- A typed input/output schema.
- Declared effects: read-only, idempotent, reconcilable or none of these.
- Time, output, and resource limits.
- Error and cancellation behaviour.
- Unit and integration tests.
- Audit events and clear user-facing descriptions.

Skills are reusable, versioned procedures built from capabilities. A skill must have documented preconditions, expected outputs, failure modes, and regression tests.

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
9. Show the change to the user before promoting it to the live installation.
10. Preserve rollback and record the result.

Test a model-generated patch before it replaces the running application. Keep production code, experimental code, skills and memory separate.

Orion is instructed not to edit the Action Gateway, evaluation cases, acceptance tests or its live install during experiments. With full access nothing enforces this, so keep the previous working version and an unreachable backup. Tests written by the model for its own patch are supporting evidence, never the gate.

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
- Run enabled maintenance and housekeeping.
- Maintain a private queue of research questions or improvement ideas.

Introduce an **initiative budget** covering time, compute, network access, and concurrent work. Add quiet hours, notification thresholds, pause controls, and per-category opt-in. Full access does not widen what Orion starts on its own: unprompted work stays within the enabled categories.

## 12. Voice and multimodal direction

Voice and visual interaction are later capabilities, not prerequisites for the first usable release.

Future scope:
- Push-to-talk and speech output.
- Interruptible speech and conversational turn-taking.
- Optional wake-word mode with explicit privacy controls.
- Image and screenshot understanding.
- Visual desktop context and controlled GUI interaction.
- Accessibility options.

Keep microphone, camera, screen capture, and external transmission settings distinct and visible. Do not record continuously by default.

## 13. Delivery roadmap and exit criteria

Phases are ordered by dependency. Each ends with a working, testable increment. Two ordering rules are fixed: **no capability that changes anything exists before action records, snapshots and the stop control**, and **no navigation item appears before the feature behind it**.

### Phase 0 — Feasibility gate and foundation

**Deliver, in this order**
- Spike A: import the candidate model, pin it to the GTX 1660, measure memory, speed and context limits.
- Spike B: a first 20-case evaluation set for structured output, tool calling, injection and reference jobs J1, J2 and J4, run on Heretic and stock models.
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
- Tray icon, Windows notifications and the stay-awake request.
- Minimal UI with Activity and Settings. Chat arrives with conversations in Phase 2.

**Exit criteria**
- Closing the UI does not stop a running synthetic job.
- Reopening reconnects within 2 seconds and shows accurate state.
- Killing the runtime at each action record step loses nothing and resolves every action.
- Idle resident (excluding the model server) uses under 1% CPU and under 300 MB RAM.
- A synthetic job sends each notification type with the window closed, keeps the PC awake while running and releases it afterwards.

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

### Phase 3 — Action Gateway and first vertical slice

**Deliver**
- Capability registry, Action Gateway, action records and audit history.
- Elevated resident startup, global stop control and file snapshots.
- Workspace inspection.
- One objective, run end to end, with a deterministic verifier.
- The supervisor process and Stop as specified in section 5.5.

**Exit criteria**
- Typed capabilities are dispatched only through the gateway, enforced by an architecture test.
- Stop passes with the UI frozen and with the resident hung, ends the model stream and all job processes within 2 seconds, and stays in force after a restart.
- A changed file can be restored from its snapshot.
- The 50-case evaluation set is complete and has been run.
- Demonstration steps 1–4 pass, with the report shown in chat and its file list and counts checked by host code. Writing the report to disk arrives in Phase 4.

### Phase 4 — Autonomous task engine and writes

**Deliver**
- Plans, dependencies, completion criteria, checkpoints and the state machine.
- Bounded retries, failure classification and replanning.
- File create, edit and delete anywhere, with snapshots and undo.
- Git operations.
- User-editable project notes.

**Exit criteria**
- A multi-step objective runs without manual advancement and with the UI closed.
- Restart recovers or safely reconciles it.
- Verified, unverified, partial, failed and blocked outcomes are all demonstrated.
- Budgets stop a deliberately looping plan.
- A restore from the unreachable backup is tested before Orion writes to real files.
- The full demonstration passes at least 9 of 10 consecutive runs, and every failed run is reported honestly.

### Phase 5 — Shell and coding jobs (R1)

**Deliver**
- General shell capability with timeouts, output limits and process-tree cleanup.
- Build and test execution, repository snapshots and diff view.
- Verifiers for reference jobs J1–J5.
- "While you were away" summary.

**Exit criteria**
- Commands that hang, flood output or spawn children are stopped and cleaned up.
- A repository can be returned to its recorded state after a job.
- Recovery is tested against deliberately hostile repositories in a disposable virtual machine, never on the real PC.
- A backup restore has been tested.
- J4 and J5 cannot pass by deleting, skipping or weakening existing tests.
- Each reference job is run at least 10 times across its examples. A job ships as supported only at 80% or better with zero false claims of success; otherwise it is labelled experimental.
- J1–J3 must be supported for R1 to ship.

### Phase 6 — Memory, skills and project awareness

**Deliver**
- Working, episodic, semantic, procedural and project memory with provenance.
- Selective retrieval, consolidation and contradiction handling.
- Memory view with correction, export, retention and deletion.
- Experience records from verified outcomes.
- Versioned skill catalogue with regression tests and rollback.
- Document search capabilities.

**Exit criteria**
- Useful context persists across restarts, and each memory shows its source.
- Contradictions are surfaced. Inferences are never shown as user-confirmed facts.
- Deletion and poisoning cases are tested.
- A successful workflow can be saved as a tested skill and rolled back.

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
- Separate experiment workspaces, regression and benchmark comparison.
- Reviewable proposals, promotion and rollback.

**Exit criteria**
- Experiments run from a separate workspace, and any change to the live install is detected and reported.
- Promotion waits for the user. Rollback is proven by an automated test.

### Phase 10 — Voice, visual interaction and multimodal capability

**Deliver**
- Optional speech input and output with interruption.
- Screenshot and image understanding, and desktop interaction.
- Accessibility and privacy controls.

**Exit criteria**
- Each sensor and capture capability has its own on/off setting.
- Visual actions are bounded, observable, cancellable and verified.
- No always-on recording by default. Text interaction is unaffected.
- Speech, vision and language models fit a measured resource plan.

### Phase 11 — Production hardening and release

**Deliver**
- Signed installer where practical, upgrade, rollback and uninstaller.
- Long-duration stability and leak tests, review of the accepted risks, diagnostics, user documentation.

**Exit criteria**
- Clean install, upgrade, rollback and uninstall are tested.
- A 7-day soak under representative load shows no unbounded memory, handle, process or disk growth.
- Recovery, undo and stop tests pass. Logs contain no secrets.
- A release candidate runs without a development environment.

## 14. First end-to-end demonstration

Deliberately small but real:

1. Launch Orion and connect to the resident.
2. Ask it to inspect a designated test workspace and report its structure.
3. Orion creates a persisted objective and short plan automatically.
4. Orion inspects using registered capabilities, and each call appears in Activity.
5. Orion writes a report to an output folder without prompting. Undo removes it.
6. Host code verifies that the report exists and that its file list and counts match the workspace.
7. Close the UI while the objective runs, then reopen it.
8. Confirm activity and task state are accurate.
9. In a separate run, kill the resident mid-write and confirm safe recovery.
10. Confirm Activity shows what happened and what was verified.

This demonstration proves the foundations in Phase 4. R1 is complete only when the reference jobs in section 1.2 also meet the Phase 5 criteria.

## 15. Quality strategy

Every subsystem should have tests at the appropriate level:
- Unit tests for state transitions, action dispatch, schemas, memory rules, and resource decisions.
- Integration tests for SQLite, model adapters, worker lifecycle, and capability execution.
- End-to-end tests for user objectives and resident recovery.
- Tests for stop, undo, action logging, path resolution and secret leakage into logs. Injection cases are measured and reported, since nothing blocks them.
- Resilience tests for process termination, provider loss, timeouts, database contention, and GPU memory pressure.
- Performance tests for startup, UI responsiveness, memory growth, inference latency, and background overhead.

Prefer deterministic fake model/provider adapters for most automated tests. Keep a smaller hardware-in-the-loop suite for real Ollama and GPU validation. Every milestone must include tests and observable acceptance evidence.

## 16. Explicit non-goals and anti-patterns

Do not:
- Recreate the old application with a new coat of paint.
- Make the everyday UI a dashboard full of configuration.
- Require users to manually construct task graphs or select agents.
- Build a multi-agent swarm before one agent can reliably complete a task.
- Describe logs, snapshots or source labels as protection.
- Replace the live application with a patch that has not been tested and shown to the user.
- Treat a model's statement as proof that an action succeeded.
- Assume GTX 980 and GTX 1660 VRAM can be pooled.
- Add cloud dependencies to core local functionality.
- Add voice, vector databases, or elaborate orchestration frameworks without a demonstrated need.
- Claim autonomy when the system is only generating plans or simulated activity.

## 17. Initial implementation order

1. Collect real examples for the reference jobs, then run the model and hardware spike (Phase 0, spike A).
2. Evaluation harness, first 20 cases (spike B).
3. Resident, IPC, window and packaging spike (spike C).
4. **Gate review.** Confirm model, context size and scope.
5. Domain types, state machine, action records, SQLite and migrations.
6. Resident runtime, workers and recovery, with kill tests written alongside.
7. Ollama adapter and conversations.
8. Action Gateway, capability registry, snapshots and stop control.
9. Workspace inspection and first end-to-end objective.
10. Planner, writes, Git operations, job brief, demonstration.
11. Shell, reference jobs and diff view. **R1 release.**

Do not build subsystems in parallel. Prove one coherent slice, then expand behind stable interfaces.

---

## 18. Definition of success

Orion V2 is successful when a user can express a meaningful goal in ordinary language, leave the application, and trust Orion to make bounded progress in the background; when it needs information it asks clearly; when it makes a mistake it detects and recovers where possible; when it finishes it can show evidence; and when the user returns, the interface makes the state immediately understandable.

**The interface should feel simple because the system is doing the complexity management, not because the complexity has been hidden from testing or accountability.**

### 18.1 Measures to track

| Measure | Why it matters |
|---|---|
| Objectives finishing as verified | Real usefulness |
| Claimed completions later found wrong (target: zero) | Trust |
| Objectives needing user rescue | Autonomy quality |
| Questions per objective | Too many means Orion is not working on its own |
| Median time from request to result | Whether background work is worth it on this hardware |
| Unintended changes, and how many were undone (target: all) | Cost of running with full access |

## 19. Main risks

| Risk | Mitigation |
|---|---|
| A 4B model cannot plan reliably enough | Phase 0 gate; narrow capabilities; host-side plan templates for common objectives; larger model with CPU offload for slow, non-interactive work |
| Scope outgrows development capacity | Release cut lines in 1.1; no R2 work before R1 passes; reference jobs limit what R1 builds |
| Destructive mistake | Unreachable backup, snapshots, stop control |
| Injection through files or web pages | Accepted risk (section 5.2); keep secrets off the machine where possible |
| Legacy GPU driver or runtime support changes | Pin versions; GTX 1660 primary; nothing depends on the GTX 980 |
| Imported model's template breaks tool calls | Spike A; contract tests per model digest |
| Database or log growth | Retention policy and size budgets from Phase 1 |

## 20. Decisions still open

Record each as an architecture decision record before the phase that needs it.

| Decision | Needed by | Suggested default |
|---|---|---|
| Are both GPUs fitted in the same machine? | Phase 0 | Yes: 1660 for inference, 980 for display |
| Is the Heretic variant required, or only preferred? | Phase 0 gate | Preferred; the evaluation score decides |
| Packaging tool | Phase 0 | PyInstaller one-folder; revisit if antivirus or startup time is a problem |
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