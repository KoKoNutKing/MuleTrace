"""Agent tools (design §9): plain functions returning compact JSON-able dicts.

They are tested directly as Python functions. agent.py wraps them with Strands' @tool.
Keep this module free of any strands import so it works without the `llm` extra.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any

from muletrace.config import get_settings
from muletrace.graph.embed import E5Embedder, Embedder
from muletrace.graph.store import Store
from muletrace.rag.detectors import DETECTORS, run_detectors
from muletrace.rag.retrievers import (
    expand_knowledge,
    expand_network,
    search_chunks,
    trace_funds,
)

_CACHED_EMBEDDER: E5Embedder | None = None


def _get_embedder(embedder: Embedder | None) -> Embedder:
    global _CACHED_EMBEDDER
    if embedder is not None:
        return embedder
    if _CACHED_EMBEDDER is None:
        cfg = get_settings().section("embedding")
        _CACHED_EMBEDDER = E5Embedder(
            model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
            query_prefix=str(cfg.get("query_prefix", "query: ")),
            passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
        )
    return _CACHED_EMBEDDER


def _open_or_reuse(store: Store | None) -> tuple[Store, bool]:
    if store is not None:
        return store, False
    return Store(get_settings().store_path, read_only=True), True


def _json_safe(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    return value


def search_chunks_tool(
    text: str,
    k: int = 5,
    typology: str | None = None,
    *,
    store: Store | None = None,
    embedder: Embedder | None = None,
) -> dict[str, Any]:
    clamped_k = max(1, min(int(k), 50))
    s, owned = _open_or_reuse(store)
    try:
        emb = _get_embedder(embedder)
        evs = search_chunks(s, emb, text, k=clamped_k, typology=typology)
        return {
            "count": len(evs),
            "chunks": [
                {
                    "id": e.id,
                    "article": e.meta.get("article", ""),
                    "score": round(e.score, 4),
                    "snippet": e.content[:280],
                }
                for e in evs
            ],
        }
    finally:
        if owned:
            s.close()


def expand_knowledge_tool(chunk_ids: list[str], *, store: Store | None = None) -> dict[str, Any]:
    s, owned = _open_or_reuse(store)
    try:
        res = expand_knowledge(s, chunk_ids)
        return dict(res)
    finally:
        if owned:
            s.close()


def run_detectors_tool(
    detector_names: list[str],
    account_ids: list[str],
    window_h: int = 3,
    *,
    store: Store | None = None,
) -> dict[str, Any]:
    valid_names = [n for n in detector_names if n in DETECTORS]
    unknown = [n for n in detector_names if n not in DETECTORS]
    clamped_w = max(1, min(int(window_h), 720))
    s, owned = _open_or_reuse(store)
    try:
        results = run_detectors(s, valid_names, account_ids, window_h=clamped_w)
        return {
            "fired": [r.name for r in results if r.fired],
            "unknown_detectors": unknown,
            "findings": [
                {
                    "detector": r.name,
                    "fired": r.fired,
                    "evidence": [
                        {"id": e.id, "kind": e.kind, "content": e.content} for e in r.evidence[:5]
                    ],
                }
                for r in results
            ],
        }
    finally:
        if owned:
            s.close()


def trace_funds_tool(
    victim_id: str,
    scam_ts: str | None = None,
    max_hops: int = 5,
    *,
    store: Store | None = None,
) -> dict[str, Any]:
    parsed_ts = datetime.fromisoformat(scam_ts) if scam_ts else None
    clamped_hops = max(1, min(int(max_hops), 5))
    s, owned = _open_or_reuse(store)
    try:
        paths = trace_funds(s, victim_id, scam_ts=parsed_ts, max_hops=clamped_hops)
        return {
            "count": len(paths),
            "paths": [
                {"id": p.id, "accounts": p.meta.get("accounts", []), "content": p.content}
                for p in paths[:10]
            ],
        }
    finally:
        if owned:
            s.close()


def expand_network_tool(
    account_ids: list[str],
    depth: int = 1,
    *,
    store: Store | None = None,
) -> dict[str, Any]:
    s, owned = _open_or_reuse(store)
    try:
        links = expand_network(s, account_ids, depth=depth)
        return {
            "count": len(links),
            "links": [
                {"id": lk.id, "accounts": lk.meta.get("accounts", []), "content": lk.content}
                for lk in links[:10]
            ],
        }
    finally:
        if owned:
            s.close()


def run_cypher_tool(
    cypher: str,
    params: Mapping[str, Any] | None = None,
    *,
    store: Store | None = None,
) -> dict[str, Any]:
    """Read-only Cypher query guarded by Store.query / assert_read_only."""
    s, owned = _open_or_reuse(store)
    try:
        rows = s.query(cypher, params)
        return {"count": len(rows), "rows": [_json_safe(r) for r in rows[:50]]}
    finally:
        if owned:
            s.close()
