# MuleTrace GraphRAG

An end-to-end **GraphRAG assistant for anti-money-laundering (AML) investigators**, built on
[Relate by Neo4j](https://github.com/relatedb/relate) (`relate-db==1.6.0`).

Ask a question in plain English or Vietnamese — for example:

> *"Does account ACC-STRUCT-01 show signs of money laundering, and under which rule?"*

MuleTrace retrieves relevant AML rules, traverses the knowledge graph to find which Cypher
detectors to run (`(RedFlag)-[:DETECTED_BY]->(Detector)`), executes those detectors on the
transaction graph, maps fired findings back to the rules to cite, packs ranked evidence with
stable codes (`[C#]` legal/typology chunk, `[P#]` transaction path, `[S#]` detector stat),
generates a grounded answer, and verifies every citation and account ID in pure Python.

Everything except live LLM prose generation runs locally with **no API key**
(`MULETRACE_PROVIDER=none`).

---

## Quick start

### Judge walkthrough

From the repository root, use the bundled synthetic store and start with the key-free provider.
The first query downloads the local `intfloat/multilingual-e5-small` model if it is missing from
the Hugging Face cache. After that, set `HF_HUB_OFFLINE=1` for an offline run.

```bash
uv sync --locked --python 3.12
MULETRACE_PROVIDER=none uv run streamlit run app/streamlit_app.py
```

In PowerShell, set `$env:MULETRACE_PROVIDER = "none"` before running the Streamlit command
without the Bash environment assignment.

1. In **Chat**, choose the first sample about `ACC-STRUCT-01` with the **vector** retriever.
2. Switch to **graph** and enable **Use configured LLM** to replay the bundled Bedrock answer
   while retrieval and citation checks run locally. Open **S1** for the transfer statistic and
   **C5** for the legal passage.
3. Open **Retrieval inspector** to inspect the eight steps, then open **Graph** and use **Zoom
   to fit**. Try the `V-03` sample to see a multi-hop victim trace.
4. Open **Eval** to compare retrieval methods on the 25-question benchmark.

### Development setup

```bash
# 1. Install dependencies (drop --extra llm for retrieval/eval/template-only usage)
uv sync --extra llm

# 2. (Optional) Rebuild data/muletrace.rl (a pre-built 18.53 MB store is included)
uv run python scripts/build.py

# 3. Launch the Streamlit UI (Chat · Retrieval inspector · Graph · Eval)
uv run streamlit run app/streamlit_app.py

# 4. Or query from the CLI without any API key
MULETRACE_PROVIDER=none uv run muletrace ask \
  "Does account ACC-STRUCT-01 show signs of money laundering, and under which rule?" --no-llm
```

On Windows PowerShell:

```powershell
$env:MULETRACE_PROVIDER="none"
uv run muletrace ask "Does account ACC-STRUCT-01 show signs of money laundering, and under which rule?" --no-llm
```

### Enabling an LLM provider (optional)

Copy `.env.example` to `.env`, install `--extra llm`, and configure one of:
- `MULETRACE_PROVIDER=bedrock` (Amazon Bedrock via Strands Agents). Set
  `MULETRACE_MODEL_ID=global.anthropic.claude-sonnet-5-5`, or provide an inference profile your
  account can invoke. Put your AWS profile name in the local `.env` as `AWS_PROFILE` and set
  `AWS_REGION` for that profile. Configure the credentials in your local AWS credential chain.
- `MULETRACE_PROVIDER=anthropic` (`ANTHROPIC_API_KEY`)
- `MULETRACE_PROVIDER=ollama` (`OLLAMA_HOST`)

To populate `data/cache/answers.json` for the 6 sample questions with live Claude answers:

```bash
uv run python scripts/cache_answers.py
```

---

## Why Relate & where it is used

MuleTrace stores **all three layers in one single embedded Relate file (`data/muletrace.rl`, 18.53 MB)** — no database server, no separate vector store, and no OpenSearch cluster:

| Layer | Nodes & Relationships | Count in `data/muletrace.rl` |
|---|---|---|
| **Knowledge** | `Document` (20), `Chunk` (56), `Typology` (8), `RedFlag` (13), `Detector` (7); `HAS_CHUNK`, `NEXT`, `REFERS_TO`, `DESCRIBES`, `DEFINES`, `HAS_FLAG`, `DETECTED_BY` | 104 nodes, 440 edges |
| **Transactions** | `Account` (5,000), `Person` (5,000), `Device` (4,999), `Phone` (4,999), `IP` (4,999); `SENT` (49,156), `OWNS`, `USES_DEVICE`, `USES_PHONE`, `USES_IP` | 24,997 nodes, 69,156 edges |
| **Case memory** | `Finding` (`finding_vec`), `ABOUT`, `CITES`, `FLAGGED` | Written back on demand |

The architectural bridge that plain vector RAG cannot replicate is **`(RedFlag)-[:DETECTED_BY]->(Detector)`**:
1. Hybrid search (`chunk_vec` + `chunk_ft`) finds candidate knowledge chunks.
2. Graph expansion walks `Chunk -> RedFlag/Typology -> Detector` and `REFERS_TO`/`NEXT` legal references.
3. Cypher detectors (`detectors/*.cypher`) run directly on the same Relate store over `Account`, `SENT`, `Device`, `Phone`, `IP`, and `Person`.
4. Reverse lookup walks fired `Detector <- RedFlag <- Chunk` so every transaction finding cites its exact red flag and legal rule.

### Relate features used

- **Embedded single-file `.rl` bundle** (`data/muletrace.rl`, 18.53 MB) with `read_only=True` concurrent readers and thread-bound connection encapsulated inside `src/muletrace/graph/store.py` (the only module that imports `relate`).
- **384-dim cosine Vector Index with inline pre-filtering** (`CREATE VECTOR INDEX chunk_vec ... WITH [c.lang]`, plus `finding_vec` for case memory).
- **Graph-pattern pre-filtered vector `SEARCH`** (`MATCH (c:Chunk)-[:DESCRIBES]->(:Typology {name: $typology}) SEARCH c IN (VECTOR INDEX chunk_vec ...)`), verified via `EXPLAIN` in `docs/relate-notes.md`.
- **Full-Text Index & `SEARCH` clause** (`CREATE FULLTEXT INDEX chunk_ft FOR (c:Chunk) ON EACH [c.text, c.article]`) supporting Vietnamese diacritics (`"Điều 27"`) without requiring `CALL`, keeping all read queries compatible with `assert_read_only`.
- **`NODE KEY` constraints & range indexes** (`Account.id`, `Chunk.id`, `Document.id`, `Finding.id`, `Typology.name`, `RedFlag.code`, `Detector.name`, identity nodes).
- **Batched `UNWIND $rows AS r` bulk loading** (`Store.write_rows`), verified at 100k `SENT` edges in 13.49s / 20.64 MB in `tests/integration/test_relate_spike.py`.
- **Native Cypher temporal arithmetic** (`duration({hours: $window_h})`, `duration.inSeconds(r1.ts, r2.ts).seconds`) and degree bounds (`COUNT { (n)-[:SENT]-() } <= 200`).
- **Graph visualization** via `relate.viz.to_visualization_graph` (`neo4j-viz`) in the Streamlit Graph tab.

---

## Evaluation (25 gold questions × 3 retrievers)

Measured on `data/muletrace.rl` with `intfloat/multilingual-e5-small` embeddings (`k = 8`) via
`uv run pytest -m eval`, saved in [`data/eval/results.json`](data/eval/results.json).
The 25 questions in [`data/eval/questions.yaml`](data/eval/questions.yaml) (8 knowledge, 8 data,
9 mixed; English & Vietnamese) were frozen before writing any retriever.

| Retriever | Knowledge Recall | Data Recall | Mixed Recall | Overall Recall | Precision@8 | Mean ms |
|---|---:|---:|---:|---:|---:|---:|
| vector | 100.0% | 34.8% | 58.2% | 64.1% | 30.5% | 2216.1 |
| hybrid | 100.0% | 34.8% | 63.7% | 66.1% | 31.5% | 69.9 |
| **graph** | **100.0%** | **100.0%** | **91.3%** | **96.9%** | **51.5%** | **3856.2** |

**Key takeaways & honest trade-offs:**
- **+32.8 percentage points overall context recall** over plain vector RAG (`96.9%` vs `64.1%`) and **+30.8pp** over hybrid search (`66.1%`).
- On **data** and **mixed** questions, vector and hybrid retrievers cannot traverse transactions or run Cypher detectors, so they score 0% on account IDs and transaction paths (their 34.8% data recall comes solely from red-flag codes attached to text chunks).
- **Where GraphRAG loses or trades off:**
  - On pure **knowledge** questions, `hybrid` matches `graph` at **100.0%** recall with much lower latency (**69.9 ms** mean vs **3856.2 ms** for `graph`; note `vector`'s 2216.1 ms mean includes cold-start `E5Embedder` model initialization on `q01`).
  - On multi-article mixed questions (such as `q18`, `q24`, `q25`), adding the verified **Article 28** banking-sector suspicious-signs chunks alongside Article 27 causes `graph` to surface Article 28 chunks within the `k = 8` cap alongside all fired accounts and flags, trading a small fraction of recall against frozen Article 27 gold IDs (`91.3%` mixed recall vs `58.2%` for vector).

---

## Synthetic data & verified knowledge disclosure

- **Transaction graph (`src/muletrace/ingest/synth.py`)**: Because the IBM AML HI-Small Kaggle CSV requires manual Kaggle authentication and is not bundled in `data/raw/`, `data/muletrace.rl` is built from the deterministic synthetic generator (`seed=7`: 5,000 synthetic accounts/persons, 49,156 transfers, 5 demo victims `V-01`..`V-05`, planted ground-truth patterns for all 7 detectors, and 10 clean negative-control accounts). Zero real personal data is used. Dropping an IBM AML CSV into `data/raw/` activates the Polars subgraph cutter in `src/muletrace/ingest/transactions.py`.
- **Knowledge base (`knowledge/`)**:
  - `knowledge/red-flags.md` and `knowledge/red-flags.vi.md` are project-authored red-flag catalogues (13 red flags: 7 detector-backed + 6 knowledge-only).
  - `knowledge/fatf-typologies/*.en.md` are concise own-words summaries linked to official `fatf-gafi.org` publications (never verbatim copied text).
  - `knowledge/law-pcrt-2022/*.md` cover **Vietnam AML Law No. 14/2022/QH15** (Articles 9, 26 — noting Law No. 23/2026/QH16 amendment, 27, and 28) and **SBV Decision No. 2345/QD-NHNN (18/12/2023) & Circular No. 50/2024/TT-NHNN** (explicitly distinguishing the 10M VND biometric rule as an SBV rule, not part of the AML Law).

---

## Development & tests

```bash
uv run pytest                        # unit + integration tests (eval excluded by default)
uv run pytest -m "not integration"   # fast unit + property + UI smoke loop
uv run pytest -m eval                # 25-question eval on data/muletrace.rl
uv run ruff check . && uv run ruff format --check .
uv run mypy                          # strict type-checking on src/muletrace
```

---

## AI tools disclosure

Built with assistance from **Antigravity / Gemini** coding agents for scaffolding, Relate Cypher
spiking, TDD implementation, independent code review, and evaluation wiring. All tests, lint,
strict type checks, and the 25-question retrieval benchmark were executed and verified locally on
Relate 1.6.0.

## License

Code: Apache-2.0 (`LICENSE`). Data: synthetic (or IBM AML under CDLA-Sharing-1.0 when loaded from `data/raw/`, see `data/LICENSE-DATA`).
