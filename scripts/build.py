"""Build data/muletrace.rl from knowledge/ and the transaction data (design §7C).

uv run python scripts/build.py [--knowledge-only] [--out data/muletrace.rl]

Steps: create indexes -> ingest knowledge -> ingest transactions -> check counts.
The resulting .rl is committed so judges never need to rebuild.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from muletrace.config import DATA_DIR, KNOWLEDGE_DIR, get_settings
from muletrace.graph.embed import E5Embedder, Embedder, FakeEmbedder
from muletrace.graph.store import Store
from muletrace.ingest.knowledge import ingest_knowledge
from muletrace.ingest.synth import generate as generate_synth
from muletrace.ingest.transactions import (
    add_victims_and_vnd_structuring,
    cut_ibm_subgraph,
    ingest_transactions,
    overlay_identities,
)
from muletrace.rag.memory import ensure_finding_index


def count_graph(store: Store) -> tuple[dict[str, int], dict[str, int]]:
    """Query exact node counts by label and relationship counts by type."""
    node_rows = store.query(
        """
        MATCH (n)
        UNWIND labels(n) AS label
        RETURN label, count(n) AS n
        ORDER BY label
        """
    )
    rel_rows = store.query(
        """
        MATCH ()-[r]->()
        RETURN type(r) AS rel_type, count(r) AS n
        ORDER BY rel_type
        """
    )
    nodes = {str(r["label"]): int(r["n"]) for r in node_rows}
    rels = {str(r["rel_type"]): int(r["n"]) for r in rel_rows}
    return nodes, rels


def build_store(
    out_path: Path,
    *,
    knowledge_only: bool = False,
    n_accounts: int = 5_000,
    seed: int = 7,
    embedder: Embedder | None = None,
) -> dict[str, object]:
    """Build a fresh Relate `.rl` store with knowledge + transactions + indexes."""
    t0 = time.perf_counter()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()

    if embedder is None:
        cfg = get_settings().section("embedding")
        emb: Embedder = E5Embedder(
            model=str(cfg.get("model", "intfloat/multilingual-e5-small")),
            query_prefix=str(cfg.get("query_prefix", "query: ")),
            passage_prefix=str(cfg.get("passage_prefix", "passage: ")),
        )
    else:
        emb = embedder

    with Store(out_path) as store:
        ingest_knowledge(store, KNOWLEDGE_DIR, emb)
        ensure_finding_index(store, dim=emb.dim)

        tx_source = "none"
        if not knowledge_only:
            raw_dir = DATA_DIR / "raw"
            ibm_csvs = sorted(raw_dir.glob("*.csv")) if raw_dir.exists() else []
            tx_dir = DATA_DIR / "synth"
            if ibm_csvs:
                tx_source = f"ibm:{ibm_csvs[0].name}"
                cut_dir = cut_ibm_subgraph(ibm_csvs[0], max_edges=80_000, seed=seed)
                overlay_identities(cut_dir, seed=seed)
                add_victims_and_vnd_structuring(cut_dir, seed=seed)
                ingest_transactions(store, cut_dir)
            else:
                tx_source = "synth"
                generate_synth(tx_dir, n_accounts=n_accounts, seed=seed)
                ingest_transactions(store, tx_dir)

        nodes, rels = count_graph(store)

    elapsed = time.perf_counter() - t0
    size_mb = out_path.stat().st_size / (1024 * 1024)
    return {
        "path": str(out_path),
        "tx_source": tx_source,
        "nodes": nodes,
        "rels": rels,
        "size_mb": round(size_mb, 2),
        "elapsed_s": round(elapsed, 2),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Build data/muletrace.rl")
    parser.add_argument("--out", type=Path, default=DATA_DIR / "muletrace.rl")
    parser.add_argument("--knowledge-only", action="store_true")
    parser.add_argument("--n-accounts", type=int, default=5_000)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument(
        "--fake-embedder",
        action="store_true",
        help="Use FakeEmbedder (for fast tests only; never for production muletrace.rl)",
    )
    args = parser.parse_args(argv)

    emb: Embedder | None = FakeEmbedder() if args.fake_embedder else None
    summary = build_store(
        args.out,
        knowledge_only=args.knowledge_only,
        n_accounts=args.n_accounts,
        seed=args.seed,
        embedder=emb,
    )
    print(
        f"Built {summary['path']} ({summary['size_mb']} MB, "
        f"source={summary['tx_source']}) in {summary['elapsed_s']}s"
    )
    print("Nodes by label:")
    nodes = summary["nodes"]
    assert isinstance(nodes, dict)
    for label, count in nodes.items():
        print(f"  {label}: {count}")
    print("Relationships by type:")
    rels = summary["rels"]
    assert isinstance(rels, dict)
    for rel_type, count in rels.items():
        print(f"  {rel_type}: {count}")
    size_mb = float(summary["size_mb"])  # type: ignore[arg-type]
    if size_mb >= 100.0:
        raise SystemExit(f"ERROR: {args.out} is {size_mb:.2f} MB (>= 100 MB limit)")


if __name__ == "__main__":
    main()
