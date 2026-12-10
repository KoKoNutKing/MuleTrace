"""Streamlit AppTest smoke test (design §13, M6)."""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from muletrace.config import REPO_ROOT
from muletrace.graph.embed import FakeEmbedder
from muletrace.graph.store import Store


def test_streamlit_app_smoke(
    tiny_graph: tuple[Store, dict[str, list[str]]],
    fake_embedder: FakeEmbedder,
) -> None:
    store, planted = tiny_graph
    target = planted["structuring"][0]
    app_path = str(REPO_ROOT / "app" / "streamlit_app.py")

    def _app_entry(script_path: str, s: object, emb: object) -> None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("muletrace_ui", script_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.render_app(store_override=s, embedder_override=emb)

    at = AppTest.from_function(_app_entry, args=(app_path, store, fake_embedder))
    at.run(timeout=30)
    assert not at.exception
    assert len(at.title) == 1
    assert "MuleTrace" in at.title[0].value
    assert len(at.radio) == 1
    assert len(at.selectbox) == 1
    assert len(at.selectbox[0].options) == 6

    # Submit a question via chat_input and verify answer + inspector trace render without error
    at.chat_input[0].set_value(
        f"Does account {target} show signs of money laundering, and under which rule?"
    ).run(timeout=30)
    assert not at.exception
    assert "last_answer" in at.session_state
    last = at.session_state["last_answer"]
    assert last.citations
    assert last.unverified == []
    assert Path(app_path).exists()
