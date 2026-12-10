"""Step 8a: citation checker. Plain code, never an LLM (design §8, §9).

- every [X#] code in the answer must exist in the pack
- every account id mentioned must exist in the graph
- sentences with no valid code are returned as unverified (UI labels them)
"""

from __future__ import annotations

import re

from muletrace.graph.store import Store
from muletrace.models import Citation, Evidence

# Matches bracketed citation blocks like [C1], [P2], [S1], [X99], or [C1, P1].
_CITE_BLOCK_RE = re.compile(r"\[([A-Z]+\d+(?:\s*,\s*[A-Z]+\d+)*)\]")
CITE_RE = re.compile(r"([A-Z]+\d+)")

# Broader account matcher to also catch malformed/hallucinated account IDs (e.g. ACC-999X).
_ANY_ACCOUNT_RE = re.compile(r"\bACC-[A-Z0-9-]+\b", re.I)

# Split on newlines or sentence-ending punctuation followed by space, while preserving:
# - decimals & IPs (9.5, 103.200.10.55 — no space after '.')
# - numbered list prefixes ("1. ", "2. ")
# - Vietnamese article prefixes ("Điều 27. ")
_SENTENCE_SPLIT_RE = re.compile(
    r"\n+|(?<!Điều\s\d)(?<!Điều\s\d\d)(?<!^\d)(?<!^\d\d)(?<=[.!?])\s+(?!\[)"
)


def extract_codes(text: str) -> list[str]:
    """Extract all citation codes from bracketed blocks like [C1] or [C1, S2]."""
    out: list[str] = []
    for block in _CITE_BLOCK_RE.findall(text):
        out.extend(CITE_RE.findall(block))
    return out


def split_sentences(text: str) -> list[str]:
    """Split an answer into non-empty sentences without breaking list markers or article labels."""
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    sentences: list[str] = []
    for line in lines:
        # Strip leading numbered list marker ("1. " or "- ") before splitting
        cleaned = re.sub(r"^(?:\d+\.|[-*])\s+", "", line)
        parts = re.split(r"(?<=[.!?])\s+(?!\[)", cleaned)
        merged: list[str] = []
        for part in parts:
            p = part.strip()
            if not p:
                continue
            # Keep "Điều 27." and legal abbreviations ("No.", "Art.", "Sec.") attached
            if merged and re.search(r"\b(?:Điều\s+\d+|No|Art|Sec)\.$", merged[-1], re.I):
                merged[-1] = f"{merged[-1]} {p}"
            else:
                merged.append(p)
        sentences.extend(merged)
    return sentences


def _existing_accounts(store: Store | None, account_ids: set[str]) -> set[str]:
    if store is None or not account_ids:
        return set(account_ids)
    rows = store.query(
        "MATCH (a:Account) WHERE a.id IN $ids RETURN a.id AS id LIMIT 500",
        {"ids": sorted(account_ids)},
    )
    return {str(r["id"]) for r in rows}


def check(
    answer: str, codes: dict[str, Evidence], store: Store | None = None
) -> tuple[list[Citation], list[str]]:
    """Return (valid citations, unverified sentences)."""
    sentences = split_sentences(answer)
    if not sentences:
        return [], []

    all_accounts: set[str] = set()
    for sentence in sentences:
        for acc in _ANY_ACCOUNT_RE.findall(sentence):
            all_accounts.add(acc.upper())
    valid_accounts = _existing_accounts(store, all_accounts)

    valid_citations: list[Citation] = []
    seen_codes: set[str] = set()
    unverified: list[str] = []

    for sentence in sentences:
        found_codes = extract_codes(sentence)
        unknown_codes = [c for c in found_codes if c not in codes]
        known_codes = [c for c in found_codes if c in codes]

        mentioned_accounts = {acc.upper() for acc in _ANY_ACCOUNT_RE.findall(sentence)}
        missing_accounts = mentioned_accounts - valid_accounts

        if not known_codes or unknown_codes or missing_accounts:
            unverified.append(sentence)
            continue

        for code in known_codes:
            if code not in seen_codes:
                seen_codes.add(code)
                valid_citations.append(Citation(code=code, evidence_id=codes[code].id))

    return valid_citations, unverified
