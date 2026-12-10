"""M0 Relate spike: verify vector index, pre-filtering, full-text index, and 100k SENT bulk load."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from muletrace.graph.store import Store

pytestmark = pytest.mark.integration


def _unit_vec(index: int, dim: int = 384) -> list[float]:
    v = [0.0] * dim
    v[index] = 1.0
    return v


def test_relate_vector_and_prefilter(tmp_path: Path) -> None:
    store_path = tmp_path / "vec_spike.rl"
    with Store(store_path) as store:
        store.write(
            "CREATE CONSTRAINT chunk_id_key IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS NODE KEY"
        )
        store.write("CREATE INDEX typology_name_idx IF NOT EXISTS FOR (t:Typology) ON (t.name)")
        store.write(
            """
            CREATE VECTOR INDEX chunk_vec IF NOT EXISTS
            FOR (c:Chunk) ON (c.embedding) WITH [c.lang]
            OPTIONS {
              indexConfig: {
                `vector.dimensions`: 384,
                `vector.similarity_function`: 'cosine'
              }
            }
            """
        )
        store.write("CREATE (:Typology {name: 'structuring'}), (:Typology {name: 'cycle'})")
        chunks = [
            {
                "id": "c-struct-1",
                "text": "Điều 27 quy định về dấu hiệu giao dịch đáng ngờ chia nhỏ giao dịch",
                "lang": "vi",
                "typology": "structuring",
                "emb": _unit_vec(0),
            },
            {
                "id": "c-struct-2",
                "text": "Structuring transfers just below 10 million VND",
                "lang": "en",
                "typology": "structuring",
                "emb": [0.95, 0.3122499] + [0.0] * 382,
            },
            {
                "id": "c-cycle-1",
                "text": "Circular money flow returning to origin account",
                "lang": "en",
                "typology": "cycle",
                "emb": _unit_vec(1),
            },
        ]
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (t:Typology {name: r.typology})
            CREATE (c:Chunk {
                id: r.id,
                text: r.text,
                lang: r.lang,
                embedding: vector(r.emb, 384, FLOAT32)
            })
            CREATE (c)-[:DESCRIBES]->(t)
            """,
            chunks,
        )

    with Store(store_path, read_only=True) as store:
        # 1. Top-k vector search
        top = store.query(
            """
            MATCH (c:Chunk)
            SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
            SCORE AS score
            RETURN c.id AS id, score
            """,
            {"qv": _unit_vec(0), "k": 2},
        )
        assert [r["id"] for r in top] == ["c-struct-1", "c-struct-2"]
        assert top[0]["score"] > top[1]["score"]

        # 2. Pre-filtered by property (WITH [c.lang]) with LIMIT 1
        en_only = store.query(
            """
            MATCH (c:Chunk)
            SEARCH c IN (
                VECTOR INDEX chunk_vec
                FOR vector($qv, 384, FLOAT32)
                WHERE c.lang = $lang
                LIMIT $k
            )
            SCORE AS score
            RETURN c.id AS id, score
            """,
            {"qv": _unit_vec(0), "lang": "en", "k": 1},
        )
        assert [r["id"] for r in en_only] == ["c-struct-2"]

        # 3. Pre-filtered by graph pattern (only chunks of Typology 'cycle') with LIMIT 1
        cycle_only = store.query(
            """
            MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology})
            SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
            SCORE AS score
            RETURN c.id AS id, score
            """,
            {"qv": _unit_vec(0), "typology": "cycle", "k": 1},
        )
        assert [r["id"] for r in cycle_only] == ["c-cycle-1"]


def test_relate_fulltext_search_vietnamese(tmp_path: Path) -> None:
    store_path = tmp_path / "ft_spike.rl"
    with Store(store_path) as store:
        store.write(
            "CREATE FULLTEXT INDEX chunk_ft IF NOT EXISTS FOR (c:Chunk) ON EACH [c.text, c.article]"
        )
        store.write_rows(
            """
            UNWIND $rows AS r
            CREATE (:Chunk {id: r.id, article: r.article, text: r.text})
            """,
            [
                {
                    "id": "law-d27",
                    "article": "Điều 27",
                    "text": "Điều 27. Các dấu hiệu đáng ngờ trong lĩnh vực ngân hàng.",
                },
                {
                    "id": "law-d26",
                    "article": "Điều 26",
                    "text": "Điều 26. Báo cáo giao dịch đáng ngờ khi có cơ sở hợp lý.",
                },
            ],
        )

    with Store(store_path, read_only=True) as store:
        rows = store.query(
            """
            MATCH (c:Chunk)
            SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
            SCORE AS score
            RETURN c.id AS id, score
            """,
            {"q": "Điều 27", "k": 5},
        )
        assert len(rows) >= 1
        assert rows[0]["id"] == "law-d27"


def test_relate_bulk_load_100k_sent_edges(tmp_path: Path) -> None:
    store_path = tmp_path / "bulk_100k.rl"
    n_accounts = 2_000
    n_edges = 100_000

    t0 = time.perf_counter()
    with Store(store_path) as store:
        store.write(
            "CREATE CONSTRAINT account_id_key IF NOT EXISTS "
            "FOR (a:Account) REQUIRE a.id IS NODE KEY"
        )
        store.write_rows(
            "UNWIND $rows AS r CREATE (:Account {id: r.id, bank: r.bank, currency: 'VND'})",
            ({"id": f"ACC-{i:05d}", "bank": f"BANK-{i % 10}"} for i in range(n_accounts)),
            batch=20_000,
        )
        sent = store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Account {id: r.src}), (b:Account {id: r.dst})
            CREATE (a)-[:SENT {amount: r.amount, ts: r.ts, format: r.format}]->(b)
            """,
            (
                {
                    "src": f"ACC-{i % n_accounts:05d}",
                    "dst": f"ACC-{(i * 7 + 1) % n_accounts:05d}",
                    "amount": float((i % 50 + 1) * 100_000),
                    "ts": 1_700_000_000 + i * 60,
                    "format": "Wire",
                }
                for i in range(n_edges)
            ),
            batch=20_000,
        )
    elapsed = time.perf_counter() - t0
    size_mb = store_path.stat().st_size / (1024 * 1024)

    assert sent == n_edges
    with Store(store_path, read_only=True) as store:
        count = store.query("MATCH ()-[r:SENT]->() RETURN count(r) AS n")[0]["n"]
    assert count == n_edges
    assert size_mb < 100.0
    print(f"\n[M0 spike] 100k SENT edges: {elapsed:.2f}s, size={size_mb:.2f} MB")
