"""Eval test suite on data/muletrace.rl (TDD test 14, design §13)."""

from __future__ import annotations

import pytest

from muletrace.config import DATA_DIR, get_settings
from muletrace.eval.run import RESULTS_PATH, format_markdown_table, run_eval
from muletrace.graph.embed import E5Embedder
from muletrace.graph.store import Store

pytestmark = pytest.mark.eval


def test_eval_thresholds(demo_store: Store) -> None:
    """Run all 25 gold questions across vector, hybrid, graph and verify GraphRAG gain."""
    settings = get_settings()
    cfg = settings.section("embedding")
    k = int(settings.section("retrieval").get("k", 8))
    embedder = E5Embedder(
        model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
        query_prefix=str(cfg.get("query_prefix", "query: ")),
        passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
    )
    payload = run_eval(
        demo_store,
        embedder,
        questions_path=DATA_DIR / "eval" / "questions.yaml",
        results_path=RESULTS_PATH,
        k=k,
    )
    assert RESULTS_PATH.exists()
    assert payload["total_questions"] == 25

    summary = {row["retriever"]: row for row in payload["summary"]}
    vec_recall = float(summary["vector"]["context_recall"])
    hyb_recall = float(summary["hybrid"]["context_recall"])
    grp_recall = float(summary["graph"]["context_recall"])

    print("\n" + format_markdown_table(payload))
    assert hyb_recall >= vec_recall - 0.05
    assert grp_recall >= vec_recall + 0.25, (
        f"Expected GraphRAG recall ({grp_recall:.3f}) >= vector ({vec_recall:.3f}) + 0.25"
    )
