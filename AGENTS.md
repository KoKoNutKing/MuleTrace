# AGENTS.md

Guide for coding agents (Claude Code, Codex, Kiro, Gemini) working in this repo.
Read this first, then `docs/design.md` for the section you are touching.

## What this is

MuleTrace: a GraphRAG Q&A assistant for anti-money-laundering investigators, built for
the Relate by Neo4j Hackathon. **Deadline: 12/12/2026 09:00 Vietnam time (UTC+7).**
Solo owner. Scope and architecture: `docs/design.md`. The RedFlag backbone that ties
knowledge, detectors and eval together: `docs/redflag-table.md`.

One Relate store (`data/muletrace.rl`) holds three layers:
- knowledge: Document, Chunk, Typology, RedFlag, Detector (+ vector and full-text indexes)
- transactions: Account, SENT, Person, Phone, Device, IP
- cases: Finding, Case

The core idea to protect: `(RedFlag)-[:DETECTED_BY]->(Detector)`. Retrieved legal text
triggers Cypher detectors on the data, and fired detectors lead back to the text to cite.

## Commands

```
uv sync --extra llm          # install (drop --extra llm for retrieval-only work)
uv run pytest                # unit + integration (eval is excluded by default)
uv run pytest -m "not integration"   # fast loop
uv run pytest -m eval        # 25-question eval on data/muletrace.rl
uv run ruff check . && uv run ruff format --check .
uv run mypy                  # strict on src/muletrace
uv run python scripts/build.py      # rebuild data/muletrace.rl
uv run streamlit run app/streamlit_app.py
uv run muletrace ask "..." --no-llm
```

A `Makefile` has the same targets (`make test`, `make eval`, `make demo`...). On Windows
without `make`, use the `uv run` lines.

Run `pytest`, `ruff` and `mypy` before saying a task is done. CI runs the same with
`MULETRACE_PROVIDER=none`.

## Map

| Path | What lives there |
|---|---|
| `src/muletrace/models.py` | Evidence, Analysis, TraceStep, Citation, Answer |
| `src/muletrace/config.py` | `config.toml` + `.env` → `Settings`; repo paths |
| `src/muletrace/graph/store.py` | `Store`: the **only** code that imports `relate` |
| `src/muletrace/graph/queries/*.cypher` | Pipeline queries, loaded with `load_query(name)` |
| `src/muletrace/graph/embed.py` | `E5Embedder` (real), `FakeEmbedder` (tests) |
| `src/muletrace/ingest/` | knowledge, transactions, synth fallback |
| `src/muletrace/rag/` | analyzer → retrievers → detectors → context → generate → citations → memory; `pipeline.py` is the public API |
| `src/muletrace/rag/tools.py` / `agent.py` | Plain tool functions / Strands wrapper |
| `src/muletrace/eval/` | metrics and the 3-retriever comparison |
| `detectors/*.cypher` | One query per detector; names match `rag/detectors.py:DETECTORS` |
| `knowledge/` | Markdown + front matter; format in `knowledge/README.md` |
| `data/eval/questions.yaml` | 25 gold questions |
| `app/streamlit_app.py` | UI |
| `tests/` | `unit/`, `integration/`, `eval/`, `fixtures/`, `conftest.py` |

Stubs raise `NotImplementedError` and their docstrings point to the design section.

## Rules

### Relate
- Only `graph/store.py` imports `relate`. Everything else goes through `Store`.
- Relate connections are **thread-bound** (`relate.threadsafety == 1`). `Store` owns its
  connection on one worker thread; never hand the raw connection to other code, and never
  open a second connection to the same store for writing (single-writer lease). Readers
  use `Store(path, read_only=True)`.
- Always parameterise (`$name`), never format values into Cypher strings.
- Bulk loads: `Store.write_rows` with `UNWIND $rows AS r ...`, tens of thousands per batch.
- Read paths (`Store.query`, the agent's `run_cypher`) go through `assert_read_only`.
- Bound every traversal: ≤ 5 hops, a time window, `LIMIT 500`, skip nodes of degree > 200.
- Relate is new and its Cypher dialect may differ from Neo4j (vector index, `SEARCH`,
  full-text). Do not guess syntax: read the docs first, and write a failing test that
  runs the query on a real in-memory store. Docs:
  - the agent skill bundled in the wheel, read it first:
    `.venv/Lib/site-packages/relate/.agents/skills/relate/SKILL.md`
    (on Linux/macOS: `.venv/lib/python3.*/site-packages/relate/.agents/skills/relate/SKILL.md`)
  - https://github.com/relatedb/relate/blob/main/docs/reference/python-library.md
  - https://github.com/relatedb/relate/blob/main/docs/limitations.md

### Retrieval and generation
- The pipeline is plain Python. Strands is used only in `rag/agent.py`; `tools.py` must
  not import `strands`, so everything except the agent runs without the `llm` extra.
- Everything except generation must work with `MULETRACE_PROVIDER=none`: analyzer,
  retrieval, detectors, packing, template answers, citation check, eval metrics.
- Embeddings are local `multilingual-e5-small`, with `"query: "` / `"passage: "` prefixes.
  Never switch to a cloud embedding: the committed `.rl` holds the vectors.
- Every evidence item has a stable `id`; citation codes are `C#` (chunk), `P#` (path),
  `S#` (stat), unique per pack, assigned in `context.assign_codes`.
- The citation checker is code, never an LLM. An answer with an unknown code or an
  account id not in the graph must be caught.
- No LangChain, LlamaIndex, Bedrock Knowledge Bases, OpenSearch or AgentCore: they would
  replace Relate, which is the judged feature.

### Eval integrity
- `data/eval/questions.yaml` is written before the retrievers. Do not edit gold answers
  to match outputs, and do not tune code against individual eval questions. If a gold
  answer is wrong, stop and ask the owner.
- Keep the questions GraphRAG loses. Report numbers as measured.
- Never hard-code ids from the eval set (e.g. `ACC-1042`) in `src/`.

### Knowledge content
- Do not write or "fill in" legal text, article numbers or thresholds from memory. Legal
  content comes from the owner, verified against vbpl.vn / thuvienphapluat.vn. If a
  chunk needs an article you do not have, leave a clear `TODO(verify)` and say so.
- FATF material is summarised, never copied. Always keep the source URL.
- The 10M VND biometric threshold is an SBV rule, not the AML Law.

### Data and secrets
- No real personal data. Generated identities only.
- Never commit `.env`, keys or tokens. Config goes in `config.toml`, secrets in `.env`.
- Raw IBM files go in `data/raw/` (git-ignored). Keep `data/muletrace.rl` under 100 MB.

### Code style
- Python 3.11+, type hints everywhere, `mypy --strict` clean on `src/`.
- Pydantic models in `models.py` for anything crossing module boundaries.
- Small pure functions; side effects at the edges (store, LLM, files).
- English for code, comments, UI, README. Vietnamese is fine in `knowledge/` and docs.

## Workflow: TDD

Red, green, refactor. Write the failing test, run it and see it fail, write the minimum
code, refactor. Follow the test order in `docs/design.md` §13:

1. test_store_roundtrip ✅ (done, `tests/unit/test_store.py`)
2. test_chunker_splits_by_article
3. test_frontmatter_creates_edges
4. test_vector_and_fulltext_search
5. test_rrf_fusion (+ hypothesis properties)
6. test_expand_knowledge_reaches_detectors
7. test_detector_structuring / _pass_through / _cycle / _shared_device on `tiny_tx`
8. test_reverse_lookup_cites_law
9. test_context_pack_budget_and_ids
10. test_graph_retriever_beats_vector_on_mixed
11. test_template_answer_has_citations
12. test_citation_checker_drops_invalid
13. test_finding_written_back_and_reused
14. test_eval_thresholds

Fixtures `tiny_kg`, `tiny_tx`, `demo_store`, `fake_llm` are described in
`tests/conftest.py`; add each when the first test needs it. Unit tests use
`Store(":memory:")` and `FakeEmbedder`; they must not download models or call the network.
Mark slower tests `@pytest.mark.integration`, live-LLM tests `@pytest.mark.llm`.

## Priorities when time runs out

Cut in this order: `--agentic` mode, MCP, `.rl` case export, Finding write-back.
Never cut: the GraphRAG pipeline, the retrieval inspector, the eval, the README.

## Before you finish a task

- Tests, ruff and mypy pass.
- No new dependency without a reason; if added, `uv add` it so `uv.lock` updates.
- If you changed a query, a detector name, a red flag code or the data model, update
  `docs/redflag-table.md` / `docs/design.md` in the same change.
- Say what you verified and what you did not.
