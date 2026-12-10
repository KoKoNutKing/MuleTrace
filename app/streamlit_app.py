"""MuleTrace UI (design §10): Chat · Retrieval inspector · Graph · Eval.

Run: uv run streamlit run app/streamlit_app.py
"""

from __future__ import annotations

import json
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from muletrace.config import DATA_DIR, get_settings
from muletrace.graph.analytics import case_pagerank
from muletrace.graph.embed import E5Embedder, Embedder
from muletrace.graph.store import Store
from muletrace.models import Answer, RetrieverName
from muletrace.rag.context import assign_codes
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

RESULTS_PATH = DATA_DIR / "eval" / "results.json"


@st.cache_resource
def get_store() -> Store | None:
    """One read-only store for all sessions. Store owns its own thread (Relate is thread-bound)."""
    path = get_settings().store_path
    if not path.exists():
        return None
    return Store(path, read_only=True)


@st.cache_resource
def get_embedder() -> Embedder:
    cfg = get_settings().section("embedding")
    return E5Embedder(
        model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
        query_prefix=str(cfg.get("query_prefix", "query: ")),
        passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
    )


def _extract_entities_from_answer(answer: Answer) -> tuple[list[str], list[str], list[str]]:
    chunks: list[str] = []
    flags: list[str] = []
    accounts: list[str] = []
    for ev in answer.evidence_pack:
        if ev.kind == "chunk" and ev.id not in chunks:
            chunks.append(ev.id)
        for key in ("red_flag", "flag"):
            v = ev.meta.get(key)
            if isinstance(v, str) and v and v not in flags:
                flags.append(v)
        fl = ev.meta.get("flags")
        if isinstance(fl, list):
            for item in fl:
                s = str(item)
                if s and s not in flags:
                    flags.append(s)
        accs = ev.meta.get("accounts")
        if isinstance(accs, list):
            for item in accs:
                s = str(item)
                if s and s not in accounts:
                    accounts.append(s)
    return chunks, flags, accounts


def _build_chain_dot(answer: Answer) -> str:
    """Build a compact Graphviz DOT diagram: Chunk -> RedFlag -> Detector -> Account."""
    lines = [
        "digraph G {",
        "  rankdir=LR;",
        '  node [shape=box, style="rounded,filled", fontname="Helvetica", fontsize=10];',
    ]
    seen_nodes: set[str] = set()
    seen_edges: set[tuple[str, str, str]] = set()

    def _add_node(nid: str, label: str, fill: str) -> None:
        if nid not in seen_nodes:
            seen_nodes.add(nid)
            safe = label.replace('"', "'")
            lines.append(f'  "{nid}" [label="{safe}", fillcolor="{fill}"];')

    def _add_edge(u: str, v: str, label: str) -> None:
        if (u, v, label) not in seen_edges:
            seen_edges.add((u, v, label))
            lines.append(f'  "{u}" -> "{v}" [label="{label}", fontsize=9];')

    for ev in answer.evidence_pack:
        if ev.kind == "chunk":
            c_node = f"chunk:{ev.id}"
            art = str(ev.meta.get("article") or ev.id)[:28]
            _add_node(c_node, f"Chunk\\n{art}", "#E8F0FE")
            fl = ev.meta.get("flags")
            if isinstance(fl, list):
                for rf in fl[:3]:
                    rf_node = f"rf:{rf}"
                    _add_node(rf_node, f"RedFlag\\n{rf}", "#FEF3C7")
                    _add_edge(c_node, rf_node, "DEFINES")
        else:
            det = str(ev.meta.get("detector") or ev.source)
            rf = str(ev.meta.get("red_flag") or "")
            d_node = f"det:{det}"
            _add_node(d_node, f"Detector\\n{det}", "#FCE7F3")
            if rf:
                rf_node = f"rf:{rf}"
                _add_node(rf_node, f"RedFlag\\n{rf}", "#FEF3C7")
                _add_edge(rf_node, d_node, "DETECTED_BY")
            accs = ev.meta.get("accounts")
            if isinstance(accs, list):
                for acc in accs[:4]:
                    a_node = f"acc:{acc}"
                    _add_node(a_node, f"Account\\n{acc}", "#DCFCE7")
                    _add_edge(d_node, a_node, "FLAGGED")

    lines.append("}")
    return "\n".join(lines)


def _answer_to_markdown(answer: Answer) -> str:
    codes = assign_codes(answer.evidence_pack)
    lines = [
        "# MuleTrace Investigation Report",
        "",
        f"**Question:** {answer.question}",
        f"**Provider:** {answer.provider} (cached={answer.cached})",
        "",
        "## Answer",
        answer.text,
        "",
        "## Citations",
    ]
    for cit in answer.citations:
        ev = codes.get(cit.code)
        snippet = ev.content[:180] if ev else ""
        lines.append(f"- `[{cit.code}]` `{cit.evidence_id}` — {snippet}")
    if answer.unverified:
        lines.extend(["", "## Unverified sentences"])
        for u in answer.unverified:
            lines.append(f"- {u}")
    return "\n".join(lines)


def _render_evidence_graph(store: Store, answer: Answer) -> None:
    chunks, _flags, accounts = _extract_entities_from_answer(answer)
    html: str | None = None
    if accounts:
        cypher = """
        MATCH (a:Account)-[r:SENT]->(b:Account)
        WHERE a.id IN $ids OR b.id IN $ids
        RETURN a, r, b
        LIMIT 80
        """
        try:
            html = store.render_graph_html(
                cypher,
                {"ids": accounts[:15]},
                node_caption={"Account": "id", "Person": "name", "Device": "id"},
                height="480px",
            )
        except ValueError:
            html = None
    elif chunks:
        cypher = """
        MATCH (c:Chunk)-[r:DEFINES|DESCRIBES|REFERS_TO]->(n)
        WHERE c.id IN $ids
        OPTIONAL MATCH (n)-[r2:DETECTED_BY|HAS_FLAG]->(m)
        RETURN c, r, n, r2, m
        LIMIT 80
        """
        try:
            html = store.render_graph_html(
                cypher,
                {"ids": chunks[:10]},
                node_caption={"Chunk": "article", "RedFlag": "code", "Detector": "name"},
                height="480px",
            )
        except ValueError:
            html = None

    if html:
        components.html(html, height=500, scrolling=False)
        st.caption(
            "Interactive Relate graph (`relate.viz` / `neo4j-viz`). "
            "Use the toolbar Zoom-to-fit button to recenter after switching tabs."
        )
    else:
        st.info("No graph edges matched the retrieved evidence for visualization.")

    if accounts:
        edge_rows = store.query(
            """
            MATCH (a:Account)-[r:SENT]->(b:Account)
            WHERE a.id IN $ids OR b.id IN $ids
            RETURN a.id AS src, b.id AS dst, r.amount AS amount
            LIMIT 200
            """,
            {"ids": accounts[:15]},
        )
        if edge_rows:
            pr = case_pagerank(
                [(str(r["src"]), str(r["dst"]), float(r["amount"])) for r in edge_rows]
            )
            top_pr = sorted(pr.items(), key=lambda kv: -kv[1])[:8]
            st.subheader("Case subgraph PageRank (networkx)")
            st.dataframe(
                [{"account": acc, "pagerank": round(score, 4)} for acc, score in top_pr],
                width="stretch",
            )


def render_app(
    *,
    store_override: Store | None = None,
    embedder_override: Embedder | None = None,
) -> None:
    st.set_page_config(page_title="MuleTrace", layout="wide")
    st.title("MuleTrace")
    st.caption(
        "GraphRAG for AML investigators. Every claim cites a legal text [C], "
        "transaction path [P], or detector stat [S]."
    )

    store = store_override if store_override is not None else get_store()
    if store is None:
        st.warning("data/muletrace.rl not found. Build it with `uv run python scripts/build.py`.")

    chat, inspector, graph_tab, evaluation = st.tabs(
        ["Chat", "Retrieval inspector", "Graph", "Eval"]
    )

    with chat:
        col1, col2 = st.columns([2, 1])
        with col1:
            retriever_choice = st.radio("Retriever", ["graph", "hybrid", "vector"], horizontal=True)
        with col2:
            use_llm = st.toggle("Use configured LLM (off = template)", value=False)

        sample = st.selectbox("Sample questions", SAMPLE_QUESTIONS, index=None)
        typed = st.chat_input("Ask about an account, a victim or a rule")
        asked = typed or sample

        if asked and store is not None:
            emb = embedder_override if embedder_override is not None else get_embedder()
            retriever_name: RetrieverName = (
                retriever_choice if retriever_choice in ("graph", "hybrid", "vector") else "graph"
            )
            answer = ask(
                asked,
                retriever=retriever_name,
                use_llm=use_llm,
                store=store,
                embedder=emb,
            )
            st.session_state["last_answer"] = answer

        last: Answer | None = st.session_state.get("last_answer")
        if last is not None:
            st.chat_message("user").write(last.question)
            with st.chat_message("assistant"):
                st.write(last.text)
                if last.cached:
                    st.caption(
                        "Served from cached Amazon Bedrock answer (`data/cache/answers.json`)."
                    )
                if last.unverified:
                    st.warning(
                        f"{len(last.unverified)} unverified sentence(s): "
                        + " | ".join(last.unverified)
                    )
                codes = assign_codes(last.evidence_pack)
                if last.citations:
                    st.markdown("**Citations**")
                    for cit in last.citations:
                        ev = codes.get(cit.code)
                        if ev is not None:
                            with st.expander(f"[{cit.code}] {cit.evidence_id} ({ev.source})"):
                                st.write(ev.content)
                                if ev.meta:
                                    st.json(ev.meta)
                st.download_button(
                    "Export Markdown report",
                    data=_answer_to_markdown(last),
                    file_name="muletrace-report.md",
                    mime="text/markdown",
                )

    with inspector:
        last_ans: Answer | None = st.session_state.get("last_answer")
        if last_ans is None:
            st.info("Step-by-step trace of the last question will appear here.")
        else:
            st.subheader("Pipeline trace")
            rows = [
                {
                    "step": step.step,
                    "detail": step.detail,
                    "items": ", ".join(step.items[:5]),
                    "ms": step.ms,
                }
                for step in last_ans.trace
            ]
            st.dataframe(rows, width="stretch")
            st.subheader("Bridge graph: Chunk → RedFlag → Detector → Account")
            st.graphviz_chart(_build_chain_dot(last_ans))

    with graph_tab:
        last_ans = st.session_state.get("last_answer")
        if store is None or last_ans is None:
            st.info("Evidence subgraph (relate.viz) will appear here after asking a question.")
        else:
            _render_evidence_graph(store, last_ans)

    with evaluation:
        if not RESULTS_PATH.exists():
            st.info(
                "Eval results not generated yet. Run `uv run pytest -m eval` "
                "or `uv run python -m muletrace.eval.run`."
            )
        else:
            data: dict[str, Any] = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
            summary_rows = data.get("summary", [])
            if summary_rows:
                st.subheader("3-Retriever Comparison (25 Gold Questions)")
                st.dataframe(summary_rows, width="stretch")
            by_type = data.get("by_type", [])
            if by_type:
                st.subheader("Breakdown by Question Type")
                st.dataframe(by_type, width="stretch")


if __name__ == "__main__":
    render_app()
