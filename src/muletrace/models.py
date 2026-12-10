"""Pydantic schemas shared by the pipeline, the UI and the eval (design §8)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EvidenceKind = Literal["chunk", "path", "stat"]
Intent = Literal["knowledge", "data", "mixed"]
RetrieverName = Literal["vector", "hybrid", "graph"]

# Citation code prefix per evidence kind: [C1] chunk, [P1] path, [S1] stat.
CODE_PREFIX: dict[EvidenceKind, str] = {"chunk": "C", "path": "P", "stat": "S"}


class Evidence(BaseModel):
    """One retrievable piece of evidence."""

    id: str  # stable id: chunk id, or e.g. "path:<hash>", "stat:structuring:ACC-1042"
    kind: EvidenceKind
    content: str  # text shown to the LLM and in the UI
    score: float = 0.0
    source: str  # which step produced it: vector, fulltext, graph, detector, memory
    meta: dict[str, object] = Field(default_factory=dict)  # article, url, accounts, hops...


class Analysis(BaseModel):
    """Output of the query analyzer (step 1)."""

    accounts: list[str] = Field(default_factory=list)
    victims: list[str] = Field(default_factory=list)
    amounts: list[float] = Field(default_factory=list)
    dates: list[str] = Field(default_factory=list)
    intent: Intent = "mixed"


class TraceStep(BaseModel):
    """One row of the retrieval inspector."""

    step: str  # analyze, seed, expand_knowledge, detectors, reverse, fuse, generate, check
    detail: str = ""
    items: list[str] = Field(default_factory=list)  # evidence ids touched in this step
    ms: float = 0.0


class Citation(BaseModel):
    code: str  # "C1", "P2", "S1"
    evidence_id: str


class Answer(BaseModel):
    question: str
    text: str
    citations: list[Citation] = Field(default_factory=list)
    evidence_pack: list[Evidence] = Field(default_factory=list)
    trace: list[TraceStep] = Field(default_factory=list)
    unverified: list[str] = Field(default_factory=list)  # sentences with no valid citation
    provider: str = "none"
    cached: bool = False  # True when served from data/cache/answers.json
