"""Step 8b: write-back Finding nodes and reuse them (design §6, §9).

(Finding {question, answer, embedding, created_at})
  -[:ABOUT]->(Account), -[:CITES]->(Chunk), -[:FLAGGED]->(RedFlag)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from muletrace.graph.embed import Embedder
from muletrace.graph.store import Store
from muletrace.models import Answer, Evidence
from muletrace.rag.analyzer import analyze


def ensure_finding_index(store: Store, dim: int = 384) -> None:
    """Create Finding key constraint and `finding_vec` vector index if missing."""
    dim_int = int(dim)
    if dim_int <= 0:
        raise ValueError(f"embedding dimension must be positive, got {dim}")
    store.write(
        "CREATE CONSTRAINT finding_id_key IF NOT EXISTS FOR (f:Finding) REQUIRE f.id IS NODE KEY"
    )
    store.write(
        f"""
        CREATE VECTOR INDEX finding_vec IF NOT EXISTS
        FOR (f:Finding) ON (f.embedding)
        OPTIONS {{
          indexConfig: {{
            `vector.dimensions`: {dim_int},
            `vector.similarity_function`: 'cosine'
          }}
        }}
        """
    )


def write_finding(store: Store, embedder: Embedder, answer: Answer) -> str:
    """Persist the answer as a Finding; return its id."""
    ensure_finding_index(store, dim=embedder.dim)
    fid = f"F-{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(tz=UTC)
    emb = embedder.embed_passages([f"{answer.question}\n{answer.text}"])[0]

    store.write(
        """
        CREATE (f:Finding {
            id: $id,
            question: $question,
            answer: $answer,
            embedding: vector($emb, $dim, FLOAT32),
            created_at: $created_at
        })
        """,
        {
            "id": fid,
            "question": answer.question,
            "answer": answer.text,
            "emb": emb,
            "dim": embedder.dim,
            "created_at": created_at,
        },
    )

    accounts: set[str] = set(analyze(answer.question).accounts)
    flags: set[str] = set()
    chunk_ids: set[str] = set()

    for cit in answer.citations:
        if cit.code.startswith("C"):
            chunk_ids.add(cit.evidence_id)

    for ev in answer.evidence_pack:
        accs = ev.meta.get("accounts")
        if isinstance(accs, list):
            for a in accs:
                accounts.add(str(a))
        # Only attach FLAGGED edges from fired data evidence, never from informational chunks.
        if ev.kind in {"stat", "path"}:
            for key in ("red_flag", "flag"):
                val = ev.meta.get(key)
                if isinstance(val, str) and val:
                    flags.add(val)

    if accounts:
        store.write(
            """
            MATCH (f:Finding {id: $fid}), (a:Account)
            WHERE a.id IN $accounts
            MERGE (f)-[:ABOUT]->(a)
            """,
            {"fid": fid, "accounts": sorted(accounts)},
        )
    if chunk_ids:
        store.write(
            """
            MATCH (f:Finding {id: $fid}), (c:Chunk)
            WHERE c.id IN $chunks
            MERGE (f)-[:CITES]->(c)
            """,
            {"fid": fid, "chunks": sorted(chunk_ids)},
        )
    if flags:
        store.write(
            """
            MATCH (f:Finding {id: $fid}), (rf:RedFlag)
            WHERE rf.code IN $flags
            MERGE (f)-[:FLAGGED]->(rf)
            """,
            {"fid": fid, "flags": sorted(flags)},
        )

    return fid


def similar_findings(store: Store, embedder: Embedder, question: str, k: int = 3) -> list[Evidence]:
    """finding_vec search, returned as evidence with source='memory'."""
    qv = embedder.embed_query(question)
    try:
        rows = store.query(
            """
            MATCH (f:Finding)
            SEARCH f IN (VECTOR INDEX finding_vec FOR vector($qv, $dim, FLOAT32) LIMIT $k)
            SCORE AS score
            OPTIONAL MATCH (f)-[:ABOUT]->(a:Account)
            OPTIONAL MATCH (f)-[:FLAGGED]->(rf:RedFlag)
            RETURN f.id AS id, f.question AS question, f.answer AS answer,
                   collect(DISTINCT a.id) AS accounts,
                   collect(DISTINCT rf.code) AS flags,
                   score
            """,
            {"qv": qv, "dim": embedder.dim, "k": k},
        )
    except Exception:
        # Index or Finding nodes may not exist yet on a fresh store.
        return []

    out: list[Evidence] = []
    for r in rows:
        fid = str(r["id"])
        q_txt = str(r.get("question") or "")
        ans_txt = str(r.get("answer") or "")
        out.append(
            Evidence(
                id=f"finding:{fid}",
                kind="chunk",
                content=f"Prior finding ({fid}) for '{q_txt}': {ans_txt}",
                score=float(r.get("score") or 0.0),
                source="memory",
                meta={
                    "finding_id": fid,
                    "accounts": [str(a) for a in (r.get("accounts") or []) if a],
                    "flags": [str(f) for f in (r.get("flags") or []) if f],
                },
            )
        )
    return out
