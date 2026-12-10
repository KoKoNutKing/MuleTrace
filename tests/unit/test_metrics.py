"""Unit tests for eval metrics (M7)."""

from __future__ import annotations

from muletrace.eval.metrics import (
    citation_precision,
    context_recall,
    evidence_precision_at_k,
    extract_retrieved_ids,
    precision_at_k,
)
from muletrace.models import Evidence


def test_context_recall_and_precision() -> None:
    assert context_recall(["a", "b"], []) == 1.0
    assert context_recall(["a", "c"], ["a", "b"]) == 0.5
    assert precision_at_k(["a", "b", "c", "d"], ["a", "c"], k=2) == 0.5
    assert precision_at_k([], ["a"], k=5) == 0.0
    assert citation_precision(["C1", "C2"], ["C1"]) == 0.5
    assert citation_precision([], []) == 1.0


def test_extract_retrieved_ids_and_evidence_precision() -> None:
    evs = [
        Evidence(
            id="red-flags:RF-STRUCT",
            kind="chunk",
            content="structuring",
            source="vector",
            meta={"flags": ["RF-STRUCT"]},
        ),
        Evidence(
            id="stat:structuring:ACC-STRUCT-01",
            kind="stat",
            content="4 transfers",
            source="detector",
            meta={"red_flag": "RF-STRUCT", "accounts": ["ACC-STRUCT-01"]},
        ),
    ]
    ids = extract_retrieved_ids(evs)
    assert {"red-flags:RF-STRUCT", "RF-STRUCT", "ACC-STRUCT-01"} <= ids
    p = evidence_precision_at_k(
        evs,
        gold_chunks=["red-flags:RF-STRUCT"],
        gold_accounts=["ACC-STRUCT-01"],
        gold_flags=["RF-STRUCT"],
        k=2,
    )
    assert p == 1.0
