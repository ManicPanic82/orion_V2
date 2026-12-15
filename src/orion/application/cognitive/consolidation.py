"""Consolidation - is a new memory a duplicate of, or a contradiction to, an old one?

The consolidator is a protocol so a model-backed implementation can replace the
heuristic later. The heuristic is deterministic (normalised equality, opposite
negation, different numeric value) and is the tested default; embeddings are
only justified on demonstrated failure (ADR-018).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_NEGATIONS = frozenset(
    {
        "not",
        "no",
        "never",
        "none",
        "cannot",
        "without",
        "isn",
        "doesn",
        "don",
        "didn",
        "wasn",
        "weren",
        "hasn",
        "haven",
        "couldn",
        "wouldn",
        "shouldn",
        "ain",
    }
)

# Removed from both sides before comparing: they carry tense, not meaning.
_AUXILIARIES = frozenset(
    {
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "has",
        "have",
        "had",
        "can",
        "could",
        "will",
        "would",
        "should",
        "may",
        "might",
        "must",
    }
)


@dataclass(frozen=True)
class Verdict:
    relation: str  # duplicate | contradiction | unrelated
    reason: str = ""


class Consolidator(Protocol):
    def compare(self, new_content: str, existing_content: str) -> Verdict: ...


def _stem(token: str) -> str:
    """Very light normalisation so 'uses' and 'use' compare equal."""
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9_]+", text.lower())


class HeuristicConsolidator:
    def compare(self, new_content: str, existing_content: str) -> Verdict:
        new_raw = _tokens(new_content)
        old_raw = _tokens(existing_content)
        if not new_raw or not old_raw:
            return Verdict("unrelated")
        new = [_stem(token) for token in new_raw]
        old = [_stem(token) for token in old_raw]
        if new == old:
            return Verdict("duplicate", "identical statement")

        # Negation is detected on the raw words, comparison on the stems.
        new_negated = any(token in _NEGATIONS for token in new_raw)
        old_negated = any(token in _NEGATIONS for token in old_raw)
        new_core = [
            _stem(token)
            for token in new_raw
            if token not in _NEGATIONS and token not in _AUXILIARIES
        ]
        old_core = [
            _stem(token)
            for token in old_raw
            if token not in _NEGATIONS and token not in _AUXILIARIES
        ]
        if new_core == old_core and new_negated != old_negated:
            return Verdict("contradiction", "same statement with opposite negation")

        new_numbers = [token for token in new if token.isdigit()]
        old_numbers = [token for token in old if token.isdigit()]
        new_words = [token for token in new if not token.isdigit()]
        old_words = [token for token in old if not token.isdigit()]
        if new_words == old_words and new_numbers and old_numbers and new_numbers != old_numbers:
            return Verdict(
                "contradiction",
                f"same statement with different values {new_numbers} vs {old_numbers}",
            )
        return Verdict("unrelated")
