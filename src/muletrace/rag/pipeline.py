"""Public API: ask() and retrieve() (design §8). Both return a trace for the inspector.

ask: analyze -> seed -> expand_knowledge -> detectors -> reverse lookup -> fuse/pack
     -> generate -> check citations -> write Finding
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from muletrace.config import DATA_DIR, get_settings
from muletrace.graph.embed import E5Embedder, Embedder
from muletrace.graph.store import Store
from muletrace.models import Answer, Evidence, RetrieverName, TraceStep
from muletrace.rag.citations import check
from muletrace.rag.context import assign_codes, build_pack
from muletrace.rag.generate import build_prompt, generate, template_answer
from muletrace.rag.memory import write_finding
from muletrace.rag.retrievers import (
    GraphRetriever,
    HybridRetriever,
    Retriever,
    VectorRetriever,
)

_DEFAULT_EMBEDDER: E5Embedder | None = None
_CACHE_PATH: Path = DATA_DIR / "cache" / "answers.json"


def _get_default_embedder() -> E5Embedder:
    global _DEFAULT_EMBEDDER
    if _DEFAULT_EMBEDDER is None:
        cfg = get_settings().section("embedding")
        _DEFAULT_EMBEDDER = E5Embedder(
            model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
            query_prefix=str(cfg.get("query_prefix", "query: ")),
            passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
        )
    return _DEFAULT_EMBEDDER


def make_retriever(name: RetrieverName, store: Store, embedder: Embedder) -> Retriever:
    if name == "vector":
        return VectorRetriever(store, embedder)
    if name == "hybrid":
        return HybridRetriever(store, embedder)
    if name == "graph":
        return GraphRetriever(store, embedder)
    raise ValueError(f"unknown retriever: {name}")


def _lookup_cached_answer(question: str, retriever: RetrieverName) -> dict[str, Any] | None:
    if not _CACHE_PATH.exists():
        return None
    try:
        data = json.loads(_CACHE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    entry = data.get(question)
    if isinstance(entry, dict) and entry.get("retriever", "graph") == retriever:
        return entry
    return None


def retrieve(
    question: str,
    retriever: RetrieverName = "graph",
    k: int = 8,
    *,
    store: Store | None = None,
    embedder: Embedder | None = None,
) -> tuple[list[Evidence], list[TraceStep]]:
    emb = embedder if embedder is not None else _get_default_embedder()
    if store is not None:
        return make_retriever(retriever, store, emb).retrieve(question, k=k)
    with Store(get_settings().store_path, read_only=True) as opened:
        return make_retriever(retriever, opened, emb).retrieve(question, k=k)


def ask(
    question: str,
    retriever: RetrieverName = "graph",
    use_llm: bool = True,
    agentic: bool = False,
    *,
    store: Store | None = None,
    embedder: Embedder | None = None,
    write_back: bool = False,
    llm_fn: Callable[[str], str] | None = None,
) -> Answer:
    settings = get_settings()
    ret_cfg = settings.section("retrieval")
    k = int(ret_cfg.get("k", 8))
    token_budget = int(ret_cfg.get("token_budget", 3000))
    emb = embedder if embedder is not None else _get_default_embedder()

    owned_store: Store | None = None
    active_store = store
    if active_store is None:
        owned_store = Store(settings.store_path, read_only=not write_back)
        active_store = owned_store

    try:
        evidence, trace = make_retriever(retriever, active_store, emb).retrieve(question, k=k)
        pack = build_pack(evidence, token_budget=token_budget)
        codes = assign_codes(pack)

        t_gen = time.perf_counter()
        provider = settings.provider if use_llm else "none"
        cached = False
        if llm_fn is not None:
            raw_text = generate(question, codes, provider="custom", llm_fn=llm_fn)
            used_provider = "custom"
        elif not use_llm:
            raw_text = template_answer(question, codes)
            used_provider = "none"
        elif provider == "none":
            cached_entry = _lookup_cached_answer(question, retriever)
            if cached_entry and isinstance(cached_entry.get("text"), str):
                raw_text = str(cached_entry["text"])
                used_provider = str(cached_entry.get("provider", "cached"))
                cached = True
            else:
                raw_text = template_answer(question, codes)
                used_provider = "none"
        elif agentic:
            from muletrace.rag.agent import build_agent, build_model

            llm_cfg = settings.section("llm")
            model = build_model(
                provider=provider,
                model_id=settings.model_id,
                region=settings.region,
                max_tokens=int(llm_cfg.get("max_tokens", 1200)),
            )
            agent = build_agent(model, agentic=True, store=active_store, embedder=emb)
            raw_text = str(agent(build_prompt(question, codes))).strip()
            used_provider = provider
        else:
            raw_text = generate(question, codes, provider=provider)
            used_provider = provider

        trace.append(
            TraceStep(
                step="generate",
                detail=f"provider={used_provider}, cached={cached}, pack={len(pack)}",
                items=list(codes.keys()),
                ms=round((time.perf_counter() - t_gen) * 1000.0, 2),
            )
        )

        t_chk = time.perf_counter()
        citations, unverified = check(raw_text, codes, store=active_store)
        trace.append(
            TraceStep(
                step="check",
                detail=f"citations={len(citations)}, unverified={len(unverified)}",
                items=[c.evidence_id for c in citations],
                ms=round((time.perf_counter() - t_chk) * 1000.0, 2),
            )
        )

        answer = Answer(
            question=question,
            text=raw_text,
            citations=citations,
            evidence_pack=pack,
            trace=trace,
            unverified=unverified,
            provider=used_provider,
            cached=cached,
        )

        if write_back:
            t_wb = time.perf_counter()
            if active_store.read_only:
                trace.append(
                    TraceStep(
                        step="write_back",
                        detail="skipped (store opened read-only)",
                        items=[],
                        ms=round((time.perf_counter() - t_wb) * 1000.0, 2),
                    )
                )
            else:
                fid = write_finding(active_store, emb, answer)
                trace.append(
                    TraceStep(
                        step="write_back",
                        detail=f"stored Finding {fid}",
                        items=[fid],
                        ms=round((time.perf_counter() - t_wb) * 1000.0, 2),
                    )
                )

        return answer
    finally:
        if owned_store is not None:
            owned_store.close()
