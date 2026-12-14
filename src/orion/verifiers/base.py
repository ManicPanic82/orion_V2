"""Verifier base — host-side checks (ROADMAP §6.4).

Verification levels:
- DETERMINISTIC / USER_CONFIRMED → may produce `completed`
- MODEL_REVIEWED → `completed_unverified` only
- NONE → never a completion
"""

from __future__ import annotations

from typing import Protocol

from orion.domain.models import VerificationContext, VerificationResult
from orion.shared.enums import VerificationLevel


class Verifier(Protocol):
    id: str
    level: VerificationLevel

    def verify(self, ctx: VerificationContext) -> VerificationResult: ...


class FileListCountsVerifier:
    """Host verifies report file list + counts against real workspace."""

    id = "file_list_counts"
    level = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        from pathlib import Path

        from orion.domain.models import Claim

        root = Path(ctx.workspace_path)
        expected = ctx.metadata.get("expected_files", [])
        # The report was produced under the step's max_depth; verify at the
        # same depth so a bounded inspection is not compared against the full tree.
        max_depth = ctx.metadata.get("max_depth")
        actual: list[str] = []
        if root.exists():
            for p in root.rglob("*"):
                rel = p.relative_to(root)
                if max_depth is not None and len(rel.parts) > int(max_depth):
                    continue
                if p.is_file() and ".git" not in p.parts and "__pycache__" not in p.parts:
                    actual.append(str(rel))
            actual.sort()

        files_ok = sorted(expected) == actual
        claims = [
            Claim(source="host", text=f"workspace file count is {len(actual)}"),
        ]
        return VerificationResult(
            passed=files_ok,
            claims=tuple(claims),
            evidence={
                "expected_count": len(expected),
                "actual_count": len(actual),
                "expected": sorted(expected),
                "actual": actual,
            },
            level=self.level,
        )


def default_registry() -> dict[str, object]:
    from orion.verifiers.jobs import (
        EvidenceCitationVerifier,
        MutationCheckVerifier,
        NoWeakenedTestsVerifier,
        SmallFixVerifier,
        SymbolExistsVerifier,
        TestOutcomeVerifier,
    )

    return {
        FileListCountsVerifier.id: FileListCountsVerifier(),
        SymbolExistsVerifier.id: SymbolExistsVerifier(),
        EvidenceCitationVerifier.id: EvidenceCitationVerifier(),
        TestOutcomeVerifier.id: TestOutcomeVerifier(),
        NoWeakenedTestsVerifier.id: NoWeakenedTestsVerifier(),
        SmallFixVerifier.id: SmallFixVerifier(),
        MutationCheckVerifier.id: MutationCheckVerifier(),
    }
