"""Evaluator — separate pass that may only yield completed_unverified (§6.4)."""

from __future__ import annotations

from orion.domain.models import Claim, VerificationContext, VerificationResult
from orion.shared.enums import VerificationLevel


class ModelReviewEvaluator:
    """Model-reviewed evidence. NEVER produces `completed` — only unverified."""

    id = "model_review"
    level = VerificationLevel.MODEL_REVIEWED

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        # Host runs a separate evaluation pass; result stays unverified.
        return VerificationResult(
            passed=False,
            claims=(Claim(source="host", text="model review only; no host check ran"),),
            evidence={"evaluator": self.id},
            level=self.level,
        )
