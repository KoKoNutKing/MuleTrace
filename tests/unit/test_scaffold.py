from __future__ import annotations

from muletrace.config import DETECTORS_DIR, get_settings
from muletrace.graph.embed import FakeEmbedder
from muletrace.models import CODE_PREFIX, Evidence
from muletrace.rag.detectors import DETECTORS, load_detector


def test_every_detector_has_a_cypher_file() -> None:
    files = {p.stem for p in DETECTORS_DIR.glob("*.cypher")}
    assert files == set(DETECTORS)
    assert "MATCH" in load_detector("structuring")


def test_settings_load() -> None:
    s = get_settings()
    assert s.store_path.name == "muletrace.rl"
    assert s.section("embedding")["dim"] == 384


def test_fake_embedder_is_deterministic_and_normalised() -> None:
    e = FakeEmbedder()
    a, b = e.embed_query("chia nhỏ giao dịch"), e.embed_query("chia nhỏ giao dịch")
    assert a == b
    assert abs(sum(x * x for x in a) - 1.0) < 1e-9


def test_evidence_kinds_have_code_prefixes() -> None:
    ev = Evidence(id="c1", kind="chunk", content="x", source="vector")
    assert CODE_PREFIX[ev.kind] == "C"
