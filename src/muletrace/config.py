"""Settings: config.toml at the repo root, overridden by environment (.env)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
DETECTORS_DIR = REPO_ROOT / "detectors"
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
DATA_DIR = REPO_ROOT / "data"


@dataclass(frozen=True)
class Settings:
    raw: dict[str, Any] = field(repr=False)
    store_path: Path
    provider: str  # bedrock | anthropic | ollama | none
    model_id: str
    region: str

    def section(self, name: str) -> dict[str, Any]:
        value = self.raw.get(name, {})
        return value if isinstance(value, dict) else {}


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    load_dotenv(REPO_ROOT / ".env")
    raw = tomllib.loads((REPO_ROOT / "config.toml").read_text(encoding="utf-8"))
    llm = raw.get("llm", {})
    return Settings(
        raw=raw,
        store_path=REPO_ROOT / raw["store"]["path"],
        provider=os.getenv("MULETRACE_PROVIDER", llm.get("provider", "none")),
        model_id=os.getenv("MULETRACE_MODEL_ID", llm.get("model_id", "")),
        region=os.getenv("AWS_REGION", llm.get("region", "us-west-2")),
    )
