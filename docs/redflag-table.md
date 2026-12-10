# RedFlag backbone table

Every other part of the project follows this table: knowledge chunks, detectors, graph
edges, eval questions. Change it here first, then everywhere else.

Status of the legal column: **verified** against Vietnam Law on Anti-Money Laundering
No. 14/2022/QH15 (amended by Law No. 23/2026/QH16) and State Bank of Vietnam Decision
No. 2345/QD-NHNN (18/12/2023) & Circular No. 50/2024/TT-NHNN.

| Code | Red flag | Detector (`detectors/*.cypher`) | Typology | Legal basis to cite (verified) | Eval question (id) |
|---|---|---|---|---|---|
| RF-STRUCT | Transfers split just under a threshold | `structuring` | structuring | AML Law 14/2022/QH15 Art. 26 (STR), Art. 27 (general signs), Art. 28 Clause 2 (banking signs); SBV Decision 2345/QD-NHNN & Circular 50/2024/TT-NHNN (10M VND biometric rule) | q01, q02, q09, q17, q18, q21 |
| RF-PASS | Rapid pass-through, near-zero dwell | `rapid_pass_through` | layering via mule accounts | AML Law 14/2022/QH15 Art. 26 (STR), Art. 28 Clause 1 (rapid in/out, near-zero balance) | q05, q10, q19, q25 |
| RF-FANOUT | Fan-out to many new counterparties | `fan_out` | fan-out | AML Law 14/2022/QH15 Art. 26, Art. 28 Clause 2 (small transfers from one to many accounts) | q12, q23 |
| RF-FANIN | Fan-in from many senders | `fan_in` | fan-in | AML Law 14/2022/QH15 Art. 26, Art. 28 Clause 2 (small transfers from many to one account) | q13, q24 |
| RF-SCATTER | Scatter-gather | `scatter_gather` | scatter-gather | AML Law 14/2022/QH15 Art. 26, Art. 28 Clause 2 (funds routed through multiple accounts) | q06, q11, q22 |
| RF-CYCLE | Circular flow back to origin | `cycle` | cycle / round-tripping | AML Law 14/2022/QH15 Art. 26, Art. 28 Clause 2 (multi-account layering / indifference to fees) | q06, q14, q16 |
| RF-SHARED | Shared device, phone or IP | `shared_device` | mule network | AML Law 14/2022/QH15 Art. 9 (CDD Clauses 1–2), Art. 27 Clauses 1–4; SBV Decision 2345/QD-NHNN (new-device login biometrics) | q15, q20, q25 |

Knowledge-only red flags (no detector; answered by text retrieval):
`RF-DORMANT`, `RF-PROFILE`, `RF-CASH`, `RF-CRYPTO`, `RF-NOMINEE`, `RF-OFFSHORE`
(total: 13 red flags, 8 typologies, 7 detectors; see `knowledge/red-flags.md` and
`src/muletrace/ingest/knowledge.py`).
