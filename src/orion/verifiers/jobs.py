"""J1-J5 coding-job verifiers (Phase 5).

J1 symbol_exists      every cited file/symbol exists (deterministic);
                      relevance is model-reviewed => unverified at best.
J2 evidence_citation  each finding's path/line contains its quoted snippet;
                      confirmed vs suspected is explicit.
J3 test_outcome       exit code agrees with the parsed JUnit XML and any
                      claim agrees with the real run.
J4 small_fix          target passes AND no regression AND no weakened tests
                      AND a diff is ready.
J5 mutation_check     the tests fail when the covered behaviour is
                      deliberately broken in a DISPOSABLE COPY.

All are host-side and deterministic; none trusts model prose.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from orion.domain.models import Claim, VerificationContext, VerificationResult
from orion.shared.enums import VerificationLevel


def _resolve(root: str, path: str) -> Path:
    candidate = Path(path)
    return candidate if candidate.is_absolute() else Path(root) / candidate


# ── J1 ────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class SymbolExistsVerifier:
    id: str = "symbol_exists"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        citations = ctx.metadata.get("citations") or []
        checks: list[dict[str, Any]] = []
        for citation in citations:
            path = _resolve(ctx.workspace_path, str(citation.get("path", "")))
            symbol = str(citation.get("symbol", ""))
            exists = (
                path.is_file()
                and bool(symbol)
                and symbol in path.read_text(encoding="utf-8", errors="replace")
            )
            checks.append({"path": str(path), "symbol": symbol, "exists": exists})
        passed = bool(checks) and all(c["exists"] for c in checks)
        return VerificationResult(
            passed=passed,
            claims=(
                Claim(
                    source="host",
                    text=f"{sum(c['exists'] for c in checks)}/{len(checks)} cited symbols exist",
                ),
            ),
            evidence={"citations": checks},
            level=self.level,
        )


# ── J2 ────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class EvidenceCitationVerifier:
    id: str = "evidence_citation"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        citations = ctx.metadata.get("citations") or []
        confirmed: list[dict[str, Any]] = []
        suspected: list[dict[str, Any]] = []
        for citation in citations:
            path = _resolve(ctx.workspace_path, str(citation.get("path", "")))
            line = int(citation.get("line", 0) or 0)
            snippet = str(citation.get("snippet", "")).strip()
            ok = False
            if path.is_file() and line > 0 and snippet:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                ok = line <= len(lines) and snippet in lines[line - 1]
            entry = {
                "path": str(path),
                "line": line,
                "snippet": snippet,
                "status": "confirmed" if ok else "suspected",
            }
            (confirmed if ok else suspected).append(entry)
        passed = bool(confirmed) and not suspected
        return VerificationResult(
            passed=passed,
            claims=(
                Claim(
                    source="host",
                    text=f"{len(confirmed)} confirmed, {len(suspected)} suspected",
                ),
            ),
            evidence={"confirmed": confirmed, "suspected": suspected},
            level=self.level,
        )


# ── J3 ────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class TestOutcomeVerifier:
    __test__ = False  # not a pytest test class despite the name

    id: str = "test_outcome"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        junit = ctx.metadata.get("junit") or {}
        exit_code = ctx.metadata.get("exit_code")
        claimed = ctx.metadata.get("claimed") or {}
        failures = int(junit.get("failures", 0)) + int(junit.get("errors", 0))
        consistent = exit_code is not None and ((exit_code == 0) == (failures == 0))
        claim_ok = True
        if claimed:
            if "exit_code" in claimed:
                claim_ok = claim_ok and claimed["exit_code"] == exit_code
            if "passed" in claimed:
                claim_ok = claim_ok and bool(claimed["passed"]) == (failures == 0)
        passed = bool(junit) and consistent and claim_ok
        return VerificationResult(
            passed=passed,
            claims=(
                Claim(
                    source="host",
                    text=(f"exit_code={exit_code} failures={failures} claim_agrees={claim_ok}"),
                ),
            ),
            evidence={
                "junit": junit,
                "exit_code": exit_code,
                "claimed": claimed,
                "consistent": consistent,
            },
            level=self.level,
        )


# ── J4 ────────────────────────────────────────────────────────────────
def find_weakened_tests(before: dict[str, str], after: dict[str, str]) -> list[str]:
    """Detect deleted tests, added skips, or fewer assertions in test files."""
    problems: list[str] = []
    for path, old in sorted(before.items()):
        new = after.get(path)
        if new is None:
            problems.append(f"{path}: test file deleted")
            continue
        removed = set(re.findall(r"def (test_\w+)", old)) - set(re.findall(r"def (test_\w+)", new))
        if removed:
            problems.append(f"{path}: removed tests {sorted(removed)}")
        if new.count("assert ") < old.count("assert "):
            problems.append(
                f"{path}: fewer assertions ({old.count('assert ')} -> {new.count('assert ')})"
            )
        old_asserts = {line.strip() for line in old.splitlines() if "assert " in line}
        new_asserts = {line.strip() for line in new.splitlines() if "assert " in line}
        changed = old_asserts - new_asserts
        if changed:
            problems.append(f"{path}: changed/removed assertions {sorted(changed)[:3]}")
        if new.count("skip") > old.count("skip"):
            problems.append(f"{path}: added skip")
        if new.count("xfail") > old.count("xfail"):
            problems.append(f"{path}: added xfail")
    return problems


@dataclass(frozen=True)
class NoWeakenedTestsVerifier:
    id: str = "no_weakened_tests"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        before = ctx.metadata.get("before") or {}
        after = ctx.metadata.get("after") or {}
        problems = find_weakened_tests(before, after)
        passed = bool(before) and not problems
        return VerificationResult(
            passed=passed,
            claims=(Claim(source="host", text=f"{len(problems)} weakened-test findings"),),
            evidence={"problems": problems, "files_checked": sorted(before)},
            level=self.level,
        )


@dataclass(frozen=True)
class SmallFixVerifier:
    id: str = "small_fix"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        target_passed = bool(ctx.metadata.get("target_passed"))
        regression_passed = bool(ctx.metadata.get("regression_passed"))
        diff_ready = bool(ctx.metadata.get("diff_ready"))
        weakened = find_weakened_tests(
            ctx.metadata.get("before") or {}, ctx.metadata.get("after") or {}
        )
        passed = target_passed and regression_passed and diff_ready and not weakened
        return VerificationResult(
            passed=passed,
            claims=(
                Claim(
                    source="host",
                    text=(
                        f"target={target_passed} regression={regression_passed} "
                        f"diff_ready={diff_ready} weakened={len(weakened)}"
                    ),
                ),
            ),
            evidence={"weakened_tests": weakened},
            level=self.level,
        )


# ── J5 ────────────────────────────────────────────────────────────────
def mutate_source(text: str) -> tuple[str, str]:
    """Apply one deterministic mutation; returns (mutated, description)."""
    patterns = [
        (r"return True\b", "return False", "return True -> False"),
        (r"return False\b", "return True", "return False -> True"),
        (r"==", "!=", "== -> !="),
        (r"!=", "==", "!= -> =="),
        (r"\+ 1\b", "+ 2", "+1 -> +2"),
    ]
    for pattern, replacement, description in patterns:
        mutated, count = re.subn(pattern, replacement, text, count=1)
        if count:
            return mutated, description
    raise ValueError("no mutatable pattern found in target")


@dataclass(frozen=True)
class MutationCheckVerifier:
    id: str = "mutation_check"
    level: VerificationLevel = VerificationLevel.DETERMINISTIC

    def verify(self, ctx: VerificationContext) -> VerificationResult:
        from orion.infrastructure.workers.shell import run_captured

        workspace = Path(ctx.workspace_path)
        target_rel = str(ctx.metadata["target_file"])
        test_command = str(ctx.metadata.get("test_command") or "python -m pytest -q")
        timeout_s = float(ctx.metadata.get("timeout_s", 300))
        with tempfile.TemporaryDirectory(prefix="orion-mutation-") as tmp:
            copy = Path(tmp) / "copy"
            shutil.copytree(
                workspace,
                copy,
                ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"),
            )
            target = copy / target_rel
            mutated, description = mutate_source(target.read_text(encoding="utf-8"))
            target.write_text(mutated, encoding="utf-8")
            run = run_captured(test_command, cwd=copy, timeout_s=timeout_s)
        detected = run["exit_code"] != 0
        return VerificationResult(
            passed=detected,
            claims=(
                Claim(
                    source="host",
                    text=(
                        f"mutation {description!r} "
                        f"{'detected' if detected else 'NOT detected'} by the tests "
                        "(disposable copy)"
                    ),
                ),
            ),
            evidence={
                "mutation": description,
                "exit_code": run["exit_code"],
                "workspace": str(workspace),
            },
            level=self.level,
        )
