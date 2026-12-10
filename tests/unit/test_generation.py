"""Unit tests for generation, citation checker, memory write-back, tools, agent, CLI (M5)."""

from __future__ import annotations

import ast
import json
from collections.abc import AsyncGenerator, Callable
from pathlib import Path
from typing import Any

import pytest

from muletrace.cli import main as cli_main
from muletrace.graph.analytics import case_communities, case_pagerank, to_networkx
from muletrace.graph.embed import FakeEmbedder
from muletrace.graph.store import Store, WriteNotAllowedError
from muletrace.models import Answer, Evidence
from muletrace.rag.agent import build_agent
from muletrace.rag.citations import check
from muletrace.rag.context import assign_codes
from muletrace.rag.generate import format_pack, generate, template_answer
from muletrace.rag.memory import similar_findings, write_finding
from muletrace.rag.pipeline import ask
from muletrace.rag.tools import (
    expand_knowledge_tool,
    expand_network_tool,
    run_cypher_tool,
    run_detectors_tool,
    search_chunks_tool,
    trace_funds_tool,
)


def _sample_codes() -> dict[str, Evidence]:
    pack = [
        Evidence(
            id="stat:structuring:ACC-STRUCT-01",
            kind="stat",
            content="Structuring detected on ACC-STRUCT-01: 4 transfers totaling 38,600,000 VND.",
            score=0.9,
            source="detector",
            meta={
                "detector": "structuring",
                "red_flag": "RF-STRUCT",
                "accounts": ["ACC-STRUCT-01"],
            },
        ),
        Evidence(
            id="red-flags:RF-STRUCT",
            kind="chunk",
            content=(
                "MuleTrace red flag catalogue — RF-STRUCT: Transfers split just under a threshold."
            ),
            score=0.8,
            source="graph",
            meta={
                "doc_title": "MuleTrace red flag catalogue",
                "article": "RF-STRUCT",
                "url": "",
                "flags": ["RF-STRUCT"],
            },
        ),
        Evidence(
            id="path:rapid_pass_through:ACC-VIC-01->ACC-PASS-01->ACC-PASS-OUT-01",
            kind="path",
            content="ACC-VIC-01 -> ACC-PASS-01 -> ACC-PASS-OUT-01 (dwell 10 min).",
            score=0.7,
            source="detector",
            meta={
                "detector": "rapid_pass_through",
                "red_flag": "RF-PASS",
                "accounts": ["ACC-VIC-01", "ACC-PASS-01", "ACC-PASS-OUT-01"],
            },
        ),
    ]
    return assign_codes(pack)


# --- Test 11: test_template_answer_has_citations ---


def test_template_answer_has_citations() -> None:
    codes = _sample_codes()
    formatted = format_pack(codes)
    assert "[S1]" in formatted
    assert "[C1]" in formatted
    assert "[P1]" in formatted

    text = template_answer("Does ACC-STRUCT-01 show structuring?", codes)
    assert text.strip()
    citations, unverified = check(text, codes)
    assert unverified == []
    assert len(citations) >= 2
    cited_codes = {c.code for c in citations}
    assert "S1" in cited_codes
    assert "C1" in cited_codes

    # generate with provider='none' dispatches to template_answer
    via_gen = generate("Does ACC-STRUCT-01 show structuring?", codes, provider="none")
    assert via_gen == text


# --- Test 12: test_citation_checker_drops_invalid ---


def test_citation_checker_drops_invalid(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_llm: Callable[[str], str],
) -> None:
    store, _planted = tiny_graph
    codes = _sample_codes()
    raw = fake_llm("prompt")
    citations, unverified = check(raw, codes, store=store)

    cited_codes = {c.code for c in citations}
    # Valid sentences cite [S1] and [C1]
    assert "S1" in cited_codes
    assert "C1" in cited_codes
    # Unknown code [C99] must NEVER appear in valid citations
    assert "C99" not in cited_codes
    # Both the unknown-code sentence and the hallucinated ACC-999999 sentence must be unverified
    assert len(unverified) == 2
    assert any("C99" in s for s in unverified)
    assert any("ACC-999999" in s for s in unverified)

    # Non-CPS unknown codes like [X99] and digit-ending sentences / Điều 27. / Law No. 14/2022/QH15
    edge_text = (
        "Detector finding: Network link shares device with ACC-STRUCT-01. [S1]. "
        "Rule/reference (Điều 27): Điều 27. Suspicious signs under Law No. 14/2022/QH15 [C1]. "
        "Bad code claim [C1] [X99]."
    )
    edge_cits, edge_unv = check(edge_text, codes, store=store)
    assert {c.code for c in edge_cits} == {"S1", "C1"}
    assert len(edge_unv) == 1
    assert "X99" in edge_unv[0]


# --- Test 13: test_finding_written_back_and_reused ---


def test_finding_written_back_and_reused(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_embedder: FakeEmbedder,
) -> None:
    store, planted = tiny_graph
    target = planted["structuring"][0]
    question = f"Does account {target} show signs of money laundering, and under which rule?"

    ans = ask(
        question,
        retriever="graph",
        use_llm=False,
        store=store,
        embedder=fake_embedder,
        write_back=True,
    )
    assert isinstance(ans, Answer)
    assert ans.unverified == []
    assert len(ans.citations) >= 1

    # Verify Finding node + ABOUT/CITES/FLAGGED edges exist in graph
    f_rows = store.query("MATCH (f:Finding) RETURN f.id AS id, f.question AS q")
    assert len(f_rows) == 1
    about_rows = store.query("MATCH (:Finding)-[:ABOUT]->(a:Account) RETURN a.id AS id")
    assert any(r["id"] == target for r in about_rows)
    cites_rows = store.query("MATCH (:Finding)-[:CITES]->(c:Chunk) RETURN c.id AS id")
    assert len(cites_rows) >= 1
    flagged_rows = store.query("MATCH (:Finding)-[:FLAGGED]->(rf:RedFlag) RETURN rf.code AS code")
    assert any(r["code"] == "RF-STRUCT" for r in flagged_rows)

    # Reuse via similar_findings (finding_vec search)
    reused = similar_findings(store, fake_embedder, question, k=3)
    assert len(reused) >= 1
    assert reused[0].source == "memory"
    assert target in reused[0].content or question in reused[0].content

    # Explicit write_finding returns a new unique finding id
    fid2 = write_finding(store, fake_embedder, ans)
    assert fid2 != f_rows[0]["id"]


# --- Tools (no strands import!) & Agent with fake model ---


def test_tools_module_has_no_strands_import() -> None:
    tools_path = Path("src/muletrace/rag/tools.py")
    tree = ast.parse(tools_path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("strands")
        elif isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("strands")


def test_tools_plain_functions(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_embedder: FakeEmbedder,
) -> None:
    store, planted = tiny_graph
    chunks_res = search_chunks_tool("structuring", k=3, store=store, embedder=fake_embedder)
    assert chunks_res["count"] >= 1
    cid = chunks_res["chunks"][0]["id"]

    exp_res = expand_knowledge_tool([cid], store=store)
    assert "detectors" in exp_res

    det_res = run_detectors_tool(["structuring"], planted["structuring"], store=store)
    assert det_res["fired"] == ["structuring"]

    trace_res = trace_funds_tool("V-01", store=store)
    assert trace_res["count"] >= 1

    net_res = expand_network_tool(planted["shared_device"], store=store)
    assert net_res["count"] >= 1

    ok_rows = run_cypher_tool("MATCH (a:Account) RETURN a.id AS id LIMIT 3", store=store)
    assert ok_rows["count"] == 3
    with pytest.raises(WriteNotAllowedError):
        run_cypher_tool("CREATE (:Account {id: 'HACK'})", store=store)


def test_agent_with_fake_model_tool_calls(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_embedder: FakeEmbedder,
) -> None:
    """Verify Strands Agent executes a fixed sequence of tool calls using a fake Model."""
    pytest.importorskip("strands")
    from strands.models import Model

    store, planted = tiny_graph
    target = planted["structuring"][0]

    class FakeToolCallingModel(Model):
        def __init__(self) -> None:
            self.calls = 0
            self.config: dict[str, Any] = {"model_id": "fake-local"}

        def update_config(self, **model_config: Any) -> None:
            self.config.update(model_config)

        def get_config(self) -> Any:
            return self.config

        async def structured_output(self, *args: Any, **kwargs: Any) -> AsyncGenerator[Any, None]:
            raise NotImplementedError
            yield  # pragma: no cover

        async def stream(
            self,
            messages: Any,
            tool_specs: Any = None,
            system_prompt: Any = None,
            **kwargs: Any,
        ) -> AsyncGenerator[dict[str, Any], None]:
            self.calls += 1
            if self.calls == 1:
                # Turn 1: request run_detectors_tool on target account
                yield {"messageStart": {"role": "assistant"}}
                yield {
                    "contentBlockStart": {
                        "start": {
                            "toolUse": {
                                "toolUseId": "call-1",
                                "name": "run_detectors_tool",
                            }
                        }
                    }
                }
                yield {
                    "contentBlockDelta": {
                        "delta": {
                            "toolUse": {
                                "input": json.dumps(
                                    {
                                        "detector_names": ["structuring"],
                                        "account_ids": [target],
                                    }
                                )
                            }
                        }
                    }
                }
                yield {"contentBlockStop": {}}
                yield {"messageStop": {"stopReason": "tool_use"}}
            else:
                # Turn 2: final answer citing evidence
                yield {"messageStart": {"role": "assistant"}}
                yield {
                    "contentBlockDelta": {
                        "delta": {
                            "text": (
                                f"Account {target} triggered structuring [S1]. "
                                "This matches RF-STRUCT [C1]."
                            )
                        }
                    }
                }
                yield {"contentBlockStop": {}}
                yield {"messageStop": {"stopReason": "end_turn"}}

    fake_model = FakeToolCallingModel()
    agent = build_agent(fake_model, agentic=True, store=store, embedder=fake_embedder)
    result = agent(f"Check {target} for structuring.")
    assert fake_model.calls == 2
    assert target in str(result)
    assert "[S1]" in str(result)


def test_cli_ask_no_llm(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_embedder: FakeEmbedder,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    store, planted = tiny_graph
    target = planted["structuring"][0]
    from muletrace.rag import pipeline as pl

    orig_ask = pl.ask

    def _patched_ask(
        question: str,
        retriever: Any = "graph",
        use_llm: bool = True,
        agentic: bool = False,
    ) -> Answer:
        return orig_ask(
            question,
            retriever=retriever,
            use_llm=use_llm,
            agentic=agentic,
            store=store,
            embedder=fake_embedder,
        )

    monkeypatch.setattr(pl, "ask", _patched_ask)
    cli_main(["ask", f"Check {target} for money laundering rules", "--no-llm"])
    out = capsys.readouterr().out
    assert "[S1]" in out or "[C1]" in out
    assert target in out


def test_case_analytics() -> None:
    rows = [
        {"src": "ACC-1", "dst": "ACC-2", "amount": 100.0, "ts": "2026-06-01T09:00:00Z"},
        {"src": "ACC-2", "dst": "ACC-3", "amount": 95.0, "ts": "2026-06-01T09:10:00Z"},
        {"src": "ACC-3", "dst": "ACC-1", "amount": 90.0, "ts": "2026-06-01T09:20:00Z"},
    ]
    g = to_networkx(rows)
    assert g.number_of_nodes() == 3
    assert g.number_of_edges() == 3
    edges = [(r["src"], r["dst"], float(r["amount"])) for r in rows]
    pr = case_pagerank(edges)
    assert len(pr) == 3
    assert abs(sum(pr.values()) - 1.0) < 1e-6
    comms = case_communities(edges)
    assert len(comms) >= 1
    assert set().union(*comms) == {"ACC-1", "ACC-2", "ACC-3"}
