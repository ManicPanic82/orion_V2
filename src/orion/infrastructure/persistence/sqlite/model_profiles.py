"""Model profile + routing-decision persistence (Phase 7).

Profiles are measured facts with provenance (when they were measured);
decisions are recorded so every routing choice can be explained later.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from orion.domain.models import ModelProfile, RoutingDecision
from orion.infrastructure.persistence.sqlite.connection import connect_wal, transaction
from orion.shared.ids import new_id

_COLUMNS = (
    "model_id, task_kind, digest, provider, num_ctx, warm_tokens_per_sec, "
    "first_token_ms, peak_vram_mb, cold_start_s, tool_call_valid_rate, "
    "correct_capability_rate, measured_at"
)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ModelProfileStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def upsert(self, profile: ModelProfile) -> ModelProfile:
        measured = profile.measured_at or _now_iso()
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                f"""
                INSERT OR REPLACE INTO model_profiles ({_COLUMNS})
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.id,
                    profile.task_kind,
                    profile.digest,
                    profile.provider,
                    profile.num_ctx,
                    profile.warm_tokens_per_sec,
                    profile.first_token_ms,
                    profile.peak_vram_mb,
                    profile.cold_start_s,
                    profile.tool_call_valid_rate,
                    profile.correct_capability_rate,
                    measured,
                ),
            )
        profile.measured_at = measured
        return profile

    def get(self, model_id: str, task_kind: str = "") -> ModelProfile | None:
        with connect_wal(self.db_path) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM model_profiles WHERE model_id = ? AND task_kind = ?",
                (model_id, task_kind),
            ).fetchone()
        return _row_to_profile(row) if row else None

    def list_profiles(self, task_kind: str | None = None) -> list[ModelProfile]:
        query = f"SELECT {_COLUMNS} FROM model_profiles"
        params: tuple[str, ...] = ()
        if task_kind is not None:
            query += " WHERE task_kind = ?"
            params = (task_kind,)
        query += " ORDER BY model_id, task_kind"
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_profile(row) for row in rows]

    def record_decision(self, decision: RoutingDecision) -> str:
        decision_id = new_id("route_")
        with connect_wal(self.db_path) as conn, transaction(conn):
            conn.execute(
                """
                INSERT INTO routing_decisions
                (id, task_kind, chosen_model, reason, alternatives, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    decision_id,
                    decision.task_kind,
                    decision.chosen_model,
                    decision.reason,
                    json.dumps(decision.alternatives),
                    _now_iso(),
                ),
            )
        return decision_id

    def recent_decisions(self, limit: int = 20) -> list[RoutingDecision]:
        with connect_wal(self.db_path) as conn:
            rows = conn.execute(
                """
                SELECT task_kind, chosen_model, reason, alternatives
                FROM routing_decisions ORDER BY rowid DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [
            RoutingDecision(
                task_kind=str(row[0]),
                chosen_model=str(row[1]),
                reason=str(row[2]),
                alternatives=json.loads(row[3]) if row[3] else [],
            )
            for row in rows
        ]


def profile_to_dict(profile: ModelProfile) -> dict[str, object]:
    return asdict(profile)


def _row_to_profile(row: tuple) -> ModelProfile:  # type: ignore[type-arg]
    return ModelProfile(
        id=str(row[0]),
        task_kind=str(row[1]),
        digest=str(row[2]),
        provider=str(row[3]),
        num_ctx=int(row[4]),
        warm_tokens_per_sec=float(row[5]),
        first_token_ms=float(row[6]),
        peak_vram_mb=int(row[7]),
        cold_start_s=float(row[8]),
        tool_call_valid_rate=float(row[9]),
        correct_capability_rate=float(row[10]),
        measured_at=str(row[11]),
    )
