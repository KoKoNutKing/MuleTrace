from __future__ import annotations

import threading
from pathlib import Path

import pytest

from muletrace.graph.store import Store, WriteNotAllowedError, assert_read_only


@pytest.mark.parametrize(
    "cypher",
    [
        "CREATE (:A)",
        "MATCH (a) SET a.x = 1",
        "MATCH (a) DETACH DELETE a",
        "merge (a:A {id: 1})",
        "MATCH (a) REMOVE a.x",
        "DROP INDEX chunk_vec",
        "CALL db.something()",
    ],
)
def test_guard_rejects_writes(cypher: str) -> None:
    with pytest.raises(WriteNotAllowedError):
        assert_read_only(cypher)


@pytest.mark.parametrize(
    "cypher",
    [
        "MATCH (a:Account) RETURN a.id LIMIT 5",
        "MATCH (c:Chunk) WHERE c.text CONTAINS 'CREATE a SET' RETURN c.id",
        "// DELETE in a comment\nMATCH (n) RETURN count(n)",
        "MATCH (a) WHERE a.created_at > 0 RETURN a",
    ],
)
def test_guard_allows_reads(cypher: str) -> None:
    assert_read_only(cypher)


def test_store_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / "t.rl"
    with Store(path) as s:
        s.write("CREATE (:Account {id: $id})", {"id": "ACC-1"})
    with Store(path, read_only=True) as s:
        rows = s.query("MATCH (a:Account) RETURN a.id AS id")
    assert rows == [{"id": "ACC-1"}]


def test_read_only_store_refuses_write(tmp_path: Path) -> None:
    path = tmp_path / "t.rl"
    Store(path).close()
    with Store(path, read_only=True) as s, pytest.raises(WriteNotAllowedError):
        s.write("CREATE (:A)")


def test_store_usable_from_other_threads(mem_store: Store) -> None:
    """Relate connections are thread-bound; Store must hide that (Streamlit sessions)."""
    mem_store.write("CREATE (:Account {id: 'ACC-1'})")
    out: list[object] = []
    t = threading.Thread(
        target=lambda: out.append(mem_store.query("MATCH (a) RETURN count(a) AS n"))
    )
    t.start()
    t.join()
    assert out == [[{"n": 1}]]


def test_write_rows_batches(mem_store: Store) -> None:
    rows = [{"id": f"ACC-{i}"} for i in range(25)]
    sent = mem_store.write_rows("UNWIND $rows AS r CREATE (:Account {id: r.id})", rows, batch=10)
    assert sent == 25
    assert mem_store.query("MATCH (a:Account) RETURN count(a) AS n") == [{"n": 25}]
