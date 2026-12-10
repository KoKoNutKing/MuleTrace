# MuleTrace GraphRAG: Technical Design Document

Dec 8, 2026 · @blon · Relate by Neo4j Hackathon · Deadline 09:00 12/12/2026 (Vietnam time)

This is the source of truth for scope and architecture. AGENTS.md summarises the rules
an agent must follow; when they disagree, ask the owner.

## 1. Summary

Version 2 (8/12, 16:10): focus moved to GraphRAG. Domain unchanged (anti-fraud, AML).
Fund tracing became one retrieval source inside the RAG pipeline.

Stack (8/12, 19:30): Strands Agents on AWS Bedrock for the agent · Relate for GraphRAG
(graph, vector, full-text in one `.rl` file) · simple Streamlit UI.

### Decisions to settle before building

1. Relate spike, first 1–2 hours: `CREATE VECTOR INDEX` + `SEARCH` with pre-filter, hybrid
   syntax, loading 100k edges with UNWIND, `.rl` file size, opening the store once in
   Streamlit with `st.cache_resource`.
2. RedFlag backbone table: 7 rows, each with RedFlag, Detector, cited article and eval
   question (docs/redflag-table.md). Everything else follows it.
3. Verify legal citations against the original texts (vbpl.vn or thuvienphapluat.vn).
   The 10M VND biometric threshold is a State Bank of Vietnam rule, not the AML Law.
4. Write the 25 eval questions before the retrievers. Keep the ones GraphRAG loses.
5. Currency: IBM data is multi-currency, mostly USD. The 10M scenario lives on generated
   VND accounts, or uses a fixed exchange rate documented in the README.
6. Language: UI, README and video in English. Knowledge base: Vietnamese originals plus
   English parallels.
7. AWS: enable Anthropic model access, set an AWS Budget alert, cap `max_tokens`, pin
   `strands-agents`.
8. Cached demo mode: real Claude answers for the 6 sample questions in
   `data/cache/answers.json`, clearly labelled as cached.
9. Cut order if late: `--agentic`, MCP, `.rl` export, Finding write-back. Never cut:
   GraphRAG pipeline, inspector, eval, README.

MuleTrace is a GraphRAG Q&A assistant for AML investigators. Users ask in natural
language ("Does ACC-1042 show signs of laundering, under which article?", "Where did
victim V-07's money go and what rule does that break?"). Answers cite two kinds of
evidence: legal text chunks and concrete transaction paths.

Difference from plain RAG: knowledge and data live in the same Relate graph. Text chunks
(AML Law 2022, FATF typologies, suspicious-sign lists) link to Typology and RedFlag. Each
RedFlag links to a Detector, a Cypher query that runs on the transaction graph. Retrieving
a legal chunk lets the system check whether the sign actually occurs in the data; from a
suspicious pattern the system finds the matching legal basis.

Everything runs embedded in Python with Relate. Retrieval and evidence work without an
API key. With a Claude key the system writes natural answers with citations. The system
measures how much GraphRAG beats vector-only RAG on a gold question set.

## 2. Context and problem

- Fraudsters move money through 3–5 layers of mule accounts in minutes, then cash out or
  buy crypto. Manual tracing across banks takes hours.
- Vietnam: nearly 1,000 fraud cases in H1 2026; the SBV system flagged over 668,000
  accounts; on 6/11/2026 the Ministry of Public Security announced it is studying a pilot
  fraud-flow tracing system (VietNamNet).
- US: mule accounts moved about USD 48.9B in 2025; reports up 168% (FedPayments
  Improvement).
- Banks spend 10–15% of staff on KYC/AML; agentic AI estimated to cut 30–70% of handling
  time; alert triage is the first use case (McKinsey).

An investigator's question has two halves: "what does the data show" and "what does the
rule say". Vector RAG answers the second but cannot see money flow. Pure SQL/graph answers
the first but cannot cite a basis. GraphRAG joins both in one retrieval.

## 3. Goals and non-goals

Goals:
1. Answer natural questions about accounts, cases and rules. Every claim cites a Chunk
   (text) or a Path (transactions).
2. Retrieval combines three sources: hybrid search (vector + full-text) on text, knowledge
   graph expansion, and transaction-graph queries via Detectors.
3. On the 25-question eval: GraphRAG context recall at least 25 percentage points above
   vector-only RAG; citation precision at least 90%.
4. A Retrieval inspector shows what each step retrieved.
5. Store questions and conclusions as Finding nodes for reuse.
6. A judge can clone and run in under 5 minutes. Retrieval, evidence and retrieval eval
   need no API key.

Non-goals: real-time monitoring or bank-wide scoring; ML/GNN training; multi-user, auth;
real customer data.

## 4. Users and stories

Primary user: fraud investigator at a bank or e-wallet, or a cybercrime officer.

- US1: "Does account X show laundering signs, under which article?" Data signs + article.
- US2: "Where did victim V's money go?" Paths with amount and time per hop.
- US3: "What is structuring, does anyone in the data do it?" From a legal concept to cases.
- US4: Why did the system conclude this: what it retrieved.
- US5: Export a cited case report and a `.rl` with the evidence subgraph.
- US6 (judge): clone, run one command, ask a sample question, see GraphRAG vs vector RAG.

## 5. Architecture

```
Streamlit: Chat · Retrieval inspector · Graph · Eval
        ▼
GraphRAG pipeline (muletrace.rag)
 1. Query analyzer   : entities (accounts, amounts, dates) and intent
 2. Seed retrieval   : hybrid search on Chunk + Account lookup by id
 3. Graph expansion  : Chunk → Typology/RedFlag → Detector; Account → trace / shared ids
 4. Detector run     : run the RedFlag's Cypher on the accounts
 5. Context builder  : rank, pack evidence with codes [C1] [P1] [S1]
 6. Generator        : Claude (with key) or template
 7. Citation checker : drop claims without a valid citation
 8. Write-back       : store Finding in the graph
        ▼
Relate (relate-db, in-process) · data/muletrace.rl
 Knowledge  : Document, Chunk, Typology, RedFlag, Detector
 Transactions: Account, SENT, Device, Phone, IP, Person
 Case layer : Case, Finding
 Indexes    : vector + full-text on Chunk, vector on Finding
```

Built once by `scripts/build.py`: legal texts + FATF → chunks → embeddings → typology links;
IBM AML HI-Small → subgraph → synthetic identities → victims.

| Component | Responsibility | Notes |
|---|---|---|
| ingest/knowledge.py | Read Markdown, chunk by article, embed, link Chunk to Typology/RedFlag from front matter | ~40–60 chunks |
| ingest/transactions.py | Cut IBM subgraph, overlay identities, add victims | |
| graph/store.py | Wrap Relate, parameterised Cypher, result limits | Only place that calls Relate |
| rag/analyzer.py | Regex entities, rule-based intent (knowledge, data, mixed), Claude if key | Works without key |
| rag/retrievers.py | VectorRetriever, HybridRetriever, GraphRetriever: `retrieve(q) -> list[Evidence]` | Compared in eval |
| rag/detectors.py | structuring, rapid pass-through, fan-out, fan-in, scatter-gather, cycle, shared device | One .cypher each |
| rag/context.py | RRF ranking, token budget, citation codes | |
| rag/generate.py | Claude with evidence pack, citations mandatory; template without key | |
| rag/citations.py | Every code exists in the pack, every account id exists in the graph | Anti-hallucination |
| eval/ | 25 gold questions, three retrievers, metrics | Retrieval metrics need no key |
| app/ | Streamlit chat, inspector, graph, eval table | |

### GraphRAG flow for one question

"Does ACC-1042 show laundering signs, under which article?"
1. Analyzer: entity ACC-1042, intent mixed.
2. Seed: hybrid search returns chunks on suspicious signs; Account {id:'ACC-1042'} found.
3. Knowledge expansion: Chunk → RedFlag → Detector gives detectors, e.g. structuring and
   rapid pass-through.
4. Detector run on ACC-1042 and 2-hop neighbours, e.g. 7 transfers of 9.5–9.9M in 3 hours;
   money out within 15 minutes of arriving.
5. Data expansion: for fired detectors go Detector → RedFlag → Chunk to get the article;
   RedFlag → Typology to name the typology.
6. Context builder: RRF, evidence pack: [C3] AML Law article, [P1] path, [S1] stats.
7. Generator writes the answer, every sentence cited.
8. Citation checker and write-back: Finding linked to Account and Chunks used.

Steps 3–5 are the key: text triggers data queries, data leads back to text.

## 6. Data model

Knowledge layer:

| Node | Properties |
|---|---|
| Document | id, title, source (law, FATF, internal), url, lang |
| Chunk | id, text, article, embedding (384), lang |
| Typology | name, description |
| RedFlag | code, description |
| Detector | name, cypher_file, params |

| Relationship | Meaning |
|---|---|
| (Document)-[:HAS_CHUNK]->(Chunk), (Chunk)-[:NEXT]->(Chunk) | Document structure, adjacent chunks |
| (Chunk)-[:DESCRIBES]->(Typology) | Chunk describes a typology |
| (Chunk)-[:DEFINES]->(RedFlag) | Chunk defines a red flag |
| (Chunk)-[:REFERS_TO]->(Chunk) | Article cites another article |
| (Typology)-[:HAS_FLAG]->(RedFlag) | Typology's signs |
| (RedFlag)-[:DETECTED_BY]->(Detector) | Query that checks the sign |

Transaction layer: Account, (Account)-[:SENT {amount, ts, format}]->(Account), Device,
Phone, IP, Person.

Case layer: Finding {question, answer, embedding, created_at};
(Finding)-[:ABOUT]->(Account), -[:CITES]->(Chunk), -[:FLAGGED]->(RedFlag);
Case, (Case)-[:HAS_FINDING]->(Finding).

Indexes: vector `chunk_vec` and full-text `chunk_ft` on Chunk, vector `finding_vec` on
Finding, key on Account.id. Vector search uses SEARCH with pre-filtering (e.g. only chunks
of one Typology). Storage: one `.rl` file (one file to open, case files shareable, no
server); Markdown mode does not fit tens of thousands of edges.

## 7. Data pipeline

A. Knowledge base (most important):
1. Sources: AML Law 2022 and guidance (legal texts are not copyright-protected under the
   IP Law), FATF typology material (summarised in own words with links), own red-flag list.
2. Markdown in `knowledge/` with front matter: source, url, article, typologies, red_flags.
   Front matter creates DESCRIBES and DEFINES edges. Vietnamese and English versions.
3. Chunk by article/clause, 100–300 words. NEXT and REFERS_TO ("theo quy định tại Điều X").
4. Embeddings: intfloat/multilingual-e5-small (384, offline, Vietnamese).
5. Target: 40–60 chunks, 8 typologies, 12–15 red flags, 7 detectors.

B. Transaction graph: cut 50–100k edges from IBM AML HI-Small, synthetic identities,
5 demo victims, near-10M transfers for Vietnamese structuring.

C. Build: `scripts/build.py` loads both layers into `data/muletrace.rl`, creates indexes,
checks counts. The result is committed with LICENSE-DATA (CDLA-Sharing). Fallback if IBM
is unavailable: `ingest/synth.py` generates the 8 typologies.

## 8. Pipeline API

| Function | Parameters | Returns |
|---|---|---|
| ask | question, retriever (vector, hybrid, graph), use_llm | Answer {text, citations, evidence_pack, trace} |
| retrieve | question, retriever, k | list[Evidence {id, kind (chunk, path, stat), content, score, source}] |
| search_chunks | text, k, typology (optional pre-filter) | Chunks with vector, full-text and RRF scores |
| expand_knowledge | chunk_ids | RedFlag, Typology, Detector, adjacent and referenced chunks |
| run_detectors | detector_names, account_ids, window_h | Per-detector results with paths or stats |
| trace_funds | victim_id, scam_ts, max_hops, max_dwell_h | Money paths |
| expand_network | account_ids, depth | Accounts sharing identifiers |
| export_case | case_id | `.rl` with evidence subgraph and cited chunks |

`ask` and `retrieve` both return `trace` (shown by the inspector). `run_cypher` rejects
CREATE, MERGE, SET, DELETE, REMOVE, DROP and writing CALLs.

Core queries: see `src/muletrace/graph/queries/` and `detectors/structuring.cypher`.
trace_funds, expand_network, scatter-gather and cycle were tested on Relate 1.6 in v1.

RRF: each source (vector, full-text, graph expansion, detector) gives a ranked list;
score = sum of 1 / (60 + rank) over sources containing the item, times an intent weight
(data questions weight detectors and paths higher). Pack limit about 3,000 tokens.

Citation format: [C#] chunk (document, article, link); [P#] transaction path
(ACC-1 → ACC-2 (9.8M, 10:02) → ...); [S#] detector statistic. Sentences without a valid
citation are labelled "unverified" in the UI.

## 9. Generation, agent and memory

Decision (8/12, 19:30): models via Amazon Bedrock, agent built with Strands Agents. Strands
is only for the agent; the GraphRAG pipeline stays plain Python, testable and measurable.

- Model: Claude Sonnet 5.5 on Bedrock, inference profile
  `global.anthropic.claude-sonnet-5-5`. Nearest region is Singapore (ap-southeast-1), only
  via the global profile; otherwise us-west-2. `MULETRACE_MODEL_ID`, `AWS_REGION`.
- `MULETRACE_PROVIDER`: bedrock (default for the owner), anthropic (ANTHROPIC_API_KEY),
  ollama, none (template). Judges without AWS can still run.
- Agent tools: search_chunks, expand_knowledge, run_detectors, trace_funds, expand_network
  wrapped with Strands `@tool`, compact JSON.
- Default `ask`: fixed pipeline builds the pack, the agent only writes the answer. Stable,
  used for eval and video. `ask --agentic`: the agent gets the tools, max 6 turns; the
  answer still goes through the citation checker. First thing to cut.
- Embeddings stay local (multilingual-e5-small), not Bedrock: the committed `.rl` holds
  the vectors and questions must use the same model.
- No Bedrock Knowledge Bases, OpenSearch or AgentCore: they would replace Relate.
- Stretch: `relate serve --mcp` + Strands MCPClient.
- Tests: tools are plain functions; the agent is tested with a fake model provider
  returning a fixed sequence of tool calls.

## 10. UI (Streamlit)

Chat with 6 sample questions, clickable citations, retriever switch (vector, hybrid,
graph). Retrieval inspector: per-step table and a small graph Chunk → RedFlag → Detector →
Account (most important screen for the video). Graph: evidence subgraph via relate.viz.
Eval: three retrievers on 25 questions. Export: Markdown report and case.rl.

## 11. Tech stack

Python 3.11+, uv, relate-db 1.6, sentence-transformers + multilingual-e5-small, Bedrock
Claude Sonnet 5.5, strands-agents 1.69, boto3, networkx, pydantic v2, python-frontmatter,
markdown-it-py, streamlit + neo4j-viz, polars, pytest + pytest-cov + hypothesis, ruff,
mypy, GitHub Actions (provider none). No LangChain or LlamaIndex.

## 13. Testing (TDD)

Red, green, refactor. Fixtures: tiny_kg, tiny_tx, demo_store, fake_llm (see
tests/conftest.py).

| Layer | Scope | When |
|---|---|---|
| Unit | retrieval functions, detectors, fusion, citation checker | every save |
| Property | hypothesis: RRF order-independent, pack within budget | every push |
| Integration | real ingest into Relate, `ask` in template mode | every push |
| Eval | 25 questions on demo_store | before submission |
| Smoke UI | Streamlit AppTest | before submission |

Eval set: 8 knowledge, 8 data, 9 mixed; each with gold_chunks, gold_accounts, gold_flags.
Metrics: context recall, precision@k, citation precision (with LLM), latency.

Test order:
1. test_store_roundtrip
2. test_chunker_splits_by_article
3. test_frontmatter_creates_edges
4. test_vector_and_fulltext_search ("chia nhỏ giao dịch" → structuring chunk in top 3)
5. test_rrf_fusion
6. test_expand_knowledge_reaches_detectors
7. test_detector_structuring, _pass_through, _cycle, _shared_device on tiny_tx
8. test_reverse_lookup_cites_law
9. test_context_pack_budget_and_ids
10. test_graph_retriever_beats_vector_on_mixed
11. test_template_answer_has_citations
12. test_citation_checker_drops_invalid (fake_llm)
13. test_finding_written_back_and_reused
14. test_eval_thresholds (GraphRAG recall ≥ vector + 25 points)

Coverage target 80% for graph/ and tools.

## 14. Performance and limits

~100k edges fit in RAM; `.rl` expected tens of MB (< GitHub's 100 MB). Avoid path
explosion: 5 hops max, time window, minimum amount, LIMIT 500, stop at degree > 200.
One writable process per store: UI and MCP never open the same file for writing; MCP
read-only; export_case writes a separate file. No PageRank/communities in Relate: use
networkx on the case subgraph.

## 15. Security, privacy, licences

No real data; synthetic names and phones, documented in README. No keys in git
(.env.example only). Code Apache-2.0; IBM-derived data CDLA-Sharing-1.0. The tool supports
humans; freezing decisions stay with people.

## 16. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| Knowledge base takes longer | High | Cap MVP at 40 chunks, prioritise articles tied to the 7 detectors |
| FATF copyright | Medium | Summarise only, link sources |
| Judges without key miss generation | Medium | Template mode, inspector, eval, cached answers |
| Weak Vietnamese embeddings | Low | Multilingual model + full-text + English parallels |
| IBM data unavailable | Low | Own generator |
| Slow queries / path explosion | Medium | Hop limit, time window, LIMIT, supernode cut |
| Solo schedule slip | High | Cut agentic, then Finding write-back, then .rl export |

## 17. Schedule (Vietnam time)

| When | Work | Tests green |
|---|---|---|
| Tue 8/12 evening | Devpost, repo, skeleton, store.py, first 15 chunks, download IBM | 1–3 |
| Wed 9/12 | Knowledge base (40+ chunks), embeddings, indexes, hybrid search, RRF; transactions, 7 detectors | 4–8 |
| Thu 10/12 | GraphRetriever, context builder, generator, citation checker, chat + inspector | 9–12 |
| Fri 11/12 morning | 25 eval questions, compare retrievers, Finding write-back, .rl export | 13–14 |
| Fri 11/12 afternoon | README with eval table, screenshots, clean-clone test, video | all |
| Fri 11/12 before 22:00 | Submit on Devpost | |

## 18. Judging criteria

| Criterion | Points | How MuleTrace meets it |
|---|---|---|
| Relate and connected context | 30 | One store with graph, vector and full-text; two-way retrieval between text and data; GraphRAG vs vector table |
| Functionality and polish | 25 | End-to-end cited Q&A, inspector, eval, tests, CI |
| Usefulness | 20 | Investigators need data evidence and legal basis; real Vietnamese context |
| Documentation and reproducibility | 15 | One command, committed store, core needs no key, reproducible eval |
| Creativity | 10 | RedFlag → Detector makes law "executable"; Finding memory |

## 19. Submission checklist

- [ ] Public repo, topics `relate` and `relate-neo4j-hackathon`, Apache-2.0
- [ ] README: how and why Relate is used, single-file `.rl` mode, Relate features used
- [ ] `data/muletrace.rl` and `cases/demo-1.rl` committed
- [ ] 1–2 minute video on YouTube (public or unlisted)
- [ ] Declare AI tools used (including coding assistants) and the IBM data source
- [ ] State the model and where to put credentials; never commit keys
- [ ] Fresh clone following the README works
