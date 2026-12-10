"""Unit & property tests for retrieval, RRF fusion, graph expansion, and packing (M4)."""

from __future__ import annotations

import itertools

from hypothesis import given, settings
from hypothesis import strategies as st

from muletrace.graph.embed import FakeEmbedder
from muletrace.graph.store import Store
from muletrace.models import Evidence
from muletrace.rag.analyzer import analyze
from muletrace.rag.context import assign_codes, build_pack, estimate_tokens, rrf
from muletrace.rag.pipeline import retrieve
from muletrace.rag.retrievers import (
    GraphRetriever,
    HybridRetriever,
    VectorRetriever,
    expand_knowledge,
    expand_network,
    reverse_lookup,
    search_chunks,
    trace_funds,
)


def _ev(
    eid: str, kind: str = "chunk", text: str = "sample text", source: str = "vector"
) -> Evidence:
    return Evidence(id=eid, kind=kind, content=text, source=source)  # type: ignore[arg-type]


# --- Test 5: test_rrf_fusion + Hypothesis properties ---


def test_rrf_fusion() -> None:
    a, b, c = _ev("c1"), _ev("c2"), _ev("c3")
    ranked = {
        "vector": [a, b],
        "fulltext": [b, c],
    }
    fused = rrf(ranked, weights={"vector": 1.0, "fulltext": 1.0}, k=60)
    # b is in both sources (rank 2 + rank 1) -> highest score
    assert fused[0].id == "c2"
    assert fused[0].score > fused[1].score
    assert {e.id for e in fused} == {"c1", "c2", "c3"}

    # Weighting shifts ranking when weights differ strongly
    weighted = rrf(ranked, weights={"vector": 3.0, "fulltext": 0.5}, k=60)
    assert weighted[0].id in {"c1", "c2"}
    assert weighted[-1].id == "c3"


_ID_STRATEGY = st.sampled_from(["e1", "e2", "e3", "e4", "e5", "e6", "e7", "e8"])


@settings(max_examples=40, deadline=None)
@given(
    ids_a=st.lists(_ID_STRATEGY, min_size=0, max_size=6, unique=True),
    ids_b=st.lists(_ID_STRATEGY, min_size=0, max_size=6, unique=True),
    ids_c=st.lists(_ID_STRATEGY, min_size=0, max_size=6, unique=True),
)
def test_rrf_is_order_independent_of_sources(
    ids_a: list[str], ids_b: list[str], ids_c: list[str]
) -> None:
    sources = [
        ("vector", [_ev(i, source="vector") for i in ids_a]),
        ("fulltext", [_ev(i, source="fulltext") for i in ids_b]),
        ("graph", [_ev(i, source="graph") for i in ids_c]),
    ]
    weights = {"vector": 0.8, "fulltext": 0.9, "graph": 1.1}
    baseline = [e.id for e in rrf(dict(sources), weights=weights, k=60)]
    for perm in itertools.permutations(sources):
        result = [e.id for e in rrf(dict(perm), weights=weights, k=60)]
        assert result == baseline


@settings(max_examples=40)
@given(
    base_ids=st.lists(
        st.text(alphabet="abcdefgh", min_size=1, max_size=3), min_size=2, max_size=6, unique=True
    )
)
def test_rrf_more_sources_never_reduces_score(base_ids: list[str]) -> None:
    target = base_ids[-1]
    ev_list = [_ev(i, source="vector") for i in base_ids]
    one_source = {e.id: e.score for e in rrf({"vector": ev_list}, k=60)}
    two_sources = {
        e.id: e.score
        for e in rrf({"vector": ev_list, "fulltext": [_ev(target, source="fulltext")]}, k=60)
    }
    assert two_sources[target] > one_source[target]


# --- Test 6: test_expand_knowledge_reaches_detectors ---


def test_expand_knowledge_reaches_detectors(tiny_kg: Store) -> None:
    chunk_rows = tiny_kg.query(
        "MATCH (c:Chunk)-[:DEFINES]->(:RedFlag {code: 'RF-STRUCT'}) RETURN c.id AS id"
    )
    assert chunk_rows
    chunk_ids = [chunk_rows[0]["id"]]

    expanded = expand_knowledge(tiny_kg, chunk_ids)
    assert "RF-STRUCT" in expanded["flags"]
    assert "structuring" in expanded["detectors"]
    assert "structuring" in expanded["typologies"]
    assert isinstance(expanded["neighbours"], list)
    assert len(expanded["neighbours"]) >= 1


# --- Test 8: test_reverse_lookup_cites_law ---


def test_reverse_lookup_cites_law(tiny_kg: Store) -> None:
    evidence = reverse_lookup(tiny_kg, ["structuring"])
    assert len(evidence) >= 1
    assert all(ev.kind == "chunk" for ev in evidence)
    assert all(ev.source == "graph" for ev in evidence)
    # Must reach chunks defining RF-STRUCT (including the law chunk with Điều 27)
    articles = [str(ev.meta.get("article") or "") for ev in evidence]
    assert any("Điều 27" in a or "RF-STRUCT" in a for a in articles)
    assert any(ev.meta.get("flag") == "RF-STRUCT" for ev in evidence)


# --- Test 9: test_context_pack_budget_and_ids + Hypothesis property ---


def test_context_pack_budget_and_ids() -> None:
    items = [
        _ev("chunk-1", kind="chunk", text="word " * 120, source="vector"),
        _ev("stat:structuring:ACC-1", kind="stat", text="stat " * 60, source="detector"),
        _ev("path:pass:ACC-1->ACC-2", kind="path", text="path " * 60, source="detector"),
        _ev("chunk-2", kind="chunk", text="long " * 500, source="fulltext"),
        _ev("chunk-3", kind="chunk", text="short text", source="graph"),
    ]
    pack = build_pack(items, token_budget=400)
    assert sum(estimate_tokens(e) for e in pack) <= 400
    assert "chunk-1" in [e.id for e in pack]
    assert "chunk-2" not in [e.id for e in pack]  # too large for remaining budget

    codes = assign_codes(pack)
    assert len(codes) == len(pack)
    assert len(set(codes.keys())) == len(pack)
    assert "C1" in codes
    assert "S1" in codes
    assert "P1" in codes
    assert codes["C1"].kind == "chunk"
    assert codes["S1"].kind == "stat"
    assert codes["P1"].kind == "path"


@settings(max_examples=40)
@given(
    lengths=st.lists(st.integers(min_value=1, max_value=200), min_size=0, max_size=12),
    budget=st.integers(min_value=10, max_value=500),
)
def test_build_pack_never_exceeds_budget(lengths: list[int], budget: int) -> None:
    items = [
        _ev(f"e-{i}", kind=("chunk", "path", "stat")[i % 3], text="tok " * n)
        for i, n in enumerate(lengths)
    ]
    pack = build_pack(items, token_budget=budget)
    assert sum(estimate_tokens(e) for e in pack) <= budget
    codes = assign_codes(pack)
    assert len(codes) == len(pack)


# --- Test 10: test_graph_retriever_beats_vector_on_mixed ---


def test_graph_retriever_beats_vector_on_mixed(
    tiny_graph: tuple[Store, dict[str, list[str]]], fake_embedder: FakeEmbedder
) -> None:
    store, planted = tiny_graph
    target = planted["structuring"][0]
    question = f"Does account {target} show signs of money laundering, and under which rule?"

    vec_ev, vec_trace = VectorRetriever(store, fake_embedder).retrieve(question, k=8)
    hyb_ev, hyb_trace = HybridRetriever(store, fake_embedder).retrieve(question, k=8)
    grp_ev, grp_trace = GraphRetriever(store, fake_embedder).retrieve(question, k=8)

    # Vector & hybrid only ever return chunks — zero transaction stats/paths about target
    assert all(e.kind == "chunk" for e in vec_ev)
    assert all(e.kind == "chunk" for e in hyb_ev)
    assert not any(target in str(e.meta.get("accounts", [])) or target in e.content for e in vec_ev)

    # GraphRetriever returns BOTH fired detector evidence for target AND legal/red-flag chunks
    grp_accounts = {
        acc
        for e in grp_ev
        for acc in (e.meta.get("accounts") if isinstance(e.meta.get("accounts"), list) else [])
    }
    grp_flags = {str(e.meta.get("red_flag") or e.meta.get("flag") or "") for e in grp_ev}
    assert target in grp_accounts
    assert "RF-STRUCT" in grp_flags
    assert any(e.kind == "chunk" for e in grp_ev)
    assert any(e.kind in {"stat", "path"} for e in grp_ev)

    # Trace steps exist for inspector
    step_names = [t.step for t in grp_trace]
    assert "analyze" in step_names
    assert "seed" in step_names
    assert "expand_knowledge" in step_names
    assert "detectors" in step_names
    assert "reverse" in step_names
    assert "fuse" in step_names
    assert len(vec_trace) >= 1
    assert len(hyb_trace) >= 1


def test_search_chunks_typology_prefilter_and_pipeline_retrieve(
    tiny_graph: tuple[Store, dict[str, list[str]]], fake_embedder: FakeEmbedder
) -> None:
    store, planted = tiny_graph
    struct_only = search_chunks(
        store, fake_embedder, "money laundering signs", k=5, typology="structuring"
    )
    assert len(struct_only) >= 1
    # Every chunk returned must belong to structuring typology
    allowed_ids = {
        r["id"]
        for r in store.query(
            "MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: 'structuring'}) RETURN c.id AS id"
        )
    }
    assert all(ev.id in allowed_ids for ev in struct_only)

    # Victim tracing & network expansion
    victim_paths = trace_funds(store, "V-01")
    assert len(victim_paths) >= 1
    assert all(ev.kind == "path" for ev in victim_paths)

    shared_target = planted["shared_device"][0]
    net = expand_network(store, [shared_target])
    assert len(net) >= 1
    assert all(ev.kind == "stat" for ev in net)

    # pipeline.retrieve delegates properly with injected store & embedder
    ev_list, trace = retrieve(
        f"Check {planted['structuring'][0]} under AML rules",
        retriever="graph",
        k=8,
        store=store,
        embedder=fake_embedder,
    )
    assert len(ev_list) >= 1
    assert len(trace) >= 4


def test_analyzer_extracts_entities_and_intent() -> None:
    a_mixed = analyze(
        "Does account ACC-STRUCT-01 show signs of money laundering, and under which rule?"
    )
    assert "ACC-STRUCT-01" in a_mixed.accounts
    assert a_mixed.intent == "mixed"

    a_data = analyze("Where did victim V-03's money go?")
    assert "V-03" in a_data.victims
    assert a_data.intent == "data"

    a_know = analyze("Điều 27 quy định những dấu hiệu đáng ngờ nào trong lĩnh vực ngân hàng?")
    assert a_know.accounts == []
    assert a_know.victims == []
    assert a_know.intent == "knowledge"

    a_global_mixed = analyze("What is structuring, and does anyone in the data do it?")
    assert a_global_mixed.intent == "mixed"
