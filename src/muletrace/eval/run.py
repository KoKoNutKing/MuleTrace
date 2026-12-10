"""Run the 25-question eval for vector, hybrid and graph retrievers and print the table
that goes into the README. Reads data/eval/questions.yaml; writes data/eval/results.json."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import yaml

from muletrace.config import DATA_DIR, get_settings
from muletrace.eval.metrics import (
    context_recall,
    evidence_precision_at_k,
    extract_retrieved_ids,
)
from muletrace.graph.embed import E5Embedder, Embedder
from muletrace.graph.store import Store
from muletrace.models import RetrieverName
from muletrace.rag.pipeline import make_retriever

QUESTIONS_PATH = DATA_DIR / "eval" / "questions.yaml"
RESULTS_PATH = DATA_DIR / "eval" / "results.json"
RETRIEVERS: tuple[RetrieverName, ...] = ("vector", "hybrid", "graph")
Q_TYPES: tuple[str, ...] = ("knowledge", "data", "mixed")


def load_questions(path: Path = QUESTIONS_PATH) -> list[dict[str, Any]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    questions = raw.get("questions", []) if isinstance(raw, dict) else []
    return list(questions)


def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def run_eval(
    store: Store,
    embedder: Embedder,
    *,
    questions_path: Path = QUESTIONS_PATH,
    results_path: Path | None = RESULTS_PATH,
    k: int = 8,
) -> dict[str, Any]:
    questions = load_questions(questions_path)
    per_question: list[dict[str, Any]] = []

    for q in questions:
        qid = str(q["id"])
        qtype = str(q["type"])
        qtext = str(q["question"])
        gold_chunks = [str(x) for x in (q.get("gold_chunks") or [])]
        gold_accounts = [str(x) for x in (q.get("gold_accounts") or [])]
        gold_flags = [str(x) for x in (q.get("gold_flags") or [])]
        gold_all = [*gold_chunks, *gold_accounts, *gold_flags]

        entry: dict[str, Any] = {
            "id": qid,
            "type": qtype,
            "lang": str(q.get("lang") or "en"),
            "question": qtext,
            "gold": {
                "chunks": gold_chunks,
                "accounts": gold_accounts,
                "flags": gold_flags,
            },
            "retrievers": {},
        }

        for rname in RETRIEVERS:
            ret = make_retriever(rname, store, embedder)
            t0 = time.perf_counter()
            evidence, _trace = ret.retrieve(qtext, k=k)
            ms = (time.perf_counter() - t0) * 1000.0

            ret_ids = extract_retrieved_ids(evidence)
            rec = context_recall(ret_ids, gold_all)
            prec = evidence_precision_at_k(evidence, gold_chunks, gold_accounts, gold_flags, k=k)
            entry["retrievers"][rname] = {
                "context_recall": round(rec, 4),
                "precision_at_k": round(prec, 4),
                "ms": round(ms, 2),
                "retrieved_ids": [e.id for e in evidence],
            }
        per_question.append(entry)

    summary: list[dict[str, Any]] = []
    by_type: list[dict[str, Any]] = []
    for rname in RETRIEVERS:
        all_rec = [float(row["retrievers"][rname]["context_recall"]) for row in per_question]
        all_prec = [float(row["retrievers"][rname]["precision_at_k"]) for row in per_question]
        all_ms = [float(row["retrievers"][rname]["ms"]) for row in per_question]
        summary.append(
            {
                "retriever": rname,
                "questions": len(per_question),
                "context_recall": round(_mean(all_rec), 4),
                "precision_at_k": round(_mean(all_prec), 4),
                "mean_ms": round(_mean(all_ms), 2),
            }
        )
        for qtype in Q_TYPES:
            sub = [row for row in per_question if row["type"] == qtype]
            sub_rec = [float(row["retrievers"][rname]["context_recall"]) for row in sub]
            sub_prec = [float(row["retrievers"][rname]["precision_at_k"]) for row in sub]
            sub_ms = [float(row["retrievers"][rname]["ms"]) for row in sub]
            by_type.append(
                {
                    "retriever": rname,
                    "type": qtype,
                    "questions": len(sub),
                    "context_recall": round(_mean(sub_rec), 4),
                    "precision_at_k": round(_mean(sub_prec), 4),
                    "mean_ms": round(_mean(sub_ms), 2),
                }
            )

    payload: dict[str, Any] = {
        "k": k,
        "total_questions": len(per_question),
        "summary": summary,
        "by_type": by_type,
        "per_question": per_question,
    }
    if results_path is not None:
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def format_markdown_table(payload: dict[str, Any]) -> str:
    """Format 3-retriever x 3-type results as a Markdown table."""
    by_type = {(r["retriever"], r["type"]): r for r in payload["by_type"]}
    summary = {r["retriever"]: r for r in payload["summary"]}
    header = (
        "| Retriever | Knowledge Recall | Data Recall | Mixed Recall "
        "| Overall Recall | Precision@8 | Mean ms |"
    )
    lines = [
        header,
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for rname in RETRIEVERS:
        s = summary[rname]
        kr = by_type[(rname, "knowledge")]["context_recall"] * 100
        dr = by_type[(rname, "data")]["context_recall"] * 100
        mr = by_type[(rname, "mixed")]["context_recall"] * 100
        ov = s["context_recall"] * 100
        pr = s["precision_at_k"] * 100
        ms = s["mean_ms"]
        lines.append(
            f"| {rname} | {kr:.1f}% | {dr:.1f}% | {mr:.1f}% | {ov:.1f}% | {pr:.1f}% | {ms:.1f} |"
        )
    return "\n".join(lines)


def main() -> None:
    settings = get_settings()
    cfg = settings.section("embedding")
    k = int(settings.section("retrieval").get("k", 8))
    embedder = E5Embedder(
        model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
        query_prefix=str(cfg.get("query_prefix", "query: ")),
        passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
    )
    with Store(settings.store_path, read_only=True) as store:
        payload = run_eval(store, embedder, k=k)
    print(format_markdown_table(payload))


if __name__ == "__main__":
    main()
