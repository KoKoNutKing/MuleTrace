"""Step 7: write the answer from the evidence pack (design §9).

Providers: bedrock (Strands BedrockModel), anthropic, ollama, none (template).
Demo cache: data/cache/answers.json holds real Claude answers for the 6 sample
questions, served with Answer.cached=True when no provider is configured.
"""

from __future__ import annotations

import re
from collections.abc import Callable

from muletrace.config import get_settings
from muletrace.models import Evidence

SYSTEM_PROMPT = """You are MuleTrace, an assistant for anti-money-laundering investigators.
Answer ONLY from the evidence pack below. Every sentence must end with at least one
citation code from the pack, such as [C1], [P2] or [S1]. Never invent codes, account ids,
amounts, dates or article numbers. If the evidence does not answer the question, say so.
Be concise. You support a human decision; you do not decide to freeze accounts."""


def _single_sentence(text: str, max_chars: int = 240) -> str:
    """Flatten whitespace and sentence terminators so one evidence item stays 1 sentence."""
    cleaned = " ".join(text.split())
    if len(cleaned) > max_chars:
        cleaned = cleaned[: max_chars - 1].rsplit(" ", 1)[0].rstrip(".,;: ") + "…"
    # Replace sentence-ending punctuation followed by space/end; preserves decimals (9.5) and IPs.
    cleaned = re.sub(r"[.!?]+(?=\s|$)", ";", cleaned).strip(" ;.")
    return cleaned


def format_pack(codes: dict[str, Evidence]) -> str:
    """Render the pack as '[C1] <title, article>: <text>' lines for the prompt."""
    lines: list[str] = []
    for code, ev in codes.items():
        if ev.kind == "chunk":
            title = str(ev.meta.get("doc_title") or "")
            article = str(ev.meta.get("article") or "")
            url = str(ev.meta.get("url") or "")
            label = ", ".join(part for part in (title, article) if part)
            suffix = f" ({url})" if url else ""
            already_headed = bool(title and ev.content.startswith(title)) or bool(
                label and ev.content.startswith(label)
            )
            if label and not already_headed:
                lines.append(f"[{code}] {label}{suffix}: {ev.content}")
            else:
                lines.append(f"[{code}] {ev.content}{suffix}")
        else:
            lines.append(f"[{code}] {ev.content}")
    return "\n".join(lines)


def template_answer(question: str, codes: dict[str, Evidence]) -> str:
    """No-LLM answer: deterministic sentences built from the pack, each with a citation."""
    if not codes:
        return "No supporting evidence was retrieved for this question."

    stats = [(c, e) for c, e in codes.items() if e.kind == "stat"]
    paths = [(c, e) for c, e in codes.items() if e.kind == "path"]
    chunks = [(c, e) for c, e in codes.items() if e.kind == "chunk"]

    sentences: list[str] = []
    for code, ev in stats[:4]:
        sentences.append(f"Detector finding: {_single_sentence(ev.content)} [{code}].")
    for code, ev in paths[:4]:
        sentences.append(f"Transaction path: {_single_sentence(ev.content)} [{code}].")
    for code, ev in chunks[:4]:
        article = str(ev.meta.get("article") or "").strip()
        prefix = f"Rule/reference ({article}): " if article else "Reference: "
        sentences.append(f"{prefix}{_single_sentence(ev.content)} [{code}].")

    if not sentences:
        first_code, first_ev = next(iter(codes.items()))
        sentences.append(f"{_single_sentence(first_ev.content)} [{first_code}].")

    return " ".join(sentences)


def build_prompt(question: str, codes: dict[str, Evidence]) -> str:
    """Build the grounded user prompt sent to an LLM provider."""
    return (
        f"Question: {question}\n\n"
        f"Evidence pack:\n{format_pack(codes)}\n\n"
        "Answer concisely using ONLY the evidence above. "
        "End every sentence with [C#], [P#], or [S#]."
    )


def generate(
    question: str,
    codes: dict[str, Evidence],
    provider: str,
    *,
    llm_fn: Callable[[str], str] | None = None,
) -> str:
    """Dispatch to the provider; 'none' uses template_answer."""
    if llm_fn is not None:
        return llm_fn(build_prompt(question, codes))
    if not provider or provider == "none":
        return template_answer(question, codes)

    from muletrace.rag.agent import build_agent, build_model

    settings = get_settings()
    llm_cfg = settings.section("llm")
    model = build_model(
        provider=provider,
        model_id=settings.model_id,
        region=settings.region,
        max_tokens=int(llm_cfg.get("max_tokens", 1200)),
    )
    agent = build_agent(model, agentic=False)
    result = agent(build_prompt(question, codes))
    return str(result).strip()
