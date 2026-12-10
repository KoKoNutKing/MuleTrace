"""Three retrievers with one interface, compared in the eval (design §5, §13).

- VectorRetriever: chunk_vec only. The "plain RAG" baseline.
- HybridRetriever: chunk_vec + chunk_ft fused with RRF.
- GraphRetriever: hybrid seed + expand_knowledge + detectors + reverse lookup + accounts.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Any, Protocol

from muletrace.config import get_settings
from muletrace.graph.embed import Embedder
from muletrace.graph.store import Store, load_query
from muletrace.models import Evidence, TraceStep
from muletrace.rag.analyzer import analyze, detect_lang
from muletrace.rag.context import rrf
from muletrace.rag.detectors import DETECTORS, run_detectors

_FT_SPECIAL_RE = re.compile(r"""[:"'()\[\]{}+\-!^~*?\\/,;<>|=&]""")
_FT_BOOL_OPS = {"AND", "OR", "NOT", "TO"}

_VECTOR_SEARCH_CYPHER = """
MATCH (c:Chunk)<-[:HAS_CHUNK]-(d:Document)
SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, $dim, FLOAT32) LIMIT $k)
SCORE AS score
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
RETURN c.id AS id, c.text AS text, c.article AS article, c.lang AS lang,
       d.title AS doc_title, d.url AS url, d.source AS doc_source,
       collect(DISTINCT rf.code) AS flags,
       collect(DISTINCT t.name) AS typologies,
       score
"""

_VECTOR_SEARCH_TYPOLOGY_CYPHER = """
MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology})
SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, $dim, FLOAT32) LIMIT $k)
SCORE AS score
MATCH (d:Document)-[:HAS_CHUNK]->(c)
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
RETURN c.id AS id, c.text AS text, c.article AS article, c.lang AS lang,
       d.title AS doc_title, d.url AS url, d.source AS doc_source,
       collect(DISTINCT rf.code) AS flags,
       collect(DISTINCT t.name) AS typologies,
       score
"""

_FT_SEARCH_CYPHER = """
MATCH (c:Chunk)<-[:HAS_CHUNK]-(d:Document)
SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
SCORE AS score
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
RETURN c.id AS id, c.text AS text, c.article AS article, c.lang AS lang,
       d.title AS doc_title, d.url AS url, d.source AS doc_source,
       collect(DISTINCT rf.code) AS flags,
       collect(DISTINCT t.name) AS typologies,
       score
"""

_FT_SEARCH_TYPOLOGY_CYPHER = """
MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology})
SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
SCORE AS score
MATCH (d:Document)-[:HAS_CHUNK]->(c)
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
RETURN c.id AS id, c.text AS text, c.article AS article, c.lang AS lang,
       d.title AS doc_title, d.url AS url, d.source AS doc_source,
       collect(DISTINCT rf.code) AS flags,
       collect(DISTINCT t.name) AS typologies,
       score
"""

_FETCH_CHUNKS_BY_ID_CYPHER = """
MATCH (c:Chunk)<-[:HAS_CHUNK]-(d:Document)
WHERE c.id IN $ids
OPTIONAL MATCH (c)-[:DEFINES]->(rf:RedFlag)
OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
RETURN c.id AS id, c.text AS text, c.article AS article, c.lang AS lang,
       d.title AS doc_title, d.url AS url, d.source AS doc_source,
       collect(DISTINCT rf.code) AS flags,
       collect(DISTINCT t.name) AS typologies
LIMIT 200
"""

_VICTIM_ACCOUNTS_CYPHER = """
MATCH (p:Person)-[:OWNS]->(a:Account)
WHERE p.id IN $victims
RETURN p.id AS victim_id, a.id AS account_id
LIMIT 50
"""


class Retriever(Protocol):
    name: str

    def retrieve(self, question: str, k: int = 8) -> tuple[list[Evidence], list[TraceStep]]: ...


def sanitize_ft_query(text: str) -> str:
    """Strip Lucene syntax characters and boolean operators for Relate FULLTEXT SEARCH."""
    cleaned = _FT_SPECIAL_RE.sub(" ", text)
    tokens = [
        tok.lower()
        for tok in cleaned.split()
        if (len(tok) >= 2 or tok.isdigit()) and tok.upper() not in _FT_BOOL_OPS
    ]
    return " ".join(tokens)


def _chunk_row_to_evidence(row: dict[str, Any], source: str) -> Evidence:
    article = str(row.get("article") or "")
    doc_title = str(row.get("doc_title") or row.get("title") or "")
    text = str(row.get("text") or "")
    header = " — ".join(part for part in (doc_title, article) if part)
    content = f"{header}: {text}" if header else text
    flags = [str(f) for f in (row.get("flags") or []) if f]
    if row.get("flag") and str(row["flag"]) not in flags:
        flags.append(str(row["flag"]))
    typs = [str(t) for t in (row.get("typologies") or []) if t]
    meta: dict[str, object] = {
        "article": article,
        "doc_title": doc_title,
        "url": str(row.get("url") or ""),
        "lang": str(row.get("lang") or ""),
        "doc_source": str(row.get("doc_source") or ""),
        "flags": flags,
        "typologies": typs,
    }
    if row.get("flag"):
        meta["flag"] = str(row["flag"])
    if row.get("detector"):
        meta["detector"] = str(row["detector"])
    return Evidence(
        id=str(row.get("id") or row.get("chunk_id")),
        kind="chunk",
        content=content,
        score=float(row.get("score") or 0.0),
        source=source,
        meta=meta,
    )


def vector_search_chunks(
    store: Store, embedder: Embedder, text: str, k: int = 8, typology: str | None = None
) -> list[Evidence]:
    """Run vector search on `chunk_vec`, optionally pre-filtered by `Typology`."""
    qv = embedder.embed_query(text)
    if typology:
        rows = store.query(
            _VECTOR_SEARCH_TYPOLOGY_CYPHER,
            {"qv": qv, "dim": embedder.dim, "k": k, "typology": typology},
        )
    else:
        rows = store.query(
            _VECTOR_SEARCH_CYPHER,
            {"qv": qv, "dim": embedder.dim, "k": k},
        )
    out = [_chunk_row_to_evidence(r, source="vector") for r in rows]
    for ev in out:
        ev.meta["vector_score"] = ev.score
    return out


def fulltext_search_chunks(
    store: Store, text: str, k: int = 8, typology: str | None = None
) -> list[Evidence]:
    """Run full-text search on `chunk_ft` with sanitized query string."""
    q = sanitize_ft_query(text)
    if not q:
        return []
    if typology:
        rows = store.query(
            _FT_SEARCH_TYPOLOGY_CYPHER,
            {"q": q, "k": k, "typology": typology},
        )
    else:
        rows = store.query(_FT_SEARCH_CYPHER, {"q": q, "k": k})
    out = [_chunk_row_to_evidence(r, source="fulltext") for r in rows]
    for ev in out:
        ev.meta["fulltext_score"] = ev.score
    return out


def search_chunks(
    store: Store, embedder: Embedder, text: str, k: int = 8, typology: str | None = None
) -> list[Evidence]:
    """Vector + full-text search on Chunk, optional Typology pre-filter (SEARCH clause)."""
    vec = vector_search_chunks(store, embedder, text, k=k, typology=typology)
    ft = fulltext_search_chunks(store, text, k=k, typology=typology)
    rrf_k = int(get_settings().section("retrieval").get("rrf_k", 60))
    fused = rrf({"vector": vec, "fulltext": ft}, weights={"vector": 1.0, "fulltext": 1.0}, k=rrf_k)
    for ev in fused:
        ev.meta["rrf_score"] = ev.score
    return fused[:k]


def expand_knowledge(store: Store, chunk_ids: list[str]) -> dict[str, list[str]]:
    """Expand seed chunks to RedFlags, Typologies, Detectors, and REFERS_TO/NEXT neighbours."""
    if not chunk_ids:
        return {"flags": [], "detectors": [], "typologies": [], "neighbours": []}
    rows = store.query(load_query("expand_knowledge"), {"chunk_ids": list(chunk_ids)})
    flags: list[str] = []
    detectors: list[str] = []
    typologies: list[str] = []
    neighbours: list[str] = []
    for r in rows:
        for f in r.get("flags") or []:
            if f and f not in flags:
                flags.append(str(f))
        for d in r.get("detectors") or []:
            if d and d not in detectors:
                detectors.append(str(d))
        for t in r.get("typologies") or []:
            if t and t not in typologies:
                typologies.append(str(t))
        for nb in r.get("neighbours") or []:
            if nb and nb not in neighbours and nb not in chunk_ids:
                neighbours.append(str(nb))
    return {
        "flags": flags,
        "detectors": detectors,
        "typologies": typologies,
        "neighbours": neighbours,
    }


def reverse_lookup(
    store: Store, fired_detectors: list[str], preferred_lang: str | None = None
) -> list[Evidence]:
    """Map fired detectors back to RedFlag, Typology, and defining/legal Chunks."""
    if not fired_detectors:
        return []
    rows = store.query(load_query("reverse_lookup"), {"fired": list(fired_detectors)})

    dedup: dict[str, Evidence] = {}
    for r in rows:
        cid = str(r["chunk_id"])
        enriched = dict(r)
        enriched["id"] = cid
        ev = _chunk_row_to_evidence(enriched, source="graph")
        if cid not in dedup:
            dedup[cid] = ev
        else:
            raw_flags = dedup[cid].meta.get("flags")
            existing_flags = [str(f) for f in raw_flags] if isinstance(raw_flags, list) else []
            if r.get("flag") and str(r["flag"]) not in existing_flags:
                existing_flags.append(str(r["flag"]))
            dedup[cid].meta["flags"] = existing_flags

    # Prioritize matching language, then focused red-flag / law / fatf chunks.
    source_rank = {"internal": 0, "law": 1, "guidance": 1, "fatf": 2}

    def _sort_key(ev: Evidence) -> tuple[int, int, int, str]:
        lang_mismatch = 0 if (not preferred_lang or ev.meta.get("lang") == preferred_lang) else 1
        src_prio = source_rank.get(str(ev.meta.get("doc_source") or ""), 3)
        # Prefer focused chunks (fewer attached flags means more specific to the fired flag)
        flags_list = ev.meta.get("flags")
        specificity = len(flags_list) if isinstance(flags_list, list) else 99
        return (lang_mismatch, src_prio, specificity, ev.id)

    ordered = sorted(dedup.values(), key=_sort_key)
    for idx, ev in enumerate(ordered, start=1):
        ev.score = 1.0 / idx
    return ordered


def _fmt_ts(ts: object) -> str:
    if isinstance(ts, datetime):
        return ts.strftime("%H:%M")
    return str(ts)[:16] if ts is not None else ""


def trace_funds(
    store: Store,
    victim_id: str,
    scam_ts: datetime | None = None,
    max_hops: int = 5,
    max_dwell_h: int = 24,
    min_amount: float = 0.0,
) -> list[Evidence]:
    """Follow a victim's money forward in time, returning path Evidence items."""
    clamped_hops = max(1, min(int(max_hops), 5))
    rows = store.query(
        load_query("trace_funds"),
        {
            "victim_id": victim_id,
            "scam_ts": scam_ts,
            "max_dwell_h": max_dwell_h,
            "min_amount": float(min_amount),
        },
    )
    out: list[Evidence] = []
    seen: set[str] = set()
    for r in rows:
        hops = [str(r["hop0"]), str(r["hop1"])]
        t1 = _fmt_ts(r.get("ts1"))
        segments = [f"{r['hop0']} -> {r['hop1']} ({float(r['amt1']):,.0f}, {t1})"]
        timestamps = [t1]
        if clamped_hops >= 2 and r.get("hop2"):
            hops.append(str(r["hop2"]))
            t2 = _fmt_ts(r.get("ts2"))
            segments.append(f"-> {r['hop2']} ({float(r['amt2']):,.0f}, {t2})")
            timestamps.append(t2)
        if clamped_hops >= 3 and r.get("hop3"):
            hops.append(str(r["hop3"]))
            t3 = _fmt_ts(r.get("ts3"))
            segments.append(f"-> {r['hop3']} ({float(r['amt3']):,.0f}, {t3})")
            timestamps.append(t3)
        eid = f"path:trace:{victim_id}:{'->'.join(hops)}"
        if eid in seen:
            continue
        seen.add(eid)
        out.append(
            Evidence(
                id=eid,
                kind="path",
                content=f"Fund trace from victim {victim_id}: {' '.join(segments)}",
                score=1.0,
                source="graph",
                meta={
                    "victim_id": victim_id,
                    "accounts": hops,
                    "hops": len(hops) - 1,
                    "timestamps": timestamps,
                },
            )
        )
    return out


def expand_network(store: Store, account_ids: list[str], depth: int = 1) -> list[Evidence]:
    """Find accounts sharing a Device, Phone, or IP with `account_ids`."""
    if not account_ids:
        return []
    frontier = list(dict.fromkeys(account_ids))
    all_rows: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str, str]] = set()
    for _ in range(max(1, min(depth, 2))):
        rows = store.query(load_query("expand_network"), {"account_ids": frontier})
        next_frontier: list[str] = []
        for r in rows:
            key = (
                str(r["identifier_type"]),
                str(r["identifier"]),
                str(r["source_account"]),
                str(r["linked_account"]),
            )
            if key not in seen_pairs:
                seen_pairs.add(key)
                all_rows.append(r)
                linked = str(r["linked_account"])
                if linked not in frontier and linked not in next_frontier:
                    next_frontier.append(linked)
        if not next_frontier:
            break
        frontier = next_frontier

    out: list[Evidence] = []
    seen_ids: set[str] = set()
    for r in all_rows:
        id_type = str(r["identifier_type"])
        ident = str(r["identifier"])
        src = str(r["source_account"])
        dst = str(r["linked_account"])
        pair = sorted([src, dst])
        eid = f"stat:network:{id_type.lower()}:{ident}:{pair[0]}:{pair[1]}"
        if eid in seen_ids:
            continue
        seen_ids.add(eid)
        src_person = str(r.get("source_person") or "")
        dst_person = str(r.get("linked_person") or "")
        distinct_owners = bool(src_person and dst_person and src_person != dst_person)
        meta: dict[str, object] = {
            "identifier_type": id_type,
            "identifier": ident,
            "accounts": pair,
            "persons": [p for p in (src_person, dst_person) if p],
        }
        if distinct_owners:
            meta["red_flag"] = "RF-SHARED"
        out.append(
            Evidence(
                id=eid,
                kind="stat",
                content=(
                    f"Network link ({id_type} {ident}): account {src} shares "
                    f"{id_type.lower()} with {dst}"
                ),
                score=0.9,
                source="graph",
                meta=meta,
            )
        )
    return out


class VectorRetriever:
    name = "vector"

    def __init__(self, store: Store, embedder: Embedder) -> None:
        self.store, self.embedder = store, embedder

    def retrieve(self, question: str, k: int = 8) -> tuple[list[Evidence], list[TraceStep]]:
        t0 = time.perf_counter()
        chunks = vector_search_chunks(self.store, self.embedder, question, k=k)
        ms = (time.perf_counter() - t0) * 1000.0
        trace = [
            TraceStep(
                step="seed",
                detail=f"vector search returned {len(chunks)} chunks",
                items=[e.id for e in chunks],
                ms=round(ms, 2),
            )
        ]
        return chunks[:k], trace


class HybridRetriever:
    name = "hybrid"

    def __init__(self, store: Store, embedder: Embedder) -> None:
        self.store, self.embedder = store, embedder

    def retrieve(self, question: str, k: int = 8) -> tuple[list[Evidence], list[TraceStep]]:
        t0 = time.perf_counter()
        vec = vector_search_chunks(self.store, self.embedder, question, k=k)
        ft = fulltext_search_chunks(self.store, question, k=k)
        seed_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        rrf_k = int(get_settings().section("retrieval").get("rrf_k", 60))
        fused = rrf(
            {"vector": vec, "fulltext": ft}, weights={"vector": 1.0, "fulltext": 1.0}, k=rrf_k
        )
        fuse_ms = (time.perf_counter() - t1) * 1000.0

        top = fused[:k]
        trace = [
            TraceStep(
                step="seed",
                detail=f"vector={len(vec)}, fulltext={len(ft)}",
                items=[e.id for e in vec[:4]] + [e.id for e in ft[:4]],
                ms=round(seed_ms, 2),
            ),
            TraceStep(
                step="fuse",
                detail=f"RRF fused {len(fused)} unique chunks -> top {len(top)}",
                items=[e.id for e in top],
                ms=round(fuse_ms, 2),
            ),
        ]
        return top, trace


class GraphRetriever:
    name = "graph"

    def __init__(self, store: Store, embedder: Embedder) -> None:
        self.store, self.embedder = store, embedder

    def _fetch_chunks(self, chunk_ids: list[str], source: str = "graph") -> list[Evidence]:
        if not chunk_ids:
            return []
        rows = self.store.query(_FETCH_CHUNKS_BY_ID_CYPHER, {"ids": chunk_ids})
        by_id = {str(r["id"]): _chunk_row_to_evidence(r, source=source) for r in rows}
        return [by_id[cid] for cid in chunk_ids if cid in by_id]

    def _lookup_victim_accounts(self, victims: list[str]) -> list[str]:
        if not victims:
            return []
        rows = self.store.query(_VICTIM_ACCOUNTS_CYPHER, {"victims": victims})
        return list(dict.fromkeys(str(r["account_id"]) for r in rows if r.get("account_id")))

    def retrieve(self, question: str, k: int = 8) -> tuple[list[Evidence], list[TraceStep]]:
        settings = get_settings()
        ret_cfg = settings.section("retrieval")
        det_cfg = settings.section("detectors")
        trav_cfg = settings.section("traversal")
        rrf_k = int(ret_cfg.get("rrf_k", 60))
        window_h = int(det_cfg.get("window_h", 3))
        threshold_vnd = float(det_cfg.get("threshold_vnd", 10_000_000))
        max_dwell_h = int(trav_cfg.get("max_dwell_h", 24))

        trace: list[TraceStep] = []

        # 1. Analyze
        t0 = time.perf_counter()
        analysis = analyze(question)
        q_lang = detect_lang(question)
        trace.append(
            TraceStep(
                step="analyze",
                detail=(
                    f"intent={analysis.intent}, lang={q_lang}, "
                    f"accounts={analysis.accounts}, victims={analysis.victims}"
                ),
                items=[],
                ms=round((time.perf_counter() - t0) * 1000.0, 2),
            )
        )

        # 2. Seed: hybrid chunk search + victim account lookup
        t1 = time.perf_counter()
        seed_k = max(k, 8)
        vec_chunks = vector_search_chunks(self.store, self.embedder, question, k=seed_k)
        ft_chunks = fulltext_search_chunks(self.store, question, k=seed_k)
        seed_fused = rrf(
            {"vector": vec_chunks, "fulltext": ft_chunks},
            weights={"vector": 1.0, "fulltext": 1.0},
            k=rrf_k,
        )
        seed_chunk_ids = [e.id for e in seed_fused[: max(6, k)]]
        victim_accounts = self._lookup_victim_accounts(analysis.victims)
        target_accounts = list(dict.fromkeys([*analysis.accounts, *victim_accounts]))
        trace.append(
            TraceStep(
                step="seed",
                detail=(
                    f"vector={len(vec_chunks)}, fulltext={len(ft_chunks)}, "
                    f"target_accounts={target_accounts}"
                ),
                items=seed_chunk_ids[:8],
                ms=round((time.perf_counter() - t1) * 1000.0, 2),
            )
        )

        # 3. Knowledge expansion: Chunk -> RedFlag / Typology -> Detector + REFERS_TO / NEXT
        t2 = time.perf_counter()
        expanded = expand_knowledge(self.store, seed_chunk_ids[:6])
        neighbour_chunks = self._fetch_chunks(expanded["neighbours"][:6], source="graph")
        # Order neighbour chunks matching question language first
        neighbour_chunks.sort(key=lambda e: (0 if e.meta.get("lang") == q_lang else 1, e.id))
        trace.append(
            TraceStep(
                step="expand_knowledge",
                detail=(
                    f"flags={expanded['flags']}, detectors={expanded['detectors']}, "
                    f"neighbours={len(neighbour_chunks)}"
                ),
                items=[e.id for e in neighbour_chunks],
                ms=round((time.perf_counter() - t2) * 1000.0, 2),
            )
        )

        # 4. Data expansion: trace_funds, detectors, expand_network
        t3 = time.perf_counter()
        data_evidence: list[Evidence] = []
        fired_detectors: list[str] = []

        # 4a. Victim fund tracing
        traced_accounts: list[str] = []
        for vid in analysis.victims:
            paths = trace_funds(self.store, vid, max_dwell_h=max_dwell_h)
            data_evidence.extend(paths[:4])
            for p in paths[:4]:
                accs = p.meta.get("accounts")
                if isinstance(accs, list):
                    for a in accs:
                        if str(a) not in traced_accounts:
                            traced_accounts.append(str(a))

        detector_accounts = list(dict.fromkeys([*target_accounts, *traced_accounts]))

        # 4b. Choose detectors to run
        detectors_to_run: list[str] = []
        if analysis.intent in {"data", "mixed"}:
            if detector_accounts:
                # Run knowledge-triggered detectors first, then remaining ones on target accounts.
                detectors_to_run = list(dict.fromkeys([*expanded["detectors"], *DETECTORS]))
            else:
                # Global scan (no account mentioned, e.g. "does anyone do structuring?"):
                # trigger ONLY detectors reached from seed chunks via expand_knowledge!
                detectors_to_run = list(expanded["detectors"])

        if detectors_to_run:
            det_results = run_detectors(
                self.store,
                detectors_to_run,
                detector_accounts,
                window_h=window_h,
                threshold_vnd=threshold_vnd,
            )
            target_set = set(detector_accounts)
            for res in det_results:
                if not res.fired:
                    continue
                fired_detectors.append(res.name)
                # Prefer rows directly involving target accounts when targets were specified
                evs = list(res.evidence)
                if target_set:

                    def _touches_target(ev: Evidence) -> int:
                        accs = ev.meta.get("accounts")
                        if isinstance(accs, list) and any(str(a) in target_set for a in accs):
                            return 0
                        return 1

                    evs.sort(key=lambda e: (_touches_target(e), e.id))
                data_evidence.extend(evs[:3])

        # 4c. Network expansion on target/traced accounts
        if detector_accounts:
            net_ev = expand_network(self.store, detector_accounts[:6], depth=1)
            data_evidence.extend(net_ev[:3])

        trace.append(
            TraceStep(
                step="detectors",
                detail=(
                    f"ran={len(detectors_to_run)}, fired={fired_detectors}, "
                    f"data_items={len(data_evidence)}"
                ),
                items=[e.id for e in data_evidence],
                ms=round((time.perf_counter() - t3) * 1000.0, 2),
            )
        )

        # 5. Reverse lookup: fired Detector -> RedFlag -> legal/red-flag/typology Chunks
        t4 = time.perf_counter()
        reverse_chunks = reverse_lookup(self.store, fired_detectors, preferred_lang=q_lang)
        trace.append(
            TraceStep(
                step="reverse",
                detail=f"fired={fired_detectors} -> {len(reverse_chunks)} chunks",
                items=[e.id for e in reverse_chunks[:8]],
                ms=round((time.perf_counter() - t4) * 1000.0, 2),
            )
        )

        # 6. Fuse with intent-weighted RRF
        t5 = time.perf_counter()
        weights_section = ret_cfg.get("weights", {})
        intent_weights: dict[str, float] = (
            dict(weights_section.get(analysis.intent, {}))
            if isinstance(weights_section, dict)
            else {}
        )
        ordered_graph_chunks: list[Evidence] = []
        seen_gc: set[str] = set()
        for e in [*reverse_chunks, *neighbour_chunks]:
            if e.id not in seen_gc:
                seen_gc.add(e.id)
                ordered_graph_chunks.append(e)

        ranked_sources: dict[str, list[Evidence]] = {
            "vector": vec_chunks,
            "fulltext": ft_chunks,
            "graph": ordered_graph_chunks,
            "detector": data_evidence,
        }
        fused = rrf(ranked_sources, weights=intent_weights, k=rrf_k)

        # Balanced selection within k so fired data evidence and chunks don't crowd each other out.
        if analysis.intent == "knowledge" or not data_evidence:
            selected = fused[:k]
        elif analysis.intent == "data":
            data_items = [e for e in fused if e.kind in {"stat", "path"}]
            chunk_items = [e for e in fused if e.kind == "chunk"]
            selected = data_items[:k]
            if len(selected) < k:
                selected.extend(chunk_items[: k - len(selected)])
        else:
            # mixed: guarantee slots for both fired data evidence and top knowledge/reverse chunks
            data_items = [e for e in fused if e.kind in {"stat", "path"}]
            chunk_items = [e for e in fused if e.kind == "chunk"]
            n_data = min(len(data_items), max(1, k // 2))
            n_chunks = min(len(chunk_items), k - n_data)
            # If fewer chunks than remaining slots, let extra data fill up to k
            rem = k - (n_data + n_chunks)
            if rem > 0 and len(data_items) > n_data:
                n_data = min(len(data_items), n_data + rem)
            selected = sorted(
                data_items[:n_data] + chunk_items[:n_chunks],
                key=lambda e: (-e.score, e.id),
            )

        trace.append(
            TraceStep(
                step="fuse",
                detail=f"RRF({analysis.intent}) -> {len(selected)} evidence items",
                items=[e.id for e in selected],
                ms=round((time.perf_counter() - t5) * 1000.0, 2),
            )
        )
        return selected, trace
