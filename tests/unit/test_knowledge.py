"""Unit tests for knowledge layer ingestion (TDD tests 2, 3, 4; design §7A, §13)."""

from __future__ import annotations

from pathlib import Path

from muletrace.config import KNOWLEDGE_DIR
from muletrace.graph.embed import FakeEmbedder
from muletrace.graph.store import Store, load_query
from muletrace.ingest.knowledge import (
    ingest_knowledge,
    ingest_tiny_kg,
    parse_file,
    split_by_article,
)


def test_chunker_splits_by_article() -> None:
    md_law = """<!-- DRAFT comment ignored -->

## Điều 26. Báo cáo giao dịch đáng ngờ

Nội dung tổng quan về nghĩa vụ báo cáo theo quy định tại Điều 27.

### Khoản 1. Thời hạn báo cáo

Chi tiết thời hạn báo cáo giao dịch đáng ngờ.

### Khoản 2. Hồ sơ kèm theo

Chi tiết hồ sơ lưu trữ.

## Điều 27. Các dấu hiệu đáng ngờ

Chia nhỏ giao dịch nhiều lần trong ngày dưới ngưỡng kiểm soát.
"""
    chunks = split_by_article(md_law)
    assert len(chunks) == 4
    labels = [label for label, _ in chunks]
    assert labels[0] is not None and "Điều 26" in labels[0]
    assert labels[1] is not None and "Điều 26" in labels[1] and "Khoản 1" in labels[1]
    assert labels[2] is not None and "Điều 26" in labels[2] and "Khoản 2" in labels[2]
    assert labels[3] is not None and "Điều 27" in labels[3]
    assert all("DRAFT comment ignored" not in body for _, body in chunks)

    md_rf = """<!-- comment -->

## RF-STRUCT: Transfers split just under a threshold

Several transfers slightly below a reporting threshold.

## RF-PASS: Rapid pass-through

Funds leave shortly after arriving.
"""
    rf_chunks = split_by_article(md_rf)
    assert len(rf_chunks) == 2
    assert rf_chunks[0][0] == "RF-STRUCT: Transfers split just under a threshold"
    assert rf_chunks[1][0] == "RF-PASS: Rapid pass-through"

    plain = split_by_article("Just a single paragraph without markdown headings.")
    assert plain == [(None, "Just a single paragraph without markdown headings.")]

    # Parent H2 with no intro text before H3 should not emit an empty chunk.
    no_intro = split_by_article("## Điều 10\n\n### Khoản 1\nNội dung khoản 1.\n")
    assert len(no_intro) == 1
    assert no_intro[0][0] == "Điều 10, Khoản 1"


def test_frontmatter_creates_edges(
    mem_store: Store, fake_embedder: FakeEmbedder, tmp_path: Path
) -> None:
    (tmp_path / "README.md").write_text("# Should be ignored\n", encoding="utf-8")
    (tmp_path / ".gitkeep").write_text("", encoding="utf-8")

    law_dir = tmp_path / "law-pcrt-2022"
    law_dir.mkdir()
    (law_dir / "dieu-26.vi.md").write_text(
        """---
source: law
doc: DRAFT Luật PCRT 2022
url: "TODO(verify)"
lang: vi
typologies: [structuring]
red_flags: [RF-STRUCT]
---

## Điều 26. Báo cáo giao dịch đáng ngờ

DRAFT TODO(verify) Báo cáo khi phát hiện dấu hiệu theo quy định tại Điều 27.

### Khoản 1. Lưu trữ

DRAFT TODO(verify) Lưu trữ hồ sơ liên quan.
""",
        encoding="utf-8",
    )
    (law_dir / "dieu-27.vi.md").write_text(
        """---
source: law
doc: DRAFT Luật PCRT 2022
url: "TODO(verify)"
lang: vi
typologies: [structuring]
red_flags: [RF-STRUCT]
---

## Điều 27. Dấu hiệu đáng ngờ trong ngân hàng

DRAFT TODO(verify) Hành vi chia nhỏ giao dịch dưới ngưỡng trong thời gian ngắn.
""",
        encoding="utf-8",
    )
    (tmp_path / "red-flags.md").write_text(
        """---
source: internal
doc: MuleTrace red flag catalogue
url: ""
lang: en
---

<!-- DRAFT -->

## RF-STRUCT: Transfers split just under a threshold

Multiple transfers just under a threshold.

## RF-PASS: Rapid pass-through

Funds exit quickly after arriving.
""",
        encoding="utf-8",
    )

    rf_records = parse_file(tmp_path / "red-flags.md", root=tmp_path)
    assert [r.id for r in rf_records] == ["red-flags:RF-STRUCT", "red-flags:RF-PASS"]
    assert rf_records[0].red_flags == ["RF-STRUCT"]
    assert rf_records[0].typologies == ["structuring"]
    assert rf_records[1].red_flags == ["RF-PASS"]
    assert rf_records[1].typologies == ["layering via mule accounts"]

    counts = ingest_knowledge(mem_store, tmp_path, fake_embedder)

    assert counts["Document"] == 3
    assert counts["Chunk"] == 5
    assert counts["Typology"] == 2
    assert counts["RedFlag"] == 2
    assert counts["Detector"] == 2
    assert counts["HAS_CHUNK"] == 5
    assert counts["NEXT"] == 2  # dieu-26 -> khoan-1, RF-STRUCT -> RF-PASS
    assert counts["REFERS_TO"] >= 1
    assert counts["DESCRIBES"] >= 5
    assert counts["DEFINES"] >= 5
    assert counts["HAS_FLAG"] == 2
    assert counts["DETECTED_BY"] == 2

    # Verify README.md was ignored
    docs = mem_store.query("MATCH (d:Document) RETURN d.id AS id")
    assert all("README" not in r["id"] for r in docs)

    # Verify REFERS_TO points from Điều 26 to Điều 27
    refs = mem_store.query(
        "MATCH (a:Chunk)-[:REFERS_TO]->(b:Chunk) RETURN a.id AS src, b.id AS dst"
    )
    assert any("dieu-26" in r["src"] and "dieu-27" in r["dst"] for r in refs)

    # Verify pipeline queries work against the ingested knowledge graph
    expanded = mem_store.query(
        load_query("expand_knowledge"),
        {"chunk_ids": ["law-pcrt-2022/dieu-27.vi:dieu-27"]},
    )
    assert len(expanded) == 1
    assert "RF-STRUCT" in expanded[0]["flags"]
    assert "structuring" in expanded[0]["detectors"]
    assert "structuring" in expanded[0]["typologies"]

    reversed_rows = mem_store.query(
        load_query("reverse_lookup"),
        {"fired": ["structuring"]},
    )
    assert any(r["flag"] == "RF-STRUCT" and "dieu-27" in r["chunk_id"] for r in reversed_rows)


def test_vector_and_fulltext_search(mem_store: Store, fake_embedder: FakeEmbedder) -> None:
    counts = ingest_tiny_kg(mem_store, fake_embedder)
    assert counts["Chunk"] == 6
    assert counts["Typology"] == 2
    assert counts["RedFlag"] == 3
    assert counts["Detector"] == 3
    assert counts["REFERS_TO"] >= 1
    assert counts["DETECTED_BY"] == 3

    # Vector search: "chia nhỏ giao dịch" -> structuring chunk in top 3
    qv = fake_embedder.embed_query("chia nhỏ giao dịch")
    vec_hits = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
        SCORE AS score
        OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
        RETURN c.id AS id, c.lang AS lang, score, collect(DISTINCT t.name) AS typologies
        """,
        {"qv": qv, "k": 3},
    )
    assert len(vec_hits) == 3
    assert any("structuring" in row["typologies"] for row in vec_hits)

    # Pre-filtered vector search by lang
    vi_hits = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (
            VECTOR INDEX chunk_vec
            FOR vector($qv, 384, FLOAT32)
            WHERE c.lang = $lang
            LIMIT $k
        )
        SCORE AS score
        RETURN c.id AS id, c.lang AS lang, score
        """,
        {"qv": qv, "lang": "vi", "k": 2},
    )
    assert len(vi_hits) >= 1
    assert all(row["lang"] == "vi" for row in vi_hits)

    # Full-text search: "chia nhỏ giao dịch" -> structuring chunk in top 3
    ft_struct = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
        SCORE AS score
        OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
        RETURN c.id AS id, score, collect(DISTINCT t.name) AS typologies
        """,
        {"q": "chia nhỏ giao dịch", "k": 3},
    )
    assert len(ft_struct) >= 1
    assert any("structuring" in row["typologies"] for row in ft_struct)

    # Full-text search: "Điều 27" -> Điều 27 chunk
    ft_d27 = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
        SCORE AS score
        RETURN c.id AS id, c.article AS article, score
        """,
        {"q": "Điều 27", "k": 3},
    )
    assert len(ft_d27) >= 1
    assert any(row["article"] and "Điều 27" in row["article"] for row in ft_d27)

    # Graph-pattern pre-filter by Typology
    typ_hits = mem_store.query(
        """
        MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology})
        SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
        SCORE AS score
        RETURN c.id AS id, score
        """,
        {"typology": "layering via mule accounts", "qv": qv, "k": 2},
    )
    assert len(typ_hits) >= 1
    assert all("PASS" in r["id"] or "dieu-26" in r["id"] for r in typ_hits)


def test_full_knowledge_base_ingest(mem_store: Store, fake_embedder: FakeEmbedder) -> None:
    counts = ingest_knowledge(mem_store, KNOWLEDGE_DIR, fake_embedder)

    assert 40 <= counts["Chunk"] <= 60, f"expected 40-60 chunks, got {counts['Chunk']}"
    assert counts["Typology"] == 8
    assert 12 <= counts["RedFlag"] <= 15, f"expected 12-15 red flags, got {counts['RedFlag']}"
    assert counts["Detector"] == 7
    assert counts["DETECTED_BY"] == 7
    assert counts["NEXT"] > 0
    assert counts["REFERS_TO"] > 0
    assert counts["DESCRIBES"] > 0
    assert counts["DEFINES"] > 0
    assert counts["HAS_FLAG"] >= 12

    # Ensure README.md was skipped
    docs = mem_store.query("MATCH (d:Document) RETURN d.id AS id")
    assert all("README" not in r["id"] for r in docs)

    # Verify Vietnamese query hits structuring chunk in top 3 via both vector & full-text
    qv = fake_embedder.embed_query("chia nhỏ giao dịch")
    vec_hits = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
        SCORE AS score
        OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
        RETURN c.id AS id, collect(DISTINCT t.name) AS typologies, score
        """,
        {"qv": qv, "k": 3},
    )
    assert any("structuring" in r["typologies"] for r in vec_hits)

    ft_hits = mem_store.query(
        """
        MATCH (c:Chunk)
        SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
        SCORE AS score
        OPTIONAL MATCH (c)-[:DESCRIBES]->(t:Typology)
        RETURN c.id AS id, collect(DISTINCT t.name) AS typologies, score
        """,
        {"q": "chia nhỏ giao dịch", "k": 3},
    )
    assert any("structuring" in r["typologies"] for r in ft_hits)

    # Every detector has at least one defining chunk reachable via reverse_lookup
    all_detectors = [
        "structuring",
        "rapid_pass_through",
        "fan_out",
        "fan_in",
        "scatter_gather",
        "cycle",
        "shared_device",
    ]
    rev = mem_store.query(load_query("reverse_lookup"), {"fired": all_detectors})
    found_detectors = {r["detector"] for r in rev}
    assert found_detectors == set(all_detectors)

    # Re-ingesting into the same store is idempotent
    counts_again = ingest_knowledge(mem_store, KNOWLEDGE_DIR, fake_embedder)
    assert counts_again == counts
