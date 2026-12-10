"""Knowledge layer ingest (design §7A).

knowledge/**/*.md (front matter: source, url, doc, article, lang, typologies, red_flags)
  -> Document, Chunk (split by article/clause, 100-300 words)
  -> NEXT between consecutive chunks, REFERS_TO from "theo quy định tại Điều X"
  -> DESCRIBES (typologies) and DEFINES (red_flags) from front matter
  -> embeddings ("passage: " prefix) + chunk_vec and chunk_ft indexes
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any

import frontmatter

from muletrace.graph.embed import Embedder
from muletrace.graph.store import Store

# "theo quy định tại Điều 27", "quy định tại khoản 2 Điều 9", "Article 27"
REFERS_TO_RE = re.compile(r"(?:quy\s+định\s+tại\s+(?:khoản\s+\d+\s+)?Điều|Article)\s+(\d+)", re.I)

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.S)
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_H3_RE = re.compile(r"^###\s+(.+?)\s*$")
_H1_RE = re.compile(r"^#\s+(.+?)\s*$")
_RF_CODE_RE = re.compile(r"^(RF-[A-Z0-9-]+)\b")
_ARTICLE_NUM_RE = re.compile(r"\b(Điều|Article)\s+(\d+)\b", re.I)
_KHOAN_NUM_RE = re.compile(r"\b(Khoản|Clause)\s+(\d+)\b", re.I)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")


@dataclass(frozen=True)
class TypologySpec:
    name: str
    description: str


@dataclass(frozen=True)
class RedFlagSpec:
    code: str
    description: str
    typology: str
    detector: str | None = None


@dataclass(frozen=True)
class DetectorSpec:
    name: str
    cypher_file: str
    params: dict[str, Any]


# Canonical backbone catalogue aligned with docs/redflag-table.md and rag/detectors.py:DETECTORS.
TYPOLOGIES: dict[str, TypologySpec] = {
    spec.name: spec
    for spec in (
        TypologySpec(
            name="structuring",
            description=(
                "Splitting transfers into multiple smaller amounts just below reporting "
                "or biometric verification thresholds within a short time window."
            ),
        ),
        TypologySpec(
            name="layering via mule accounts",
            description=(
                "Moving illicit proceeds rapidly through intermediary mule accounts with "
                "near-zero dwell time to obscure the audit trail."
            ),
        ),
        TypologySpec(
            name="fan-out",
            description=(
                "Dispersing funds from a single account to many newly seen or unrelated "
                "counterparties within a short window."
            ),
        ),
        TypologySpec(
            name="fan-in",
            description=(
                "Aggregating funds from many unrelated senders into a single collecting "
                "account within a short window."
            ),
        ),
        TypologySpec(
            name="scatter-gather",
            description=(
                "Splitting funds across several intermediary accounts and reconsolidating "
                "them into a downstream collecting account."
            ),
        ),
        TypologySpec(
            name="cycle / round-tripping",
            description=(
                "Routing funds through a closed loop of accounts back to the originating "
                "account to disguise ownership or fabricate turnover."
            ),
        ),
        TypologySpec(
            name="mule network",
            description=(
                "Coordinated accounts held by different nominal owners but controlled from "
                "shared devices, phone numbers, IP addresses, or nominees."
            ),
        ),
        TypologySpec(
            name="cash-intensive / shell layering",
            description=(
                "Concealing illicit proceeds through heavy cash turnover or cross-border "
                "transfers involving shell entities without clear economic rationale."
            ),
        ),
    )
}

RED_FLAGS: dict[str, RedFlagSpec] = {
    spec.code: spec
    for spec in (
        # 7 detector-backed red flags (docs/redflag-table.md)
        RedFlagSpec(
            code="RF-STRUCT",
            description="Transfers split just under a threshold",
            typology="structuring",
            detector="structuring",
        ),
        RedFlagSpec(
            code="RF-PASS",
            description="Rapid pass-through, near-zero dwell",
            typology="layering via mule accounts",
            detector="rapid_pass_through",
        ),
        RedFlagSpec(
            code="RF-FANOUT",
            description="Fan-out to many new counterparties",
            typology="fan-out",
            detector="fan_out",
        ),
        RedFlagSpec(
            code="RF-FANIN",
            description="Fan-in from many senders",
            typology="fan-in",
            detector="fan_in",
        ),
        RedFlagSpec(
            code="RF-SCATTER",
            description="Scatter-gather",
            typology="scatter-gather",
            detector="scatter_gather",
        ),
        RedFlagSpec(
            code="RF-CYCLE",
            description="Circular flow back to origin",
            typology="cycle / round-tripping",
            detector="cycle",
        ),
        RedFlagSpec(
            code="RF-SHARED",
            description="Shared device, phone or IP",
            typology="mule network",
            detector="shared_device",
        ),
        # 6 knowledge-only red flags (no detector; answerable via text retrieval)
        RedFlagSpec(
            code="RF-DORMANT",
            description="Sudden high-value activity on a previously dormant account",
            typology="layering via mule accounts",
        ),
        RedFlagSpec(
            code="RF-PROFILE",
            description="Transaction volume or pattern inconsistent with customer KYC profile",
            typology="structuring",
        ),
        RedFlagSpec(
            code="RF-CASH",
            description="Heavy cash deposits or withdrawals inconsistent with declared business",
            typology="cash-intensive / shell layering",
        ),
        RedFlagSpec(
            code="RF-CRYPTO",
            description="Rapid conversion of incoming funds into virtual assets or P2P crypto",
            typology="layering via mule accounts",
        ),
        RedFlagSpec(
            code="RF-NOMINEE",
            description="Account opened or operated by a nominee or rented mule holder",
            typology="mule network",
        ),
        RedFlagSpec(
            code="RF-OFFSHORE",
            description="Cross-border transfers to high-risk or shell entities without rationale",
            typology="cash-intensive / shell layering",
        ),
    )
}

DETECTORS: dict[str, DetectorSpec] = {
    spec.name: spec
    for spec in (
        DetectorSpec(
            name="structuring",
            cypher_file="detectors/structuring.cypher",
            params={
                "threshold_vnd": 10_000_000,
                "near_threshold_ratio": 0.9,
                "min_hits": 3,
                "window_h": 3,
            },
        ),
        DetectorSpec(
            name="rapid_pass_through",
            cypher_file="detectors/rapid_pass_through.cypher",
            params={"window_h": 1, "min_ratio": 0.8},
        ),
        DetectorSpec(
            name="fan_out",
            cypher_file="detectors/fan_out.cypher",
            params={"window_h": 3, "min_counterparties": 5},
        ),
        DetectorSpec(
            name="fan_in",
            cypher_file="detectors/fan_in.cypher",
            params={"window_h": 3, "min_senders": 5},
        ),
        DetectorSpec(
            name="scatter_gather",
            cypher_file="detectors/scatter_gather.cypher",
            params={"window_h": 24, "min_mules": 3},
        ),
        DetectorSpec(
            name="cycle",
            cypher_file="detectors/cycle.cypher",
            params={"max_hops": 5, "window_h": 24},
        ),
        DetectorSpec(
            name="shared_device",
            cypher_file="detectors/shared_device.cypher",
            params={"min_accounts": 2},
        ),
    )
}


@dataclass(frozen=True)
class DocumentRecord:
    id: str
    title: str
    source: str
    url: str
    lang: str


@dataclass
class ChunkRecord:
    id: str
    doc_id: str
    text: str
    article: str | None
    lang: str
    typologies: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)
    refers_to: list[str] = field(default_factory=list)  # article numbers


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _slugify(text: str) -> str:
    translit = text.replace("đ", "d").replace("Đ", "D")
    normalized = unicodedata.normalize("NFKD", translit).encode("ascii", "ignore").decode("ascii")
    slug = _NON_ALNUM_RE.sub("-", normalized.lower()).strip("-")
    return slug[:48] or "section"


def _chunk_suffix(article: str | None, index: int) -> str:
    if not article:
        return f"chunk-{index}"
    rf_match = _RF_CODE_RE.match(article)
    if rf_match:
        return rf_match.group(1)
    art_match = _ARTICLE_NUM_RE.search(article)
    if art_match:
        prefix = "dieu" if art_match.group(1).lower().startswith("đ") else "article"
        art_num = art_match.group(2)
        khoan_match = _KHOAN_NUM_RE.search(article)
        if khoan_match:
            sub = "khoan" if khoan_match.group(1).lower().startswith("k") else "clause"
            return f"{prefix}-{art_num}-{sub}-{khoan_match.group(2)}"
        return f"{prefix}-{art_num}"
    return _slugify(article)


def _infer_lang(path: Path) -> str:
    name = path.name.lower()
    if name.endswith(".vi.md"):
        return "vi"
    return "en"


def _as_str_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def split_by_article(text: str) -> list[tuple[str | None, str]]:
    """Return (article label, body) pairs. Test: test_chunker_splits_by_article.

    Splits by `## Điều N...` (and nested `### Khoản N...` when present),
    `## RF-CODE: ...`, or generic `## Heading` sections. HTML comments are ignored.
    """
    cleaned = _HTML_COMMENT_RE.sub("", text)
    lines = cleaned.splitlines()

    sections: list[tuple[str | None, str]] = []
    saw_heading = False
    current_h2: str | None = None
    current_label: str | None = None
    buf: list[str] = []

    def _flush() -> None:
        nonlocal buf
        body = "\n".join(buf).strip()
        buf = []
        if not body:
            return
        if not saw_heading:
            # Drop lone H1 document title if `##` sections follow; otherwise keep prose.
            non_h1 = [ln for ln in body.splitlines() if ln.strip() and not _H1_RE.match(ln)]
            if not non_h1:
                return
            sections.append((None, body))
            return
        assert current_label is not None
        sections.append((current_label, f"{current_label}\n\n{body}"))

    for line in lines:
        h2_match = _H2_RE.match(line)
        if h2_match:
            _flush()
            saw_heading = True
            current_h2 = h2_match.group(1).strip()
            current_label = current_h2
            continue

        h3_match = _H3_RE.match(line)
        if h3_match:
            _flush()
            saw_heading = True
            sub = h3_match.group(1).strip()
            if current_h2 is not None:
                parent_art = _ARTICLE_NUM_RE.search(current_h2)
                if parent_art and not _ARTICLE_NUM_RE.search(sub):
                    current_label = f"{parent_art.group(1)} {parent_art.group(2)}, {sub}"
                else:
                    current_label = sub
            else:
                current_label = sub
            continue

        buf.append(line)

    _flush()

    if not sections and cleaned.strip():
        return [(None, cleaned.strip())]
    return sections


def _parse_document_and_chunks(
    path: Path, root: Path | None = None
) -> tuple[DocumentRecord, list[ChunkRecord]]:
    post = frontmatter.load(str(path))
    meta: dict[str, Any] = dict(post.metadata) if isinstance(post.metadata, dict) else {}

    if root is not None:
        try:
            rel = path.resolve().relative_to(root.resolve())
            doc_id = rel.with_suffix("").as_posix()
        except ValueError:
            doc_id = path.with_suffix("").name
    else:
        doc_id = path.with_suffix("").name

    lang = str(meta.get("lang") or _infer_lang(path)).strip()
    doc = DocumentRecord(
        id=doc_id,
        title=str(meta.get("doc") or meta.get("title") or doc_id).strip(),
        source=str(meta.get("source") or "internal").strip(),
        url=str(meta.get("url") or "").strip(),
        lang=lang,
    )

    fm_typologies = _as_str_list(meta.get("typologies"))
    fm_red_flags = _as_str_list(meta.get("red_flags"))

    seen_ids: dict[str, int] = {}
    records: list[ChunkRecord] = []

    for idx, (article, body) in enumerate(split_by_article(post.content), start=1):
        typologies = list(fm_typologies)
        red_flags = list(fm_red_flags)

        if article:
            rf_match = _RF_CODE_RE.match(article)
            if rf_match:
                code = rf_match.group(1)
                red_flags.append(code)
                spec = RED_FLAGS.get(code)
                if spec is not None:
                    typologies.append(spec.typology)

        suffix = _chunk_suffix(article, idx)
        base_id = f"{doc_id}:{suffix}"
        count = seen_ids.get(base_id, 0) + 1
        seen_ids[base_id] = count
        chunk_id = base_id if count == 1 else f"{base_id}-{count}"

        refers_to = _dedupe(REFERS_TO_RE.findall(body))
        records.append(
            ChunkRecord(
                id=chunk_id,
                doc_id=doc_id,
                text=body,
                article=article,
                lang=lang,
                typologies=_dedupe(typologies),
                red_flags=_dedupe(red_flags),
                refers_to=refers_to,
            )
        )

    return doc, records


def parse_file(path: Path, root: Path | None = None) -> list[ChunkRecord]:
    """Read one Markdown file and split it into chunks by article/clause."""
    _, chunks = _parse_document_and_chunks(path, root=root)
    return chunks


def _ensure_knowledge_schema(store: Store, dim: int) -> None:
    if dim <= 0:
        raise ValueError(f"embedder.dim must be positive, got {dim}")
    store.write(
        "CREATE CONSTRAINT chunk_id_key IF NOT EXISTS FOR (c:Chunk) REQUIRE c.id IS NODE KEY"
    )
    store.write(
        "CREATE CONSTRAINT doc_id_key IF NOT EXISTS FOR (d:Document) REQUIRE d.id IS NODE KEY"
    )
    store.write("CREATE INDEX typology_name_idx IF NOT EXISTS FOR (t:Typology) ON (t.name)")
    store.write("CREATE INDEX redflag_code_idx IF NOT EXISTS FOR (rf:RedFlag) ON (rf.code)")
    store.write("CREATE INDEX detector_name_idx IF NOT EXISTS FOR (det:Detector) ON (det.name)")
    store.write(
        f"""
        CREATE VECTOR INDEX chunk_vec IF NOT EXISTS
        FOR (c:Chunk) ON (c.embedding) WITH [c.lang]
        OPTIONS {{
          indexConfig: {{
            `vector.dimensions`: {dim},
            `vector.similarity_function`: 'cosine'
          }}
        }}
        """
    )
    store.write(
        "CREATE FULLTEXT INDEX chunk_ft IF NOT EXISTS FOR (c:Chunk) ON EACH [c.text, c.article]"
    )


def _article_number(article: str | None) -> str | None:
    if not article:
        return None
    m = _ARTICLE_NUM_RE.search(article)
    return m.group(2) if m else None


def _is_subsection(article: str | None) -> bool:
    if not article:
        return False
    return _KHOAN_NUM_RE.search(article) is not None


def _build_refers_to_edges(chunks: list[ChunkRecord]) -> list[dict[str, str]]:
    # Map (article_num, lang) -> primary chunk id, preferring top-level article over subsection.
    primary_by_lang: dict[tuple[str, str], str] = {}
    primary_any: dict[str, str] = {}

    for c in chunks:
        art_num = _article_number(c.article)
        if art_num is None:
            continue
        is_sub = _is_subsection(c.article)
        key = (art_num, c.lang)
        if key not in primary_by_lang or (not is_sub and _is_subsection_id(primary_by_lang[key])):
            primary_by_lang[key] = c.id
        if art_num not in primary_any or (not is_sub and _is_subsection_id(primary_any[art_num])):
            primary_any[art_num] = c.id

    edges: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for c in chunks:
        own_art = _article_number(c.article)
        for ref_num in c.refers_to:
            if own_art == ref_num:
                continue
            target_id = primary_by_lang.get((ref_num, c.lang)) or primary_any.get(ref_num)
            if target_id is None or target_id == c.id:
                continue
            pair = (c.id, target_id)
            if pair not in seen:
                seen.add(pair)
                edges.append({"src": c.id, "dst": target_id})
    return edges


def _is_subsection_id(chunk_id: str) -> bool:
    return "-khoan-" in chunk_id or "-clause-" in chunk_id


def _count_knowledge_graph(store: Store) -> dict[str, int]:
    counts: dict[str, int] = {}
    for label in ("Document", "Chunk", "Typology", "RedFlag", "Detector"):
        rows = store.query(f"MATCH (n:{label}) RETURN count(n) AS n")
        counts[label] = int(rows[0]["n"]) if rows else 0
    for rel in (
        "HAS_CHUNK",
        "NEXT",
        "REFERS_TO",
        "DESCRIBES",
        "DEFINES",
        "HAS_FLAG",
        "DETECTED_BY",
    ):
        rows = store.query(f"MATCH ()-[r:{rel}]->() RETURN count(r) AS n")
        counts[rel] = int(rows[0]["n"]) if rows else 0
    return counts


def _ingest_records(
    store: Store,
    docs: list[DocumentRecord],
    chunks: list[ChunkRecord],
    embedder: Embedder,
    *,
    include_backbone_typology: bool = True,
) -> dict[str, int]:
    dim = int(embedder.dim)
    _ensure_knowledge_schema(store, dim)

    if docs:
        store.write_rows(
            """
            UNWIND $rows AS r
            MERGE (d:Document {id: r.id})
            SET d.title = r.title, d.source = r.source, d.url = r.url, d.lang = r.lang
            """,
            [
                {
                    "id": d.id,
                    "title": d.title,
                    "source": d.source,
                    "url": d.url,
                    "lang": d.lang,
                }
                for d in docs
            ],
        )

    if chunks:
        embeddings = embedder.embed_passages([c.text for c in chunks])
        chunk_rows = [
            {
                "id": c.id,
                "doc_id": c.doc_id,
                "text": c.text,
                "article": c.article or "",
                "lang": c.lang,
                "embedding": emb,
            }
            for c, emb in zip(chunks, embeddings, strict=True)
        ]
        store.write_rows(
            f"""
            UNWIND $rows AS r
            MATCH (d:Document {{id: r.doc_id}})
            MERGE (c:Chunk {{id: r.id}})
            SET c.text = r.text,
                c.article = r.article,
                c.lang = r.lang,
                c.embedding = vector(r.embedding, {dim}, FLOAT32)
            MERGE (d)-[:HAS_CHUNK]->(c)
            """,
            chunk_rows,
        )

    # NEXT edges between consecutive chunks in the same document
    next_rows: list[dict[str, str]] = []
    for prev, curr in pairwise(chunks):
        if prev.doc_id == curr.doc_id:
            next_rows.append({"src": prev.id, "dst": curr.id})
    if next_rows:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Chunk {id: r.src}), (b:Chunk {id: r.dst})
            MERGE (a)-[:NEXT]->(b)
            """,
            next_rows,
        )

    # REFERS_TO edges between articles
    ref_rows = _build_refers_to_edges(chunks)
    if ref_rows:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Chunk {id: r.src}), (b:Chunk {id: r.dst})
            MERGE (a)-[:REFERS_TO]->(b)
            """,
            ref_rows,
        )

    # Collect active typologies, red flags, detectors, and semantic edges
    typology_names: set[str] = set()
    red_flag_codes: set[str] = set()
    detector_names: set[str] = set()
    describes_rows: list[dict[str, str]] = []
    defines_rows: list[dict[str, str]] = []
    has_flag_pairs: set[tuple[str, str]] = set()
    detected_by_pairs: set[tuple[str, str]] = set()

    for c in chunks:
        for t in c.typologies:
            typology_names.add(t)
            describes_rows.append({"chunk_id": c.id, "typology": t})
        for rf in c.red_flags:
            red_flag_codes.add(rf)
            defines_rows.append({"chunk_id": c.id, "code": rf})

    for code in sorted(red_flag_codes):
        spec = RED_FLAGS.get(code)
        if spec is None:
            continue
        if include_backbone_typology:
            typology_names.add(spec.typology)
            has_flag_pairs.add((spec.typology, code))
        elif spec.typology in typology_names:
            has_flag_pairs.add((spec.typology, code))
        if spec.detector is not None:
            detector_names.add(spec.detector)
            detected_by_pairs.add((code, spec.detector))

    if typology_names:
        store.write_rows(
            """
            UNWIND $rows AS r
            MERGE (t:Typology {name: r.name})
            SET t.description = r.description
            """,
            [
                {
                    "name": name,
                    "description": TYPOLOGIES[name].description if name in TYPOLOGIES else "",
                }
                for name in sorted(typology_names)
            ],
        )

    if red_flag_codes:
        store.write_rows(
            """
            UNWIND $rows AS r
            MERGE (rf:RedFlag {code: r.code})
            SET rf.description = r.description
            """,
            [
                {
                    "code": code,
                    "description": RED_FLAGS[code].description if code in RED_FLAGS else "",
                }
                for code in sorted(red_flag_codes)
            ],
        )

    if detector_names:
        store.write_rows(
            """
            UNWIND $rows AS r
            MERGE (det:Detector {name: r.name})
            SET det.cypher_file = r.cypher_file, det.params = r.params
            """,
            [
                {
                    "name": name,
                    "cypher_file": (
                        DETECTORS[name].cypher_file
                        if name in DETECTORS
                        else f"detectors/{name}.cypher"
                    ),
                    "params": json.dumps(
                        DETECTORS[name].params if name in DETECTORS else {}, sort_keys=True
                    ),
                }
                for name in sorted(detector_names)
            ],
        )

    if describes_rows:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (c:Chunk {id: r.chunk_id}), (t:Typology {name: r.typology})
            MERGE (c)-[:DESCRIBES]->(t)
            """,
            describes_rows,
        )

    if defines_rows:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (c:Chunk {id: r.chunk_id}), (rf:RedFlag {code: r.code})
            MERGE (c)-[:DEFINES]->(rf)
            """,
            defines_rows,
        )

    if has_flag_pairs:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (t:Typology {name: r.typology}), (rf:RedFlag {code: r.code})
            MERGE (t)-[:HAS_FLAG]->(rf)
            """,
            [{"typology": t, "code": rf} for t, rf in sorted(has_flag_pairs)],
        )

    if detected_by_pairs:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (rf:RedFlag {code: r.code}), (det:Detector {name: r.detector})
            MERGE (rf)-[:DETECTED_BY]->(det)
            """,
            [{"code": rf, "detector": det} for rf, det in sorted(detected_by_pairs)],
        )

    return _count_knowledge_graph(store)


def _iter_markdown_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for path in sorted(root.rglob("*.md")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.name.lower() == "readme.md":
            continue
        files.append(path)
    return files


def ingest_knowledge(store: Store, root: Path, embedder: Embedder) -> dict[str, int]:
    """Load every Markdown file under `root` (except README.md); return counts per label/edge."""
    docs: list[DocumentRecord] = []
    chunks: list[ChunkRecord] = []
    for md_path in _iter_markdown_files(root):
        doc, file_chunks = _parse_document_and_chunks(md_path, root=root)
        docs.append(doc)
        chunks.extend(file_chunks)
    return _ingest_records(store, docs, chunks, embedder, include_backbone_typology=True)


def ingest_tiny_kg(store: Store, embedder: Embedder) -> dict[str, int]:
    """Populate a minimal in-memory knowledge graph for unit tests (tests/conftest.py).

    Creates 6 chunks (including Vietnamese "chia nhỏ giao dịch", "Điều 27", and a
    REFERS_TO link), 2 typologies (`structuring`, `layering via mule accounts`),
    3 red flags (`RF-STRUCT`, `RF-PASS`, `RF-CYCLE`), and 3 detectors (`structuring`,
    `rapid_pass_through`, `cycle`), with `chunk_vec` and `chunk_ft` indexes.
    """
    docs = [
        DocumentRecord(
            id="law-pcrt-2022/dieu-27.vi",
            title="DRAFT Luật Phòng, chống rửa tiền 2022 (TODO(verify))",
            source="law",
            url="TODO(verify)",
            lang="vi",
        ),
        DocumentRecord(
            id="law-pcrt-2022/dieu-26.vi",
            title="DRAFT Luật Phòng, chống rửa tiền 2022 (TODO(verify))",
            source="law",
            url="TODO(verify)",
            lang="vi",
        ),
        DocumentRecord(
            id="red-flags",
            title="MuleTrace red flag catalogue",
            source="internal",
            url="",
            lang="en",
        ),
        DocumentRecord(
            id="fatf-typologies/structuring.en",
            title="FATF typology summary: structuring (DRAFT)",
            source="fatf",
            url="TODO(verify)",
            lang="en",
        ),
    ]

    chunks = [
        ChunkRecord(
            id="law-pcrt-2022/dieu-27.vi:dieu-27",
            doc_id="law-pcrt-2022/dieu-27.vi",
            article="Điều 27",
            lang="vi",
            text=(
                "Điều 27 (DRAFT TODO(verify)). Các dấu hiệu đáng ngờ trong lĩnh vực ngân hàng: "
                "hành vi chia nhỏ giao dịch dưới ngưỡng báo cáo hoặc ngưỡng xác thực trong "
                "khoảng thời gian ngắn nhằm né tránh kiểm soát."
            ),
            typologies=["structuring"],
            red_flags=["RF-STRUCT"],
            refers_to=[],
        ),
        ChunkRecord(
            id="law-pcrt-2022/dieu-26.vi:dieu-26",
            doc_id="law-pcrt-2022/dieu-26.vi",
            article="Điều 26",
            lang="vi",
            text=(
                "Điều 26 (DRAFT TODO(verify)). Nghĩa vụ báo cáo giao dịch đáng ngờ khi phát hiện "
                "tài khoản trung gian chuyển tiền nhanh theo quy định tại Điều 27."
            ),
            typologies=["layering via mule accounts"],
            red_flags=["RF-PASS"],
            refers_to=["27"],
        ),
        ChunkRecord(
            id="red-flags:RF-STRUCT",
            doc_id="red-flags",
            article="RF-STRUCT: Transfers split just under a threshold",
            lang="en",
            text=(
                "RF-STRUCT: Transfers split just under a threshold. Several transfers slightly "
                "below a reporting or biometric limit within a few hours (chia nhỏ giao dịch)."
            ),
            typologies=["structuring"],
            red_flags=["RF-STRUCT"],
            refers_to=[],
        ),
        ChunkRecord(
            id="red-flags:RF-PASS",
            doc_id="red-flags",
            article="RF-PASS: Rapid pass-through",
            lang="en",
            text=(
                "RF-PASS: Rapid pass-through. Funds leave an account minutes after arrival, "
                "leaving a near-zero balance typical of mule accounts."
            ),
            typologies=["layering via mule accounts"],
            red_flags=["RF-PASS"],
            refers_to=[],
        ),
        ChunkRecord(
            id="red-flags:RF-CYCLE",
            doc_id="red-flags",
            article="RF-CYCLE: Circular flow",
            lang="en",
            text=(
                "RF-CYCLE: Circular flow. Funds move through a loop of intermediary accounts "
                "and return to the originating account."
            ),
            typologies=[],
            red_flags=["RF-CYCLE"],
            refers_to=[],
        ),
        ChunkRecord(
            id="fatf-typologies/structuring.en:structuring",
            doc_id="fatf-typologies/structuring.en",
            article="Structuring typology",
            lang="en",
            text=(
                "Structuring breaks a larger sum into multiple transfers just below a reporting "
                "or verification limit so that individual transactions escape routine triggers."
            ),
            typologies=["structuring"],
            red_flags=[],
            refers_to=[],
        ),
    ]

    return _ingest_records(store, docs, chunks, embedder, include_backbone_typology=False)
