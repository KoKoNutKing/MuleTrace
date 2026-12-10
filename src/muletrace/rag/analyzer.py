"""Step 1: extract entities and classify intent (knowledge | data | mixed).

Rules and regex by default; Claude may refine intent when a provider is configured.
Must work with MULETRACE_PROVIDER=none.
"""

from __future__ import annotations

import re

from muletrace.models import Analysis, Intent

# Matches both numeric IDs (ACC-0001) and structured account IDs (ACC-TAG-01).
ACCOUNT_RE = re.compile(r"\bACC-(?:[A-Z]+-)*\d+\b", re.I)
VICTIM_RE = re.compile(r"\bV-\d+\b", re.I)
# "9,8 triệu", "10 triệu", "9.800.000 VND", "10M" (uppercase M to avoid matching meters/minutes)
AMOUNT_RE = re.compile(r"\b(\d+(?:[.,]\d+)*)\s*(triệu|tr|VND|đ|(?-i:M))\b", re.I)
DATE_RE = re.compile(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b")

_KNOWLEDGE_CUES = re.compile(
    r"\b("
    r"rule|rules|article|law|regulation|legal|typology|typologies|red\s+flag|red\s+flags|"
    r"cite|under\s+which|what\s+is|explain|define|distinguish|due\s+diligence|fatf|"
    r"money\s+laundering|laundering\s+signs|suspicious\s+signs|biometric|threshold|"
    r"điều\s+\d+|quy\s+định|luật|dấu\s+hiệu|vi\s+phạm|đối\s+chiếu|nghĩa\s+vụ|báo\s+cáo|"
    r"rửa\s+tiền|ngưỡng"
    r")\b",
    re.I,
)

_DATA_CUES = re.compile(
    r"\b("
    r"does\s+anyone\s+in\s+the\s+data|in\s+the\s+data|who\s+in\s+the\s+data|"
    r"which\s+accounts?|what\s+accounts?|which\s+transfers?|which\s+senders?|"
    r"where\s+did\s+.*(?:money|funds)\s+go|show\s+me\s+.*cases?|"
    r"share\s+a\s+device|shared\s+device|tài\s+khoản\s+nào|nạn\s+nhân|tiền\s+của\s+nạn\s+nhân"
    r")\b",
    re.I,
)

_VIETNAMESE_RE = re.compile(
    r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]",
    re.I,
)


def detect_lang(text: str) -> str:
    """Return 'vi' if text contains Vietnamese diacritics, else 'en'."""
    return "vi" if _VIETNAMESE_RE.search(text) else "en"


def _parse_amount(num_str: str, unit: str) -> float | None:
    u = unit.lower()
    try:
        if u in {"triệu", "tr", "m"}:
            return float(num_str.replace(",", ".")) * 1_000_000.0
        cleaned = num_str.replace(".", "").replace(",", "")
        return float(cleaned)
    except ValueError:
        return None


def _dedup_upper(matches: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for m in matches:
        up = m.upper()
        if up not in seen:
            seen.add(up)
            out.append(up)
    return out


def analyze(question: str) -> Analysis:
    """Extract account/victim/amount/date entities and classify question intent."""
    accounts = _dedup_upper(ACCOUNT_RE.findall(question))
    victims = _dedup_upper(VICTIM_RE.findall(question))
    dates = list(dict.fromkeys(DATE_RE.findall(question)))

    amounts: list[float] = []
    for num_str, unit in AMOUNT_RE.findall(question):
        parsed = _parse_amount(num_str, unit)
        if parsed is not None:
            amounts.append(parsed)

    has_entity = bool(accounts or victims)
    has_data_cue = bool(_DATA_CUES.search(question))
    has_knowledge_cue = bool(_KNOWLEDGE_CUES.search(question))

    intent: Intent
    if has_entity or has_data_cue:
        intent = "mixed" if has_knowledge_cue else "data"
    else:
        intent = "knowledge"

    return Analysis(
        accounts=accounts,
        victims=victims,
        amounts=amounts,
        dates=dates,
        intent=intent,
    )
