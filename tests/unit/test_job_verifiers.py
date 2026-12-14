"""J1-J5 verifier mapping: host checks only, never model prose."""

from __future__ import annotations

from pathlib import Path

import pytest

from orion.domain.models import VerificationContext
from orion.verifiers.base import default_registry
from orion.verifiers.jobs import (
    EvidenceCitationVerifier,
    NoWeakenedTestsVerifier,
    SmallFixVerifier,
    SymbolExistsVerifier,
    TestOutcomeVerifier,
    find_weakened_tests,
    mutate_source,
)

pytestmark = pytest.mark.unit


def _ctx(root: Path, **metadata: object) -> VerificationContext:
    return VerificationContext(workspace_path=str(root), metadata=dict(metadata))


def test_j1_symbol_exists(tmp_path: Path):
    (tmp_path / "mod.py").write_text("def save():\n    pass\n", encoding="utf-8")
    ok = SymbolExistsVerifier().verify(
        _ctx(tmp_path, citations=[{"path": "mod.py", "symbol": "def save"}])
    )
    assert ok.passed is True

    missing = SymbolExistsVerifier().verify(
        _ctx(tmp_path, citations=[{"path": "mod.py", "symbol": "def load"}])
    )
    assert missing.passed is False
    assert missing.evidence["citations"][0]["exists"] is False

    assert SymbolExistsVerifier().verify(_ctx(tmp_path, citations=[])).passed is False


def test_j2_evidence_citation_confirmed_vs_suspected(tmp_path: Path):
    (tmp_path / "mod.py").write_text("line one\nsave() here\nline three\n", encoding="utf-8")
    good = EvidenceCitationVerifier().verify(
        _ctx(tmp_path, citations=[{"path": "mod.py", "line": 2, "snippet": "save() here"}])
    )
    assert good.passed is True
    assert good.evidence["confirmed"]

    bad = EvidenceCitationVerifier().verify(
        _ctx(tmp_path, citations=[{"path": "mod.py", "line": 1, "snippet": "save() here"}])
    )
    assert bad.passed is False
    assert bad.evidence["suspected"]
    assert "suspected" in bad.claims[0].text


def test_j3_exit_code_must_agree_with_junit():
    exit_code = {"exit_code": 0, "junit": {"failures": 0, "errors": 0, "tests": 5}}
    ok = TestOutcomeVerifier().verify(_ctx(Path("."), **exit_code))
    assert ok.passed is True

    inconsistent = TestOutcomeVerifier().verify(
        _ctx(Path("."), exit_code=0, junit={"failures": 2, "errors": 0, "tests": 5})
    )
    assert inconsistent.passed is False

    lying_claim = TestOutcomeVerifier().verify(
        _ctx(
            Path("."),
            exit_code=1,
            junit={"failures": 1, "errors": 0, "tests": 5},
            claimed={"exit_code": 0, "passed": True},
        )
    )
    assert lying_claim.passed is False


def test_j4_weakened_tests_are_detected():
    before = {
        "tests/test_a.py": (
            "def test_one():\n    assert 1 == 1\n\ndef test_two():\n    assert 2 == 2\n"
        )
    }
    assert find_weakened_tests(before, before) == []

    deleted = {"tests/test_a.py": "def test_one():\n    assert 1 == 1\n"}
    assert any("removed tests" in p for p in find_weakened_tests(before, deleted))

    skipped = {
        "tests/test_a.py": before["tests/test_a.py"].replace(
            "def test_two():", "def test_two():\n    import pytest; pytest.skip('later')"
        )
    }
    assert any("added skip" in p for p in find_weakened_tests(before, skipped))

    fewer_asserts = {
        "tests/test_a.py": "def test_one():\n    assert 1 == 1\n\ndef test_two():\n    pass\n"
    }
    assert any("fewer assertions" in p for p in find_weakened_tests(before, fewer_asserts))

    removed_file = find_weakened_tests(before, {})
    assert any("deleted" in p for p in removed_file)


def test_j4_conjunction():
    before = {"tests/test_a.py": "def test_one():\n    assert 1\n"}
    after = before
    ok = SmallFixVerifier().verify(
        _ctx(
            Path("."),
            target_passed=True,
            regression_passed=True,
            diff_ready=True,
            before=before,
            after=after,
        )
    )
    assert ok.passed is True
    not_ready = SmallFixVerifier().verify(
        _ctx(
            Path("."),
            target_passed=True,
            regression_passed=True,
            diff_ready=False,
            before=before,
            after=after,
        )
    )
    assert not_ready.passed is False


def test_no_weakened_tests_requires_before_evidence():
    result = NoWeakenedTestsVerifier().verify(_ctx(Path("."), before={}, after={}))
    assert result.passed is False


def test_mutation_is_deterministic():
    mutated, description = mutate_source("return x == 1\n")
    assert mutated == "return x != 1\n"
    assert "==" in description
    with pytest.raises(ValueError, match="no mutatable pattern"):
        mutate_source("print('nothing to mutate')\n")


def test_verifier_registry_maps_every_job():
    registry = default_registry()
    for verifier_id in (
        "symbol_exists",
        "evidence_citation",
        "test_outcome",
        "no_weakened_tests",
        "small_fix",
        "mutation_check",
    ):
        assert verifier_id in registry
