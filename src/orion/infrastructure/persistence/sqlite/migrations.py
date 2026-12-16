"""SQLite migrations — explicit, additive, versioned (ADR-006/028).

Migration 001: baseline schema — migration_versions, events (outbox),
objectives, tasks, plans, snapshots.
Migration 002: action_records table + audit indexes.
Migration 003: memory + verification tables.
Migration 004: project notes + event retention.
Migration 005: scheduled_jobs (durable scheduler queue).
Migration 006: action_records.job_id (link an action to its scheduled job).
Migration 007: conversations + messages (persistent chat history).
Migration 008: restore_drills (safety ladder L5 evidence before first write).
Migration 009: tasks.capability_id + tasks.args (task engine steps).
Migration 010: tasks.title (user-visible step name survives restart).
Migration 011: memories FTS5 index + triggers; skills (versioned, rollback).
Migration 012: documents (FTS5) + experiences (what past runs taught us).
Migration 013: model_profiles (measured capability) + routing_decisions.
Migration 014: proactive_initiatives (budget + dedup history, opt-in).

Migrations are additive only: never edit an applied migration; add a new
one. ``migrate`` applies pending migrations in order and records each in
``migration_versions`` in the same step.
"""

from __future__ import annotations

import sqlite3 as sqlite3_mod
from datetime import UTC, datetime
from pathlib import Path

_MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        """
        CREATE TABLE IF NOT EXISTS migration_versions (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            aggregate_type TEXT NOT NULL,
            aggregate_id TEXT NOT NULL,
            event_type TEXT NOT NULL,
            payload TEXT NOT NULL,
            source TEXT NOT NULL,
            correlation_id TEXT,
            causation_id TEXT,
            level TEXT NOT NULL,
            user_visible INTEGER NOT NULL DEFAULT 0,
            notification_kind TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_events_aggregate
            ON events(aggregate_type, aggregate_id);
        CREATE TABLE IF NOT EXISTS objectives (
            id TEXT PRIMARY KEY,
            intent_text TEXT NOT NULL,
            plan_ref TEXT,
            constraints TEXT,
            budgets TEXT,
            completion_criteria TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            aggregate_type TEXT NOT NULL,
            aggregate_id TEXT NOT NULL,
            state TEXT NOT NULL,
            verifier_id TEXT,
            verifier_locked INTEGER NOT NULL DEFAULT 0,
            depends_on TEXT,
            attempt INTEGER NOT NULL DEFAULT 0,
            checkpoint TEXT,
            result TEXT,
            supersedes TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_tasks_objective ON tasks(aggregate_id);
        CREATE INDEX IF NOT EXISTS idx_tasks_state ON tasks(state);
        CREATE TABLE IF NOT EXISTS plans (
            id TEXT PRIMARY KEY,
            objective_id TEXT NOT NULL,
            steps TEXT NOT NULL,
            verifier_binding TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS snapshots (
            id TEXT PRIMARY KEY,
            aggregate_id TEXT,
            snapshot_type TEXT,
            payload TEXT,
            created_at TEXT NOT NULL,
            expires_at TEXT
        );
        """,
    ),
    (
        2,
        """
        CREATE TABLE IF NOT EXISTS action_records (
            id TEXT PRIMARY KEY,
            task_id TEXT,
            capability_id TEXT NOT NULL,
            capability_version TEXT NOT NULL,
            args_hash TEXT NOT NULL,
            args_redacted TEXT,
            target TEXT,
            precondition TEXT,
            limits TEXT,
            status TEXT NOT NULL,
            exit_code INTEGER,
            hashes TEXT,
            counts TEXT,
            artifact_id TEXT,
            postcondition TEXT,
            snapshot_id TEXT,
            reconcile_method TEXT,
            reconciled_from TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_action_records_task ON action_records(task_id);
        CREATE INDEX IF NOT EXISTS idx_action_records_status ON action_records(status);
        """,
    ),
    (
        3,
        """
        CREATE TABLE IF NOT EXISTS memories (
            id TEXT PRIMARY KEY,
            kind TEXT NOT NULL,
            content TEXT NOT NULL,
            source TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 1.0,
            scope TEXT,
            created_at TEXT NOT NULL,
            last_confirmed_at TEXT,
            contradiction_ids TEXT,
            suppression_level TEXT DEFAULT 'none'
        );
        CREATE TABLE IF NOT EXISTS verification_results (
            id TEXT PRIMARY KEY,
            task_id TEXT NOT NULL,
            verifier_id TEXT NOT NULL,
            passed INTEGER NOT NULL,
            level TEXT NOT NULL,
            claims TEXT,
            evidence TEXT,
            verified_at TEXT NOT NULL
        );
        """,
    ),
    (
        4,
        """
        CREATE TABLE IF NOT EXISTS project_notes (
            id TEXT PRIMARY KEY,
            objective_id TEXT,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            author TEXT DEFAULT 'user'
        );
        CREATE TABLE IF NOT EXISTS event_retention (
            days INTEGER PRIMARY KEY,
            max_rows INTEGER NOT NULL DEFAULT 100000,
            applied_at TEXT NOT NULL
        );
        """,
    ),
    (
        5,
        """
        CREATE TABLE IF NOT EXISTS scheduled_jobs (
            id TEXT PRIMARY KEY,
            job_type TEXT NOT NULL,
            run_at REAL NOT NULL,
            priority INTEGER NOT NULL DEFAULT 5,
            payload TEXT,
            status TEXT NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_scheduled_jobs_due
            ON scheduled_jobs(status, run_at, priority);
        """,
    ),
    (
        6,
        """
        ALTER TABLE action_records ADD COLUMN job_id TEXT;
        CREATE INDEX IF NOT EXISTS idx_action_records_job ON action_records(job_id);
        """,
    ),
    (
        7,
        """
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL DEFAULT '',
            model_id TEXT,
            archived INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'user',
            tokens INTEGER,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, created_at, id);
        """,
    ),
    (
        8,
        """
        CREATE TABLE IF NOT EXISTS restore_drills (
            id TEXT PRIMARY KEY,
            backup_path TEXT NOT NULL,
            backup_sha256 TEXT NOT NULL,
            schema_version INTEGER NOT NULL,
            passed INTEGER NOT NULL,
            detail TEXT,
            recorded_at TEXT NOT NULL
        );
        """,
    ),
    (
        9,
        """
        ALTER TABLE tasks ADD COLUMN capability_id TEXT;
        ALTER TABLE tasks ADD COLUMN args TEXT;
        CREATE INDEX IF NOT EXISTS idx_tasks_objective_state ON tasks(aggregate_id, state);
        """,
    ),
    (
        10,
        """
        ALTER TABLE tasks ADD COLUMN title TEXT;
        """,
    ),
    (
        11,
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(
            content,
            content='memories',
            content_rowid='rowid',
            tokenize='unicode61'
        );
        CREATE TRIGGER IF NOT EXISTS memories_ai AFTER INSERT ON memories BEGIN
            INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        CREATE TRIGGER IF NOT EXISTS memories_ad AFTER DELETE ON memories BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
        END;
        CREATE TRIGGER IF NOT EXISTS memories_au AFTER UPDATE ON memories BEGIN
            INSERT INTO memories_fts(memories_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
            INSERT INTO memories_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        CREATE TABLE IF NOT EXISTS skills (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            version INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TEXT NOT NULL,
            note TEXT,
            UNIQUE(name, version)
        );
        CREATE INDEX IF NOT EXISTS idx_skills_name ON skills(name, version);
        """,
    ),
    (
        12,
        """
        CREATE TABLE IF NOT EXISTS documents (
            id TEXT PRIMARY KEY,
            path TEXT NOT NULL UNIQUE,
            title TEXT,
            content TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            indexed_at TEXT NOT NULL
        );
        CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
            content,
            content='documents',
            content_rowid='rowid',
            tokenize='unicode61'
        );
        CREATE TRIGGER IF NOT EXISTS documents_ai AFTER INSERT ON documents BEGIN
            INSERT INTO documents_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        CREATE TRIGGER IF NOT EXISTS documents_ad AFTER DELETE ON documents BEGIN
            INSERT INTO documents_fts(documents_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
        END;
        CREATE TRIGGER IF NOT EXISTS documents_au AFTER UPDATE ON documents BEGIN
            INSERT INTO documents_fts(documents_fts, rowid, content)
            VALUES ('delete', old.rowid, old.content);
            INSERT INTO documents_fts(rowid, content) VALUES (new.rowid, new.content);
        END;
        CREATE TABLE IF NOT EXISTS experiences (
            id TEXT PRIMARY KEY,
            summary TEXT NOT NULL,
            outcome TEXT NOT NULL,
            task_id TEXT,
            details TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_experiences_created ON experiences(created_at);
        """,
    ),
    (
        13,
        """
        CREATE TABLE IF NOT EXISTS model_profiles (
            model_id TEXT NOT NULL,
            task_kind TEXT NOT NULL DEFAULT '',
            digest TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT 'ollama',
            num_ctx INTEGER NOT NULL DEFAULT 8192,
            warm_tokens_per_sec REAL NOT NULL DEFAULT 0,
            first_token_ms REAL NOT NULL DEFAULT 0,
            peak_vram_mb INTEGER NOT NULL DEFAULT 0,
            cold_start_s REAL NOT NULL DEFAULT 0,
            tool_call_valid_rate REAL NOT NULL DEFAULT 0,
            correct_capability_rate REAL NOT NULL DEFAULT 0,
            measured_at TEXT NOT NULL,
            PRIMARY KEY (model_id, task_kind)
        );
        CREATE TABLE IF NOT EXISTS routing_decisions (
            id TEXT PRIMARY KEY,
            task_kind TEXT NOT NULL,
            chosen_model TEXT NOT NULL,
            reason TEXT NOT NULL,
            alternatives TEXT,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_routing_decisions_kind
            ON routing_decisions(task_kind, created_at);
        """,
    ),
    (
        14,
        """
        CREATE TABLE IF NOT EXISTS proactive_initiatives (
            id TEXT PRIMARY KEY,
            category TEXT NOT NULL,
            subject TEXT NOT NULL,
            title TEXT NOT NULL,
            fingerprint TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_proactive_created
            ON proactive_initiatives(created_at);
        CREATE INDEX IF NOT EXISTS idx_proactive_fingerprint
            ON proactive_initiatives(fingerprint, created_at);
        """,
    ),
]


def latest_version(db_path: Path) -> int:
    """Return current migration version; 0 means empty."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3_mod.connect(str(db_path))
    try:
        row = conn.execute("SELECT MAX(version) FROM migration_versions").fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    except sqlite3_mod.OperationalError:
        return 0
    finally:
        conn.close()


def migrate(db_path: Path, target_version: int | None = None) -> int:
    """Apply migrations up to target (or latest). Returns new version."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3_mod.connect(str(db_path))
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        current = latest_version(db_path)
        target = target_version if target_version is not None else max(v for v, _ in _MIGRATIONS)

        applied = current
        for version, sql in _MIGRATIONS:
            if version <= current or version > target:
                continue
            conn.executescript(sql)
            conn.execute(
                "INSERT OR IGNORE INTO migration_versions(version, applied_at) VALUES (?, ?)",
                (version, datetime.now(UTC).isoformat()),
            )
            conn.commit()
            applied = version
        return applied
    finally:
        conn.close()


def has_migration_table(db_path: Path) -> bool:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3_mod.connect(str(db_path))
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='migration_versions'"
        ).fetchone()
        return row is not None
    finally:
        conn.close()


def get_schema_version(db_path: Path) -> int:
    if not has_migration_table(db_path):
        return 0
    return latest_version(db_path)
