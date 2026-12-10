# Relate 1.6.0 Spike Notes (M0)

Verified against `relate-db==1.6.0` on Windows (Python 3.12) via
`tests/integration/test_relate_spike.py`.

## 1. Vector Index (384 dimensions, cosine) & Pre-filtering

### Index creation
```cypher
CREATE VECTOR INDEX chunk_vec IF NOT EXISTS
FOR (c:Chunk) ON (c.embedding) WITH [c.lang]
OPTIONS {
  indexConfig: {
    `vector.dimensions`: 384,
    `vector.similarity_function`: 'cosine'
  }
}
```
- `WITH [c.lang]` declares filterable properties for inline `WHERE` pre-filtering inside
  `SEARCH`. Filtering on a property not listed in `WITH [...]` raises
  `OperationalError: WrongPropertyForVectorSearchFilter`.
- Storing vectors: `embedding: vector($emb, 384, FLOAT32)` where `$emb` is a 384-element
  `list[float]`.

### Top-k vector search (read-only safe, no `CALL`)
```cypher
MATCH (c:Chunk)
SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
SCORE AS score
RETURN c.id AS id, score
```

### Pre-filtered vector search
1. **Property pre-filter** (requires `WITH [c.lang]` on the index):
```cypher
MATCH (c:Chunk)
SEARCH c IN (
    VECTOR INDEX chunk_vec
    FOR vector($qv, 384, FLOAT32)
    WHERE c.lang = $lang
    LIMIT $k
)
SCORE AS score
RETURN c.id AS id, score
```
2. **Graph-pattern pre-filter** (e.g., chunks of a specific `Typology`):
```cypher
MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology})
SEARCH c IN (VECTOR INDEX chunk_vec FOR vector($qv, 384, FLOAT32) LIMIT $k)
SCORE AS score
RETURN c.id AS id, score
```
- Verified with `LIMIT 1` when closer vectors belong to other typologies: Relate returns the
  matching typology chunk (planner runs `Expand (:Typology)<-[:DESCRIBES]-(c:Chunk), SEARCH`),
  not an empty post-filtered set.
- Add `CREATE INDEX typology_name_idx IF NOT EXISTS FOR (t:Typology) ON (t.name)` to avoid
  `MissingIndex` plan warnings.

## 2. Full-Text Index & Vietnamese Search

### Index creation
```cypher
CREATE FULLTEXT INDEX chunk_ft IF NOT EXISTS
FOR (c:Chunk) ON EACH [c.text, c.article]
```

### Querying (read-only safe, no `CALL`)
```cypher
MATCH (c:Chunk)
SEARCH c IN (FULLTEXT INDEX chunk_ft FOR $q LIMIT $k)
SCORE AS score
RETURN c.id AS id, score
```
- Verified on Vietnamese text with diacritics (`"Điều 27"` returns `law-d27` as top hit).
- **Gotcha**: Lucene syntax characters (such as `:` after a token like `ACC-1042:`,
  parentheses, quotes, `+`, `-`, `*`, `?`, `\`) raise `ProgrammingError` if passed raw.
  Always sanitize natural-language user queries before binding `$q`.

## 3. Keys, Constraints, and Temporal Arithmetic

- `CREATE CONSTRAINT account_id_key IF NOT EXISTS FOR (a:Account) REQUIRE a.id IS NODE KEY`
  is supported (and creates the backing index).
- Python `datetime.datetime` (timezone-aware UTC) binds directly as a Cypher temporal value.
- Temporal math works in pure Cypher without importing `relate` outside `store.py`:
  - `r.ts >= $t0 AND r.ts < $t0 + duration({hours: $window_h})`
  - `duration.inSeconds(r1.ts, r2.ts).seconds` — **important**: use `duration.inSeconds(...)`
    rather than `duration.between(...).seconds`, because `duration.between` reports only the
    sub-day seconds component (rolling over every 24h), whereas `duration.inSeconds` returns
    total signed elapsed seconds across days.

## 4. Bulk Load Benchmark (100,000 `SENT` edges)

Measured via `test_relate_bulk_load_100k_sent_edges` using `Store.write_rows(..., batch=20_000)`
with `2,000` `Account` nodes (with `NODE KEY` on `Account.id`) and `100,000` `SENT` edges:

| Metric | Measured | Budget (design §14) |
|---|---|---|
| Build time (2k nodes + 100k edges) | **13.49 s** | < 60 s |
| On-disk `.rl` file size | **20.64 MB** | < 100 MB |
