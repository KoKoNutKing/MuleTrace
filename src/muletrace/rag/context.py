"""Step 6: fuse ranked lists with Reciprocal Rank Fusion, cut to a token budget,
assign citation codes [C#] [P#] [S#] (design §8)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from muletrace.models import CODE_PREFIX, Evidence, EvidenceKind


def estimate_tokens(evidence: Evidence) -> int:
    """Deterministic lightweight token estimate (no tokenizer download required)."""
    words = len(evidence.content.split())
    chars = len(evidence.content)
    return max(1, math.ceil(max(words * 1.35, chars / 4.0)))


def _merge_evidence(existing: Evidence, incoming: Evidence, score: float) -> Evidence:
    merged_meta = dict(existing.meta)
    for k, v in incoming.meta.items():
        existing_val = merged_meta.get(k)
        if k not in merged_meta or existing_val in (None, "", []):
            merged_meta[k] = v
        elif isinstance(existing_val, list) and isinstance(v, list):
            cur = list(existing_val)
            for item in v:
                if item not in cur:
                    cur.append(item)
            merged_meta[k] = cur
    existing_src = str(existing.meta.get("sources") or existing.source).split(",")
    incoming_src = str(incoming.meta.get("sources") or incoming.source).split(",")
    sources = sorted({*existing_src, *incoming_src} - {""})
    merged_meta["sources"] = ",".join(sources)
    content = (
        existing.content if len(existing.content) >= len(incoming.content) else incoming.content
    )
    return existing.model_copy(update={"content": content, "score": score, "meta": merged_meta})


def rrf(
    ranked: Mapping[str, Sequence[Evidence]],
    weights: Mapping[str, float] | None = None,
    k: int = 60,
) -> list[Evidence]:
    """score(e) = sum over sources of weight[source] / (k + rank), rank starting at 1.

    Invariants (property tests): independent of the order sources are given in;
    an item present in more sources never ranks below the same item in fewer.
    """
    if k <= 0:
        raise ValueError("rrf k must be positive")
    weight_map = weights or {}
    scores: dict[str, float] = {}
    items: dict[str, Evidence] = {}

    # Sort source names so merge order and floating-point addition are independent of dict order.
    for source_name in sorted(ranked.keys()):
        w = float(weight_map.get(source_name, 1.0))
        if w <= 0.0:
            continue
        seen_in_source: set[str] = set()
        rank = 0
        for ev in ranked[source_name]:
            if ev.id in seen_in_source:
                continue
            seen_in_source.add(ev.id)
            rank += 1
            contrib = w / (k + rank)
            scores[ev.id] = scores.get(ev.id, 0.0) + contrib
            if ev.id not in items:
                meta = dict(ev.meta)
                meta.setdefault("sources", ev.source)
                items[ev.id] = ev.model_copy(update={"score": scores[ev.id], "meta": meta})
            else:
                items[ev.id] = _merge_evidence(items[ev.id], ev, scores[ev.id])

    ordered_ids = sorted(scores.keys(), key=lambda eid: (-scores[eid], eid))
    return [items[eid].model_copy(update={"score": scores[eid]}) for eid in ordered_ids]


def build_pack(evidence: Sequence[Evidence], token_budget: int = 3000) -> list[Evidence]:
    """Keep the best evidence within budget; never exceed it."""
    if token_budget <= 0:
        return []
    pack: list[Evidence] = []
    used = 0
    seen: set[str] = set()
    for ev in evidence:
        if ev.id in seen:
            continue
        cost = estimate_tokens(ev)
        if used + cost > token_budget:
            continue
        seen.add(ev.id)
        pack.append(ev)
        used += cost
    return pack


def assign_codes(pack: Sequence[Evidence]) -> dict[str, Evidence]:
    """Map unique codes ("C1", "P1", "S1"...) to evidence, numbered per kind in pack order."""
    counters: dict[EvidenceKind, int] = {"chunk": 0, "path": 0, "stat": 0}
    codes: dict[str, Evidence] = {}
    for ev in pack:
        counters[ev.kind] += 1
        code = f"{CODE_PREFIX[ev.kind]}{counters[ev.kind]}"
        codes[code] = ev
    return codes
