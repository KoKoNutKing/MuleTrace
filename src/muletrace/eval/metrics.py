"""Retrieval and citation metrics (design §13). No LLM needed except citation_precision."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from muletrace.models import Evidence


def context_recall(retrieved: Iterable[str], gold: Iterable[str]) -> float:
    """Share of gold ids that were retrieved. Empty gold -> 1.0."""
    gold_set = set(gold)
    if not gold_set:
        return 1.0
    ret_set = set(retrieved)
    return len(gold_set & ret_set) / len(gold_set)


def precision_at_k(retrieved: Sequence[str], gold: Iterable[str], k: int) -> float:
    """Share of top-k retrieved ids that belong to gold."""
    if k <= 0 or not retrieved:
        return 0.0
    gold_set = set(gold)
    top_k = list(retrieved[:k])
    hits = sum(1 for item in top_k if item in gold_set)
    return hits / len(top_k)


def citation_precision(cited: Iterable[str], supporting: Iterable[str]) -> float:
    """Share of cited evidence ids that actually support the sentence they end."""
    cited_set = set(cited)
    supp_set = set(supporting)
    if not cited_set:
        return 1.0 if not supp_set else 0.0
    return len(cited_set & supp_set) / len(cited_set)


def extract_retrieved_ids(evidence: Sequence[Evidence]) -> set[str]:
    """Collect retrieved chunk IDs, account IDs, and red-flag codes from an evidence list."""
    found: set[str] = set()
    for ev in evidence:
        if ev.kind == "chunk":
            found.add(ev.id)
        accs = ev.meta.get("accounts")
        if isinstance(accs, list):
            for a in accs:
                if a:
                    found.add(str(a))
        for key in ("red_flag", "flag"):
            val = ev.meta.get(key)
            if isinstance(val, str) and val:
                found.add(val)
        fl = ev.meta.get("flags")
        if isinstance(fl, list):
            for f in fl:
                if f:
                    found.add(str(f))
    return found


def evidence_precision_at_k(
    evidence: Sequence[Evidence],
    gold_chunks: Iterable[str],
    gold_accounts: Iterable[str],
    gold_flags: Iterable[str],
    k: int,
) -> float:
    """Share of top-k Evidence items that match a gold chunk, gold account, or gold flag."""
    if k <= 0 or not evidence:
        return 0.0
    gc = set(gold_chunks)
    ga = set(gold_accounts)
    gf = set(gold_flags)
    top = list(evidence[:k])
    hits = 0
    for ev in top:
        if ev.kind == "chunk":
            flags = ev.meta.get("flags")
            flag_hit = isinstance(flags, list) and any(str(f) in gf for f in flags)
            if ev.id in gc or (not gc and flag_hit):
                hits += 1
        else:
            accs = ev.meta.get("accounts")
            acc_hit = isinstance(accs, list) and any(str(a) in ga for a in accs)
            rf = str(ev.meta.get("red_flag") or "")
            if acc_hit or (rf and rf in gf):
                hits += 1
    return hits / len(top)
