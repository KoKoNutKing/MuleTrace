"""Shared fixtures (design §13).

Fixtures:
- mem_store: empty in-memory Relate store.
- fake_embedder: deterministic 384-dim bag-of-words hashing embedder.
- tiny_kg: in-memory Relate graph, 6 chunks, 2 typologies, 3 red flags, 3 detectors,
  embedded with FakeEmbedder.
- tiny_tx: in-memory Relate graph with all 7 detector positive cases + clean account.
- tiny_graph: combined tiny_kg + tiny_tx in one in-memory Store for end-to-end GraphRAG tests.
- demo_store: data/muletrace.rl opened read-only (integration and eval).
- fake_llm: returns fixed answers with citations, including one invalid code.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from muletrace.config import get_settings
from muletrace.graph.embed import FakeEmbedder
from muletrace.graph.store import Store
from muletrace.ingest.knowledge import ingest_tiny_kg
from muletrace.ingest.synth import load_tiny_tx


@pytest.fixture
def mem_store() -> Iterator[Store]:
    store = Store(":memory:")
    yield store
    store.close()


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    return FakeEmbedder()


@pytest.fixture
def tiny_kg(fake_embedder: FakeEmbedder) -> Iterator[Store]:
    store = Store(":memory:")
    ingest_tiny_kg(store, fake_embedder)
    yield store
    store.close()


@pytest.fixture
def tiny_tx() -> Iterator[tuple[Store, dict[str, list[str]]]]:
    store = Store(":memory:")
    planted = load_tiny_tx(store)
    yield store, planted
    store.close()


@pytest.fixture
def tiny_graph(fake_embedder: FakeEmbedder) -> Iterator[tuple[Store, dict[str, list[str]]]]:
    store = Store(":memory:")
    ingest_tiny_kg(store, fake_embedder)
    planted = load_tiny_tx(store)
    yield store, planted
    store.close()


@pytest.fixture(scope="session")
def demo_store() -> Iterator[Store]:
    path = get_settings().store_path
    if not path.exists():
        pytest.skip(f"{path} not built yet; run scripts/build.py first")
    store = Store(path, read_only=True)
    yield store
    store.close()


@pytest.fixture
def fake_llm() -> Callable[[str], str]:
    def _respond(_prompt: str) -> str:
        return (
            "Account ACC-STRUCT-01 shows repeated transfers just under 10M VND [S1]. "
            "This matches structuring under the suspicious-transaction rule [C1]. "
            "An unsupported claim cites a non-existent code [C99]. "
            "A hallucinated account ACC-999999 was also involved [S1]."
        )

    return _respond
