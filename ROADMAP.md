# Orion V2: Product and Engineering Roadmap

> **Product name:** Orion  
> **Repository:** `ManicPanic82/orion_V2`  
> **Document status:** Baseline roadmap  
> **Platform:** Windows-first, local-first  
> **Primary model target:** Qwen3.5:4B Heretic through Ollama  
> **Initial hardware target:** GTX 980 4 GB, with GTX 1660 6 GB available as an additional compute device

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
- Status language must be precise: planned, running, waiting, approval required, completed, verified, partially completed, failed, or blocked.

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

### 4.3 Persistence model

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

### 4.4 Task lifecycle

Use an explicit, persisted state machine. A practical initial lifecycle is:

`proposed → accepted → planning → ready → running → verifying → completed`

Alternative states include `waiting_for_approval`, `waiting_for_input`, `paused`, `retrying`, `blocked`, `failed`, and `cancelled`.

Every side-effecting operation should have a durable action record, an idempotency strategy where possible, a bounded timeout, and a verifiable outcome. Recovery must reconcile uncertain operations before retrying them.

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

## 8. Windows capabilities and skills

Build capabilities incrementally, with tests and explicit scopes.

Suggested order:
1. Read-only workspace and project inspection.
2. Safe file creation and editing in designated workspaces.
3. Search, indexing, and document extraction.
4. Git repository inspection and controlled project workflows.
5. Test/build execution through constrained workers.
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

## 10. Model and hardware strategy

### 10.1 Known target hardware

| Device | VRAM | Intended role |
|---|---:|---|
| NVIDIA GTX 980 | 4 GB | Primary small-model target |
| NVIDIA GTX 1660 | 6 GB | Additional inference/compute when useful |
| System | 32 GB RAM, i7-6700K | Runtime, orchestration, storage, CPU work |

The GPUs have separate VRAM pools. Their capacities must not be treated as one combined memory space. Multi-GPU model splitting is not assumed.

### 10.2 Inference architecture

- Use Ollama as the initial provider through a provider-neutral adapter.
- Start with Qwen3.5:4B Heretic on the GTX 980, but validate the actual quantisation, context size, backend compatibility, and memory use on the installed runtime.
- Make the GTX 1660 available as an alternate or additional device when the runtime and task justify it.
- Do not assume both cards can host the same model concurrently or that multi-GPU inference will improve performance.
- Benchmark cold start, warm tokens/second, prompt processing, context memory, peak VRAM, CPU load, and stability.
- Route based on measured capability and current availability, not GPU names alone.
- Avoid loading multiple large models by default. Prefer one resident model and controlled model switching.
- Keep model selection configurable and independent from application logic.
- Handle model absence, OOM, timeout, device loss, and provider restart gracefully.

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

The phases below are ordered by dependency. Each phase should end with a working, testable increment. Avoid building a large collection of disconnected modules before proving the end-to-end experience.

### Phase 0 — Product foundation and architecture

**Deliver**
- Repository conventions, architecture decision records, and development documentation.
- Python/PySide6 Windows application skeleton and packaging strategy.
- Typed domain models and internal interfaces.
- Configuration, structured logging, error handling, and diagnostics.
- SQLite database, schema migrations, backup/restore foundation.
- Automated formatting, linting, type checks, and tests in CI.
- Minimal, polished UI shell with Chat, Activity, Memory, and Settings navigation.

**Exit criteria**
- A clean checkout can be installed and launched using documented steps.
- UI and runtime boundaries are explicit.
- Database migrations work from an empty database and upgrade a previous schema.
- CI runs reliably and the baseline test suite passes.
- No fake controls or nonfunctional navigation are presented as completed features.

### Phase 1 — Resident runtime

**Deliver**
- Separate resident process and UI-to-runtime communication.
- Reliable startup, shutdown, single-instance handling, health checks, and pause/resume.
- Durable event queue and scheduler.
- Worker lifecycle, timeouts, cancellation, and crash reporting.
- Startup recovery for persisted work.
- Windows startup integration as an optional user-controlled setting.

**Exit criteria**
- Closing the UI does not stop a running task.
- Reopening the UI reconnects to the resident and displays accurate state.
- A forced runtime restart does not lose persisted tasks or corrupt the database.
- Pause, stop, and shutdown have tested and predictable behaviour.

### Phase 2 — Local intelligence

**Deliver**
- Ollama adapter and provider-neutral model interface.
- Model discovery, health checks, streaming, cancellation, and bounded timeouts.
- Persistent conversations and context assembly.
- Model configuration and initial benchmark/diagnostic screen in Workshop.
- Resource-aware model loading and recovery.

**Exit criteria**
- Qwen3.5:4B Heretic can complete real conversations through the application on the target setup, subject to validated runtime compatibility.
- Streaming, cancellation, provider failure, and restart are tested.
- Conversation history persists and is restored accurately.
- The app remains usable when inference is unavailable.

### Phase 3 — Autonomous task engine

**Deliver**
- Objective interpretation and internal task creation.
- Structured plans, dependencies, priorities, and completion criteria.
- Durable task state machine and checkpoints.
- Capability selection through a registry.
- Verification, bounded retries, failure diagnosis, and replanning.
- Human escalation for missing information or approval.

**Exit criteria**
- A multi-step objective can run without the user manually advancing each step.
- The task continues while the UI is closed.
- A runtime restart recovers or safely reconciles the objective.
- Orion can demonstrate verified completion, partial completion, failure, and blocked states honestly.
- Retry and resource budgets prevent runaway execution.

### Phase 4 — Permission Gateway and initial capabilities

**Deliver**
- Host-enforced policy engine and approval workflow.
- Capability schemas, risk classification, scoped grants, and audit records.
- Read-only workspace inspection.
- Safe file creation/editing in a designated workspace.
- Controlled Git inspection and test execution.
- Worker isolation, timeouts, and cancellation.

**Exit criteria**
- Model-generated text cannot invoke a capability outside the gateway.
- Denied and approval-required actions are enforced by host code.
- Approvals are action- and scope-bound.
- Capability calls are auditable and their results independently checked.
- Destructive and elevated actions remain denied by default.

### Phase 5 — Memory and experience

**Deliver**
- Working, episodic, semantic, procedural, and project memory.
- Provenance-aware retrieval and context selection.
- Consolidation and contradiction handling.
- Memory correction, export, retention, and deletion.
- Experience records from verified task outcomes.

**Exit criteria**
- Useful context persists across conversations and restarts.
- Retrieved memories show provenance and can be corrected.
- Contradictions are surfaced rather than silently resolved.
- Unverified inferences are not presented as user-confirmed facts.
- Memory operations have tests for privacy and deletion behaviour.

### Phase 6 — Skills and project awareness

**Deliver**
- Versioned skill catalogue with declared permissions.
- Skill authoring, validation, regression tests, and rollback.
- Repository/project context and progress tracking.
- Search and document capabilities.
- Controlled build/test workflows.

**Exit criteria**
- A successful workflow can be saved as a tested reusable skill.
- Skill permissions cannot exceed the invoking user's policy.
- A failed skill version can be rolled back.
- Project context remains linked to source evidence and current state.

### Phase 7 — Adaptive models and resource intelligence

**Deliver**
- Benchmark suite for both GPUs and selected models.
- Model capability profiles and task-to-model routing.
- VRAM-aware loading, unloading, and device selection.
- Resource budgets, scheduling, and graceful degradation.
- Optional specialist roles such as planner, coder, researcher, and evaluator.

**Exit criteria**
- Routing decisions are explainable and based on measured performance.
- Device loss or memory pressure does not crash the resident.
- No assumption of pooled VRAM exists.
- Specialist roles demonstrate measurable value before becoming permanent complexity.

### Phase 8 — Proactive intelligence

**Deliver**
- Opt-in monitors, schedules, and event-driven objectives.
- Initiative budgets and quiet hours.
- Project monitoring and useful notifications.
- Resumption of interrupted work.
- User-visible controls for proactive categories.

**Exit criteria**
- Proactive actions are limited by explicit policies and budgets.
- No unexpected external side effects occur.
- The user can pause all proactive work immediately.
- Notifications are meaningful and not noisy.

### Phase 9 — Self-improvement laboratory

**Deliver**
- Isolated experiment workspaces and branch-based code changes.
- Test generation, regression checks, profiling, and benchmark comparisons.
- Skill improvement workflow.
- Reviewable change proposals, approval, promotion, and rollback.

**Exit criteria**
- Experiments cannot silently modify the live runtime.
- Promotion requires the configured approval.
- Changes have reproducible tests and a recorded baseline comparison.
- Rollback is demonstrated in an automated test.

### Phase 10 — Voice, visual interaction, and multimodal capability

**Deliver**
- Optional speech input/output and interruption.
- Screenshot and image understanding.
- Permissioned desktop interaction.
- Accessibility and privacy controls.

**Exit criteria**
- Each sensor and capture capability has a separate permission.
- Visual actions are bounded, observable, cancellable, and verified.
- Voice is optional and does not compromise text interaction.
- No always-on recording is enabled by default.

### Phase 11 — Production hardening and release

**Deliver**
- Windows installer, upgrade, rollback, and uninstaller.
- Long-duration stability and resource leak tests.
- Security and permission-boundary audit.
- Database backup/restore and data export.
- Crash recovery and diagnostics.
- User documentation and troubleshooting guides.

**Exit criteria**
- Clean install, upgrade, rollback, and uninstall are tested.
- Long-running resident operation is stable under representative workloads.
- Critical permission and recovery tests pass.
- Logs and diagnostics do not leak secrets.
- A release candidate can be installed and used without a development environment.

## 14. First end-to-end demonstration

The first meaningful product demonstration should be deliberately small but real:

1. Launch Orion and connect to the resident runtime.
2. Ask Orion to inspect a designated test workspace and report its structure.
3. Orion creates a persisted objective and a short plan automatically.
4. Orion uses only registered, read-only capabilities to inspect the workspace.
5. Orion creates a concise report in an approved output folder only if that write permission is granted.
6. Orion verifies the report exists and contains the expected information.
7. Close the UI while the objective is running, then reopen it.
8. Confirm that activity and task state are accurate.
9. Restart the resident during a separate test and confirm safe recovery.
10. Confirm the Activity view shows what happened and what was verified.

This vertical slice proves the UI, resident, model, task engine, capability boundary, persistence, and verification work together.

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

After this roadmap is accepted as the project baseline, implementation should proceed in this order:

1. Repository and architecture documentation.
2. Minimal runnable PySide6 shell with the intended simple visual design.
3. Resident runtime process and UI connection.
4. SQLite persistence, migrations, and durable event/task records.
5. Ollama adapter with streaming and cancellation.
6. First end-to-end objective using a safe read-only capability.
7. Permission Gateway and controlled file capability.
8. Recovery, verification, and resilience tests.
9. Memory and experience.
10. Broader capabilities, skills, adaptive routing, proactivity, and self-improvement.

Do not start by implementing every planned subsystem in parallel. Prove a coherent vertical slice, then expand behind stable interfaces.

---

## 18. Definition of success

Orion V2 is successful when a user can express a meaningful goal in ordinary language, leave the application, and trust Orion to make bounded progress in the background; when it needs authority or information it asks clearly; when it makes a mistake it detects and recovers where possible; when it finishes it can show evidence; and when the user returns, the interface makes the state immediately understandable.

**The interface should feel simple because the system is doing the complexity management, not because the complexity has been hidden from testing, permissions, or accountability.**
