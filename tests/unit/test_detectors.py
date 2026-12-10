"""Unit tests for the 7 Cypher detectors, synthetic generator, and transaction ingest (M2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from muletrace.graph.store import Store, assert_read_only
from muletrace.ingest.synth import generate
from muletrace.ingest.transactions import ingest_transactions
from muletrace.rag.detectors import (
    DETECTOR_TO_REDFLAG,
    DETECTORS,
    load_detector,
    run_detectors,
)


def test_all_detector_queries_pass_read_only_guard() -> None:
    assert set(DETECTOR_TO_REDFLAG.keys()) == set(DETECTORS)
    for name in DETECTORS:
        cypher = load_detector(name)
        assert_read_only(cypher)
        assert "LIMIT" in cypher.upper()


def test_detector_structuring(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    target = planted["structuring"][0]
    results = run_detectors(store, ["structuring"], [target], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "structuring"
    assert res.fired is True
    assert any(row["account"] == target and row["n"] >= 3 for row in res.rows)
    assert len(res.evidence) >= 1
    ev = res.evidence[0]
    assert ev.kind == "stat"
    assert ev.source == "detector"
    assert ev.id == f"stat:structuring:{target}"
    assert ev.meta["detector"] == "structuring"
    assert ev.meta["red_flag"] == "RF-STRUCT"
    assert target in ev.meta["accounts"]


def test_detector_pass_through(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    target = planted["rapid_pass_through"][0]
    results = run_detectors(store, ["rapid_pass_through"], [target], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "rapid_pass_through"
    assert res.fired is True
    assert any(row["mule"] == target and row["dwell_min"] <= 30.0 for row in res.rows)
    assert len(res.evidence) >= 1
    ev = res.evidence[0]
    assert ev.kind == "path"
    assert ev.source == "detector"
    assert ev.id.startswith("path:rapid_pass_through:")
    assert ev.meta["red_flag"] == "RF-PASS"
    assert target in ev.meta["accounts"]


def test_detector_fan_out(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    target = planted["fan_out"][0]
    results = run_detectors(store, ["fan_out"], [target], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "fan_out"
    assert res.fired is True
    assert any(row["account"] == target and row["n_receivers"] >= 5 for row in res.rows)
    ev = res.evidence[0]
    assert ev.kind == "stat"
    assert ev.id == f"stat:fan_out:{target}"
    assert ev.meta["red_flag"] == "RF-FANOUT"


def test_detector_fan_in(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    target = planted["fan_in"][0]
    results = run_detectors(store, ["fan_in"], [target], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "fan_in"
    assert res.fired is True
    assert any(row["account"] == target and row["n_senders"] >= 5 for row in res.rows)
    ev = res.evidence[0]
    assert ev.kind == "stat"
    assert ev.id == f"stat:fan_in:{target}"
    assert ev.meta["red_flag"] == "RF-FANIN"


def test_detector_scatter_gather(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    src, collector = planted["scatter_gather"]
    results = run_detectors(store, ["scatter_gather"], [src], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "scatter_gather"
    assert res.fired is True
    assert any(
        row["src"] == src and row["collector"] == collector and row["n_intermediaries"] >= 2
        for row in res.rows
    )
    ev = res.evidence[0]
    assert ev.kind == "path"
    assert ev.id == f"path:scatter_gather:{src}->{collector}"
    assert ev.meta["red_flag"] == "RF-SCATTER"


def test_detector_cycle(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    origin = planted["cycle"][0]
    results = run_detectors(store, ["cycle"], [origin], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "cycle"
    assert res.fired is True
    assert any(row["origin"] == origin and row["hops"] in (3, 4) for row in res.rows)
    ev = res.evidence[0]
    assert ev.kind == "path"
    assert ev.id.startswith("path:cycle:")
    assert ev.meta["red_flag"] == "RF-CYCLE"
    assert origin in ev.meta["accounts"]


def test_detector_shared_device(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    acc_a, acc_b = planted["shared_device"]
    results = run_detectors(store, ["shared_device"], [acc_a], window_h=3)
    assert len(results) == 1
    res = results[0]
    assert res.name == "shared_device"
    assert res.fired is True
    assert any(
        acc_a in row["accounts"] and acc_b in row["accounts"] and len(row["persons"]) >= 2
        for row in res.rows
    )
    ev = res.evidence[0]
    assert ev.kind == "stat"
    assert ev.id.startswith("stat:shared_device:")
    assert ev.meta["red_flag"] == "RF-SHARED"


def test_clean_account_triggers_nothing(tiny_tx: tuple[Store, dict[str, list[str]]]) -> None:
    store, planted = tiny_tx
    clean_acc = planted["clean"][0]
    results = run_detectors(store, list(DETECTORS), [clean_acc], window_h=3)
    assert len(results) == len(DETECTORS)
    for res in results:
        assert res.fired is False, f"{res.name} falsely fired on clean account: {res.rows}"
        assert res.rows == []
        assert res.evidence == []


def test_detectors_explicit_t0_and_global_scan(
    tiny_tx: tuple[Store, dict[str, list[str]]],
) -> None:
    store, planted = tiny_tx
    # Global scan (account_ids=[]) should fire all 7 detectors on tiny_tx
    global_results = run_detectors(store, list(DETECTORS), [], window_h=3)
    for res in global_results:
        assert res.fired is True, f"Global scan failed to fire {res.name}"

    # Explicit t0 matching the scenario window should fire structuring
    in_window = datetime(2026, 6, 1, 8, 30, tzinfo=UTC)
    res_in = run_detectors(store, ["structuring"], planted["structuring"], window_h=3, t0=in_window)
    assert res_in[0].fired is True

    # Explicit t0 far away from the scenario should NOT fire time-windowed structuring
    out_of_window = in_window + timedelta(days=30)
    res_out = run_detectors(
        store, ["structuring"], planted["structuring"], window_h=3, t0=out_of_window
    )
    assert res_out[0].fired is False


def test_synth_and_ingest_small(tmp_path: Path) -> None:
    gen_counts = generate(tmp_path, n_accounts=150, seed=7)
    assert gen_counts["accounts"] >= 150
    assert gen_counts["transfers"] > 0
    assert (tmp_path / "accounts.parquet").exists()
    assert (tmp_path / "persons.parquet").exists()
    assert (tmp_path / "transfers.parquet").exists()
    assert (tmp_path / "identities.parquet").exists()
    gt_path = tmp_path / "ground_truth.json"
    assert gt_path.exists()
    gt = json.loads(gt_path.read_text(encoding="utf-8"))

    with Store(":memory:") as store:
        ingest_counts = ingest_transactions(store, tmp_path)
        assert ingest_counts["accounts"] == gen_counts["accounts"]
        assert ingest_counts["transfers"] == gen_counts["transfers"]

        # All 7 detectors fire on EVERY planted account (incl. outgoing structuring, 4-hop cycle,
        # shared Device / Phone / IP)
        for det_name in DETECTORS:
            target_ids = gt["detectors"][det_name]
            assert len(target_ids) >= 1
            for target_id in target_ids:
                res = run_detectors(store, [det_name], [target_id], window_h=3)
                assert res[0].fired is True, f"{det_name} failed to fire on {target_id}"
                assert len(res[0].evidence) >= 1

        # Verify shared_device detects Device, Phone, and IP
        shared_res = run_detectors(
            store, ["shared_device"], gt["detectors"]["shared_device"], window_h=3
        )[0]
        found_types = {row["identifier_type"] for row in shared_res.rows}
        assert found_types == {"Device", "Phone", "IP"}

        # Verify cycle detects both 3-hop and 4-hop cycles
        cyc_res = run_detectors(store, ["cycle"], gt["detectors"]["cycle"], window_h=3)[0]
        found_hops = {row["hops"] for row in cyc_res.rows}
        assert found_hops == {3, 4}

        # Clean accounts trigger NOTHING across all 7 detectors
        for clean_id in gt["clean_accounts"]:
            results = run_detectors(store, list(DETECTORS), [clean_id], window_h=3)
            for res in results:
                assert res.fired is False, (
                    f"{res.name} falsely fired on clean account {clean_id}: {res.rows}"
                )

        # Verify 5 victims exist with is_victim=true
        victims = store.query(
            "MATCH (p:Person {is_victim: true})-[:OWNS]->(a:Account) "
            "RETURN p.id AS pid, a.id AS aid ORDER BY p.id"
        )
        assert len(victims) == 5
        assert [v["pid"] for v in victims] == ["V-01", "V-02", "V-03", "V-04", "V-05"]
