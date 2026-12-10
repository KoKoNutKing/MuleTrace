"""Graph algorithms Relate does not provide (PageRank, communities), via networkx on a
case subgraph (design §14). Never run these on the whole transaction graph."""

from __future__ import annotations

from typing import Any

import networkx as nx


def to_networkx(rows: list[dict[str, Any]]) -> nx.DiGraph:
    """Build a networkx.DiGraph from store rows with src, dst, amount, ts."""
    graph: nx.DiGraph = nx.DiGraph()
    for row in rows:
        src = str(row["src"])
        dst = str(row["dst"])
        amount = float(row.get("amount") or 0.0)
        ts = row.get("ts")
        if graph.has_edge(src, dst):
            graph[src][dst]["amount"] = float(graph[src][dst].get("amount", 0.0)) + amount
            graph[src][dst]["count"] = int(graph[src][dst].get("count", 1)) + 1
        else:
            graph.add_edge(src, dst, amount=amount, count=1, ts=str(ts) if ts is not None else "")
    return graph


def case_pagerank(edges: list[tuple[str, str, float]]) -> dict[str, float]:
    """PageRank over (src, dst, amount) edges of one case subgraph."""
    if not edges:
        return {}
    graph: nx.DiGraph = nx.DiGraph()
    for src, dst, amount in edges:
        weight = max(float(amount), 1.0)
        if graph.has_edge(src, dst):
            graph[src][dst]["weight"] = float(graph[src][dst]["weight"]) + weight
        else:
            graph.add_edge(src, dst, weight=weight)
    ranks: dict[str, float] = nx.pagerank(graph, weight="weight")
    return {str(k): float(v) for k, v in ranks.items()}


def case_communities(edges: list[tuple[str, str, float]]) -> list[set[str]]:
    """Connected/louvain communities of one case subgraph."""
    if not edges:
        return []
    graph: nx.Graph = nx.Graph()
    for src, dst, amount in edges:
        weight = max(float(amount), 1.0)
        if graph.has_edge(src, dst):
            graph[src][dst]["weight"] = float(graph[src][dst]["weight"]) + weight
        else:
            graph.add_edge(src, dst, weight=weight)
    communities = nx.community.greedy_modularity_communities(graph, weight="weight")
    return [{str(n) for n in comm} for comm in communities]
