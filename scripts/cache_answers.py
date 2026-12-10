"""Generate data/cache/answers.json from live Bedrock/Anthropic answers for the 6 sample questions.

Run by the project owner once AWS credentials / API key are configured in .env:
    uv run python scripts/cache_answers.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from muletrace.config import DATA_DIR, get_settings
from muletrace.rag.pipeline import ask

SAMPLE_QUESTIONS = [
    "Does account ACC-STRUCT-01 show signs of money laundering, and under which rule?",
    "Where did victim V-03's money go?",
    "What is structuring, and does anyone in the data do it?",
    (
        "Does account ACC-PASS-01 behave like a rapid pass-through mule account, "
        "and what typology describes it?"
    ),
    (
        "Investigate account ACC-SHARED-02 for coordinated mule network indicators "
        "and cite the relevant due diligence rule."
    ),
    (
        "Tài khoản ACC-STRUCT-02 có dấu hiệu chia nhỏ giao dịch rửa tiền không "
        "và đối chiếu quy định nào?"
    ),
]


def main(out_path: Path | None = None) -> None:
    settings = get_settings()
    if settings.provider == "none":
        print(
            "MULETRACE_PROVIDER is 'none'. Set MULETRACE_PROVIDER=bedrock (or anthropic/ollama) "
            "in .env before caching live LLM answers.",
            file=sys.stderr,
        )
        raise SystemExit(1)

    target = out_path or (DATA_DIR / "cache" / "answers.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    cached: dict[str, dict[str, object]] = {}
    for q in SAMPLE_QUESTIONS:
        print(f"Querying ({settings.provider}): {q}")
        ans = ask(q, retriever="graph", use_llm=True)
        cached[q] = {
            "retriever": "graph",
            "provider": ans.provider,
            "text": ans.text,
            "citations": [c.model_dump() for c in ans.citations],
            "unverified": ans.unverified,
        }
    target.write_text(json.dumps(cached, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Wrote {len(cached)} cached answers to {target}")


if __name__ == "__main__":
    main()
