"""The only module that talks to Relate (design §5, graph/store.py).

Relate's Python connection is thread-bound (`relate.threadsafety == 1`): it must be
used on the thread that opened it. Streamlit runs each session on its own thread, so
`Store` owns the connection on one dedicated worker thread and every call is submitted
there. That makes a single `Store` safe to share via `st.cache_resource`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

_WRITE_KEYWORDS = re.compile(r"\b(CREATE|MERGE|SET|DELETE|DETACH|REMOVE|DROP|CALL)\b", re.I)
_STRING_OR_COMMENT = re.compile(r"'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\"|//[^\n]*|/\*.*?\*/", re.S)

QUERIES_DIR = Path(__file__).parent / "queries"


class WriteNotAllowedError(ValueError):
    """Raised when a read-only path receives a Cypher statement that could write."""


def assert_read_only(cypher: str) -> None:
    """Reject any statement containing a write clause (or CALL) outside strings/comments.

    Used by `Store.query` and by the agent's `run_cypher` tool (design §8).
    """
    stripped = _STRING_OR_COMMENT.sub(" ", cypher)
    match = _WRITE_KEYWORDS.search(stripped)
    if match:
        raise WriteNotAllowedError(f"write clause not allowed here: {match.group(1).upper()}")


def load_query(name: str) -> str:
    """Load `graph/queries/<name>.cypher`."""
    return (QUERIES_DIR / f"{name}.cypher").read_text(encoding="utf-8")


class Store:
    """Relate connection owned by one worker thread."""

    def __init__(self, path: str | Path = ":memory:", *, read_only: bool = False) -> None:
        self.path = str(path)
        self.read_only = read_only
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self._conn: Any = self._pool.submit(self._open).result()

    def _open(self) -> Any:
        import relate

        if self.read_only:
            return relate.connect(self.path, read_only=True)
        return relate.connect(self.path)

    def _run(self, cypher: str, params: Mapping[str, Any] | None) -> list[dict[str, Any]]:
        cursor = self._conn.execute(cypher, dict(params or {}))
        return [row.data() for row in cursor]

    def query(self, cypher: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run a read-only query and return rows as plain dicts."""
        assert_read_only(cypher)
        return self._pool.submit(self._run, cypher, params).result()

    def write(self, cypher: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        """Run a statement that may write (ingest, index creation, Finding write-back)."""
        if self.read_only:
            raise WriteNotAllowedError("store was opened read-only")
        return self._pool.submit(self._run, cypher, params).result()

    def write_rows(
        self, cypher: str, rows: Iterable[Mapping[str, Any]], batch: int = 20_000
    ) -> int:
        """Bulk load: `cypher` must start with `UNWIND $rows AS r`. Returns rows sent."""
        buf: list[dict[str, Any]] = []
        sent = 0
        for row in rows:
            buf.append(dict(row))
            if len(buf) >= batch:
                self.write(cypher, {"rows": buf})
                sent += len(buf)
                buf = []
        if buf:
            self.write(cypher, {"rows": buf})
            sent += len(buf)
        return sent

    def _render_graph_html(
        self,
        cypher: str,
        params: Mapping[str, Any] | None,
        node_caption: Mapping[str, str] | None,
        height: str,
    ) -> str:
        from relate.viz import to_visualization_graph

        cursor = self._conn.execute(cypher, dict(params or {}))
        vg = to_visualization_graph(
            cursor,
            node_caption=dict(node_caption) if node_caption is not None else None,
        )
        return str(vg.render(height=height).data)

    def render_graph_html(
        self,
        cypher: str,
        params: Mapping[str, Any] | None = None,
        node_caption: Mapping[str, str] | None = None,
        height: str = "520px",
    ) -> str:
        """Run a read-only Cypher query returning graph elements and render HTML via relate.viz."""
        assert_read_only(cypher)
        return self._pool.submit(
            self._render_graph_html, cypher, params, node_caption, height
        ).result()

    def close(self) -> None:
        if self._conn is not None:
            self._pool.submit(self._conn.close).result()
            self._conn = None
        self._pool.shutdown(wait=True)

    def __enter__(self) -> Store:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
