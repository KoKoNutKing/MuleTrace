"""Strands agent (design §9). Needs the `llm` extra: `uv sync --extra llm`.

- default ask(): the agent only writes the answer from a fixed evidence pack
- ask(agentic=True): the agent gets the tools from tools.py, max 6 turns; the answer
  still goes through citations.check
Tests use a fake model provider that returns a fixed sequence of tool calls.
"""

from __future__ import annotations

import os
from typing import Any

from muletrace.config import get_settings
from muletrace.graph.embed import Embedder
from muletrace.graph.store import Store
from muletrace.rag.generate import SYSTEM_PROMPT
from muletrace.rag.tools import (
    expand_knowledge_tool,
    expand_network_tool,
    run_detectors_tool,
    search_chunks_tool,
    trace_funds_tool,
)

_BEDROCK_DEFAULT = "global.anthropic.claude-sonnet-5-5"


def build_model(provider: str, model_id: str, region: str, max_tokens: int) -> Any:
    """BedrockModel | AnthropicModel | OllamaModel from strands.models."""
    p = provider.lower().strip()
    env_override = os.getenv("MULETRACE_MODEL_ID", "").strip()
    if p == "bedrock":
        from strands.models.bedrock import BedrockModel

        return BedrockModel(
            model_id=model_id or _BEDROCK_DEFAULT,
            region_name=region,
            max_tokens=max_tokens,
        )
    if p == "anthropic":
        from strands.models.anthropic import AnthropicModel

        resolved = env_override or (
            model_id
            if model_id and not model_id.startswith("global.")
            else "claude-sonnet-4-20250514"
        )
        return AnthropicModel(
            client_args={"api_key": os.getenv("ANTHROPIC_API_KEY", "")},
            model_id=resolved,
            max_tokens=max_tokens,
        )
    if p == "ollama":
        from strands.models.ollama import OllamaModel

        resolved = env_override or (
            model_id if model_id and not model_id.startswith("global.") else "qwen2.5:7b"
        )
        return OllamaModel(
            host=os.getenv("OLLAMA_HOST", "http://localhost:11434"),
            model_id=resolved,
            max_tokens=max_tokens,
        )
    raise ValueError(f"unsupported LLM provider: {provider}")


def build_agent(
    model: Any,
    agentic: bool = False,
    *,
    store: Store | None = None,
    embedder: Embedder | None = None,
    max_turns: int | None = None,
) -> Any:
    """strands.Agent with SYSTEM_PROMPT and, when agentic, the @tool-wrapped tools."""
    from strands import Agent, tool

    if not agentic:
        return Agent(model=model, system_prompt=SYSTEM_PROMPT, callback_handler=None)

    limit = (
        max_turns
        if max_turns is not None
        else int(get_settings().section("llm").get("agentic_max_turns", 6))
    )
    calls = {"count": 0}

    def _guard_turn() -> dict[str, Any] | None:
        calls["count"] += 1
        if calls["count"] > limit:
            return {"error": f"agentic_max_turns ({limit}) reached; finalize answer now."}
        return None

    @tool(name="search_chunks_tool")
    def _search_chunks(text: str, k: int = 5, typology: str | None = None) -> dict[str, Any]:
        """Search AML knowledge chunks using hybrid vector + full-text search."""
        blocked = _guard_turn()
        if blocked is not None:
            return blocked
        return search_chunks_tool(text, k=k, typology=typology, store=store, embedder=embedder)

    @tool(name="expand_knowledge_tool")
    def _expand_knowledge(chunk_ids: list[str]) -> dict[str, Any]:
        """Expand chunk IDs to related RedFlags, Typologies, Detectors, and neighbouring chunks."""
        blocked = _guard_turn()
        if blocked is not None:
            return blocked
        return expand_knowledge_tool(chunk_ids, store=store)

    @tool(name="run_detectors_tool")
    def _run_detectors(detector_names: list[str], account_ids: list[str]) -> dict[str, Any]:
        """Run AML Cypher detectors on the given accounts and their 2-hop neighbours."""
        blocked = _guard_turn()
        if blocked is not None:
            return blocked
        return run_detectors_tool(detector_names, account_ids, store=store)

    @tool(name="trace_funds_tool")
    def _trace_funds(
        victim_id: str, scam_ts: str | None = None, max_hops: int = 5
    ) -> dict[str, Any]:
        """Trace a victim's money forward in time across up to 5 hops."""
        blocked = _guard_turn()
        if blocked is not None:
            return blocked
        return trace_funds_tool(victim_id, scam_ts=scam_ts, max_hops=max_hops, store=store)

    @tool(name="expand_network_tool")
    def _expand_network(account_ids: list[str], depth: int = 1) -> dict[str, Any]:
        """Find accounts sharing a Device, Phone, or IP with the given accounts."""
        blocked = _guard_turn()
        if blocked is not None:
            return blocked
        return expand_network_tool(account_ids, depth=depth, store=store)

    return Agent(
        model=model,
        system_prompt=SYSTEM_PROMPT,
        tools=[
            _search_chunks,
            _expand_knowledge,
            _run_detectors,
            _trace_funds,
            _expand_network,
        ],
        callback_handler=None,
    )
