"""Explainable model routing from measured capability profiles (ROADMAP §10.2).

The router is pinned to one primary model unless a specialist's MEASURED
capability gain justifies its first-token latency penalty. Every decision
carries the numbers in its reason, and ``alternatives`` says why each other
candidate was not chosen. Nothing here guesses: profiles are measurements.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from orion.domain.models import ModelProfile, RoutingDecision


@dataclass(frozen=True)
class RoutingPolicy:
    primary_model: str
    gain_threshold: float = 0.10  # required correct-rate gain to switch
    max_latency_penalty_ms: float = 2000.0  # tolerated first-token penalty
    gain_per_100ms: float = 0.005  # ...or this efficiency


class ModelRouter:
    def __init__(self, profiles: Iterable[ModelProfile], policy: RoutingPolicy) -> None:
        self._profiles = list(profiles)
        self.policy = policy

    def route(self, task_kind: str) -> RoutingDecision:
        candidates = [p for p in self._profiles if p.task_kind == task_kind]
        primary = next((p for p in candidates if p.id == self.policy.primary_model), None)
        others = [p for p in candidates if p.id != self.policy.primary_model]

        if primary is None:
            if candidates:
                best = max(candidates, key=lambda p: (p.correct_capability_rate, -p.first_token_ms))
                return RoutingDecision(
                    task_kind=task_kind,
                    chosen_model=best.id,
                    reason=(
                        f"primary {self.policy.primary_model!r} has no measured profile for "
                        f"{task_kind}; best measured model: correct={best.correct_capability_rate:.2f} "
                        f"first_token={best.first_token_ms:.0f}ms"
                    ),
                    alternatives=[_describe(p) for p in candidates if p.id != best.id],
                )
            return RoutingDecision(
                task_kind=task_kind,
                chosen_model=self.policy.primary_model,
                reason="no measured profiles; using the configured primary",
                alternatives=[],
            )

        alternatives: list[str] = []
        best_gain = 0.0
        for specialist in sorted(
            others, key=lambda p: -(p.correct_capability_rate - primary.correct_capability_rate)
        ):
            gain = specialist.correct_capability_rate - primary.correct_capability_rate
            best_gain = max(best_gain, gain)
            latency = specialist.first_token_ms - primary.first_token_ms
            efficiency = (gain / max(latency, 1.0)) * 100
            justified = gain >= self.policy.gain_threshold and (
                latency <= self.policy.max_latency_penalty_ms
                or efficiency >= self.policy.gain_per_100ms
            )
            if justified:
                return RoutingDecision(
                    task_kind=task_kind,
                    chosen_model=specialist.id,
                    reason=(
                        f"specialist gain={gain:.2f} (correct {primary.correct_capability_rate:.2f}"
                        f"->{specialist.correct_capability_rate:.2f}) with first-token "
                        f"{latency:+.0f}ms justifies switching from {primary.id}"
                    ),
                    alternatives=[_describe(p) for p in candidates if p.id != specialist.id],
                )
            alternatives.append(
                f"{_describe(specialist)} rejected: gain={gain:.2f} "
                f"(threshold {self.policy.gain_threshold}), latency={latency:+.0f}ms"
            )

        return RoutingDecision(
            task_kind=task_kind,
            chosen_model=primary.id,
            reason=(
                f"primary {primary.id}: correct={primary.correct_capability_rate:.2f}, "
                f"first_token={primary.first_token_ms:.0f}ms, "
                f"tool_valid={primary.tool_call_valid_rate:.2f}; best specialist gain "
                f"{best_gain:.2f} does not justify switching"
            ),
            alternatives=alternatives,
        )


def _describe(profile: ModelProfile) -> str:
    return (
        f"{profile.id} (task={profile.task_kind or 'general'}, "
        f"correct={profile.correct_capability_rate:.2f}, "
        f"tool_valid={profile.tool_call_valid_rate:.2f}, "
        f"first_token={profile.first_token_ms:.0f}ms, "
        f"tok/s={profile.warm_tokens_per_sec:.1f})"
    )
