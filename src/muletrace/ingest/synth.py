"""Fallback generator if the IBM data cannot be downloaded (design §7, §16).

Generates accounts and transfers covering the 7 detectors / typologies so every detector
has deterministic positives and clean negatives with known ground truth.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from muletrace.graph.store import Store
from muletrace.ingest.transactions import ensure_transaction_schema

BASE_TS = datetime(2026, 6, 1, 9, 0, 0, tzinfo=UTC)
_BANKS: tuple[str, ...] = ("VCB", "TCB", "BIDV", "MBB", "VPB", "ACB", "CTG", "TPB")
_FORMATS: tuple[str, ...] = ("Napas247", "Wire", "FastTransfer")


def load_tiny_tx(store: Store) -> dict[str, list[str]]:
    """Load a ~20-account in-memory graph with all 7 detector positives + 1 clean control."""
    ensure_transaction_schema(store)

    persons: list[dict[str, Any]] = []
    accounts: list[dict[str, Any]] = []
    transfers: list[dict[str, Any]] = []
    devices: list[dict[str, str]] = []
    phones: list[dict[str, str]] = []
    ips: list[dict[str, str]] = []

    def add_entity(
        acc_id: str,
        person_id: str,
        role: str,
        *,
        is_victim: bool = False,
        bank: str = "VCB",
        device_id: str | None = None,
        phone: str | None = None,
        ip: str | None = None,
    ) -> None:
        persons.append({"id": person_id, "name": f"Person {person_id}", "is_victim": is_victim})
        accounts.append(
            {
                "id": acc_id,
                "bank": bank,
                "currency": "VND",
                "role": role,
                "person_id": person_id,
            }
        )
        if device_id:
            devices.append({"account_id": acc_id, "value": device_id})
        if phone:
            phones.append({"account_id": acc_id, "value": phone})
        if ip:
            ips.append({"account_id": acc_id, "value": ip})

    def add_tx(src: str, dst: str, amount: float, offset_min: int, fmt: str = "Napas247") -> None:
        transfers.append(
            {
                "src": src,
                "dst": dst,
                "amount": float(amount),
                "ts": BASE_TS + timedelta(minutes=offset_min),
                "format": fmt,
            }
        )

    # 1. Structuring (RF-STRUCT): ACC-STRUCT-01 receives 3 transfers in [9M, 10M) within 60 min
    add_entity("ACC-STRUCT-SRC-01", "P-STR-SRC-01", "sender", bank="TCB")
    add_entity("ACC-STRUCT-SRC-02", "P-STR-SRC-02", "sender", bank="MBB")
    add_entity("ACC-STRUCT-01", "P-STR-01", "structuring", bank="VCB")
    add_tx("ACC-STRUCT-SRC-01", "ACC-STRUCT-01", 9_500_000.0, 0)
    add_tx("ACC-STRUCT-SRC-01", "ACC-STRUCT-01", 9_700_000.0, 25)
    add_tx("ACC-STRUCT-SRC-02", "ACC-STRUCT-01", 9_850_000.0, 50)

    # 2. Rapid pass-through (RF-PASS): ACC-VIC-01 -> ACC-PASS-01 -> ACC-PASS-OUT-01 (10 min dwell)
    add_entity("ACC-VIC-01", "V-01", "victim", is_victim=True, bank="BIDV")
    add_entity("ACC-PASS-01", "P-PASS-01", "mule", bank="VPB")
    add_entity("ACC-PASS-OUT-01", "P-PASS-OUT-01", "collector", bank="ACB")
    add_tx("ACC-VIC-01", "ACC-PASS-01", 45_000_000.0, 10)
    add_tx("ACC-PASS-01", "ACC-PASS-OUT-01", 44_200_000.0, 20)

    # 3, 4, 5. Fan-out (RF-FANOUT) + Fan-in (RF-FANIN) + Scatter-gather (RF-SCATTER)
    # Dwell between scatter and gather is 45 min (> 30 min so no accidental rapid_pass_through)
    add_entity("ACC-FANOUT-01", "P-FO-01", "fan_out", bank="VCB")
    add_entity("ACC-FANIN-01", "P-FI-01", "fan_in", bank="CTG")
    for idx in range(1, 6):
        mid = f"ACC-MID-{idx:02d}"
        add_entity(mid, f"P-MID-{idx:02d}", "intermediary", bank=_BANKS[idx % len(_BANKS)])
        add_tx("ACC-FANOUT-01", mid, 4_000_000.0, idx * 5)
        add_tx(mid, "ACC-FANIN-01", 3_800_000.0, idx * 5 + 45)

    # 6. Cycle (RF-CYCLE): 3-hop circular flow (40 min between hops, total 80 min <= 3h)
    add_entity("ACC-CYC-01", "P-CYC-01", "cycle", bank="VCB")
    add_entity("ACC-CYC-02", "P-CYC-02", "cycle", bank="TCB")
    add_entity("ACC-CYC-03", "P-CYC-03", "cycle", bank="MBB")
    add_tx("ACC-CYC-01", "ACC-CYC-02", 30_000_000.0, 0)
    add_tx("ACC-CYC-02", "ACC-CYC-03", 29_500_000.0, 40)
    add_tx("ACC-CYC-03", "ACC-CYC-01", 29_000_000.0, 80)

    # 7. Shared device (RF-SHARED): two distinct persons sharing DEV-MULE-01
    add_entity(
        "ACC-SHARED-01",
        "P-SHARED-01",
        "mule",
        bank="TPB",
        device_id="DEV-MULE-01",
        phone="+84901000011",
        ip="103.200.10.11",
    )
    add_entity(
        "ACC-SHARED-02",
        "P-SHARED-02",
        "mule",
        bank="ACB",
        device_id="DEV-MULE-01",
        phone="+84901000012",
        ip="103.200.10.12",
    )

    # 8. Clean negative control: isolated, unique identities, spaced transfers, ordinary amounts
    add_entity(
        "ACC-CLEAN-01",
        "P-CLEAN-01",
        "clean",
        bank="VCB",
        device_id="DEV-CLEAN-01",
        phone="+84909000001",
        ip="10.200.0.1",
    )
    add_entity(
        "ACC-CLEAN-CP-01",
        "P-CLEAN-CP-01",
        "clean",
        bank="BIDV",
        device_id="DEV-CLEAN-CP-01",
        phone="+84909000002",
        ip="10.200.0.2",
    )
    add_tx("ACC-CLEAN-01", "ACC-CLEAN-CP-01", 1_500_000.0, 0)
    add_tx("ACC-CLEAN-01", "ACC-CLEAN-CP-01", 2_000_000.0, 7 * 24 * 60)

    store.write_rows(
        """
        UNWIND $rows AS r
        MERGE (p:Person {id: r.id})
        SET p.name = r.name, p.is_victim = r.is_victim
        """,
        persons,
    )
    store.write_rows(
        """
        UNWIND $rows AS r
        MERGE (a:Account {id: r.id})
        SET a.bank = r.bank, a.currency = r.currency, a.role = r.role
        WITH a, r
        MATCH (p:Person {id: r.person_id})
        MERGE (p)-[:OWNS]->(a)
        """,
        accounts,
    )
    store.write_rows(
        """
        UNWIND $rows AS r
        MATCH (a:Account {id: r.src}), (b:Account {id: r.dst})
        CREATE (a)-[:SENT {amount: r.amount, ts: r.ts, format: r.format}]->(b)
        """,
        transfers,
    )
    if devices:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Account {id: r.account_id})
            MERGE (d:Device {id: r.value})
            MERGE (a)-[:USES_DEVICE]->(d)
            """,
            devices,
        )
    if phones:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Account {id: r.account_id})
            MERGE (ph:Phone {number: r.value})
            MERGE (a)-[:USES_PHONE]->(ph)
            """,
            phones,
        )
    if ips:
        store.write_rows(
            """
            UNWIND $rows AS r
            MATCH (a:Account {id: r.account_id})
            MERGE (ip:IP {address: r.value})
            MERGE (a)-[:USES_IP]->(ip)
            """,
            ips,
        )

    return {
        "structuring": ["ACC-STRUCT-01"],
        "rapid_pass_through": ["ACC-PASS-01"],
        "fan_out": ["ACC-FANOUT-01"],
        "fan_in": ["ACC-FANIN-01"],
        "scatter_gather": ["ACC-FANOUT-01", "ACC-FANIN-01"],
        "cycle": ["ACC-CYC-01", "ACC-CYC-02", "ACC-CYC-03"],
        "shared_device": ["ACC-SHARED-01", "ACC-SHARED-02"],
        "clean": ["ACC-CLEAN-01"],
        "victims": ["ACC-VIC-01"],
    }


def generate(out_dir: Path, n_accounts: int = 5_000, seed: int = 7) -> dict[str, int]:
    """Generate deterministic parquet transaction data + ground_truth.json."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)

    persons: list[dict[str, Any]] = []
    accounts: list[dict[str, Any]] = []
    transfers: list[dict[str, Any]] = []
    identities: list[dict[str, str]] = []
    seen_accounts: set[str] = set()
    id_seq = 0

    def add_account(
        acc_id: str,
        person_id: str,
        role: str,
        *,
        name: str | None = None,
        is_victim: bool = False,
        bank: str | None = None,
        device_id: str | None = None,
        phone: str | None = None,
        ip: str | None = None,
    ) -> None:
        nonlocal id_seq
        if acc_id in seen_accounts:
            return
        seen_accounts.add(acc_id)
        id_seq += 1
        persons.append(
            {
                "id": person_id,
                "name": name or f"Synthetic Holder {person_id}",
                "is_victim": is_victim,
            }
        )
        accounts.append(
            {
                "id": acc_id,
                "bank": bank or _BANKS[id_seq % len(_BANKS)],
                "currency": "VND",
                "role": role,
                "person_id": person_id,
            }
        )
        identities.append(
            {"account_id": acc_id, "kind": "device", "value": device_id or f"DEV-UNIQ-{id_seq:06d}"}
        )
        identities.append(
            {
                "account_id": acc_id,
                "kind": "phone",
                "value": phone or f"+8491{1000000 + id_seq:07d}",
            }
        )
        ip_val = ip or (
            f"10.{(id_seq // 60025) % 245}.{(id_seq // 245) % 245}.{(id_seq % 245) + 2}"
        )
        identities.append({"account_id": acc_id, "kind": "ip", "value": ip_val})

    def add_tx(src: str, dst: str, amount: float, ts: datetime, fmt: str = "Napas247") -> None:
        transfers.append(
            {
                "src": src,
                "dst": dst,
                "amount": float(amount),
                "ts": ts,
                "format": fmt,
            }
        )

    # --- 1. Demo Victims (V-01 .. V-05) ---
    for i in range(1, 6):
        add_account(
            f"ACC-VIC-{i:02d}",
            f"V-{i:02d}",
            "victim",
            name=f"Demo Victim {i:02d}",
            is_victim=True,
            bank=_BANKS[i % len(_BANKS)],
        )

    # --- 2. Structuring (RF-STRUCT) ---
    # ACC-STRUCT-01: receives 4 near-10M VND transfers within 75 min (including from V-02)
    add_account("ACC-STRUCT-01", "P-STRUCT-01", "structuring", bank="VCB")
    add_account("ACC-STRUCT-SRC-01", "P-STRUCT-SRC-01", "structuring_src", bank="TCB")
    for src, amt, mins in (
        ("ACC-VIC-02", 9_500_000.0, 0),
        ("ACC-STRUCT-SRC-01", 9_650_000.0, 20),
        ("ACC-VIC-02", 9_750_000.0, 45),
        ("ACC-STRUCT-SRC-01", 9_850_000.0, 70),
    ):
        add_tx(src, "ACC-STRUCT-01", amt, BASE_TS + timedelta(minutes=mins))

    # ACC-STRUCT-02: receives 4 near-10M VND transfers within 90 min
    add_account("ACC-STRUCT-02", "P-STRUCT-02", "structuring", bank="MBB")
    add_account("ACC-STRUCT-SRC-02", "P-STRUCT-SRC-02", "structuring_src", bank="VPB")
    add_account("ACC-STRUCT-SRC-03", "P-STRUCT-SRC-03", "structuring_src", bank="ACB")
    for src, amt, mins in (
        ("ACC-STRUCT-SRC-02", 9_200_000.0, 10),
        ("ACC-STRUCT-SRC-03", 9_400_000.0, 35),
        ("ACC-STRUCT-SRC-02", 9_900_000.0, 65),
        ("ACC-STRUCT-SRC-03", 9_550_000.0, 95),
    ):
        add_tx(src, "ACC-STRUCT-02", amt, BASE_TS + timedelta(minutes=mins))

    # ACC-STRUCT-03: outgoing split structuring across 4 distinct receivers within 80 min
    add_account("ACC-STRUCT-03", "P-STRUCT-03", "structuring", bank="BIDV")
    for idx, amt in enumerate((9_300_000.0, 9_600_000.0, 9_800_000.0, 9_450_000.0), start=1):
        dst = f"ACC-STRUCT-DST-{idx:02d}"
        add_account(dst, f"P-STRUCT-DST-{idx:02d}", "structuring_dst")
        add_tx("ACC-STRUCT-03", dst, amt, BASE_TS + timedelta(minutes=idx * 20))

    # --- 3. Rapid pass-through (RF-PASS) & Shared device ring (RF-SHARED) ---
    # Chain 1: V-01 -> ACC-PASS-01 (10m) -> ACC-PASS-OUT-01 (12m) -> ACC-PASS-END-01
    add_account("ACC-PASS-01", "P-PASS-01", "mule", bank="VPB")
    add_account("ACC-PASS-OUT-01", "P-PASS-OUT-01", "mule", bank="TCB")
    add_account("ACC-PASS-END-01", "P-PASS-END-01", "collector", bank="ACB")
    add_tx("ACC-VIC-01", "ACC-PASS-01", 48_000_000.0, BASE_TS + timedelta(minutes=5))
    add_tx("ACC-PASS-01", "ACC-PASS-OUT-01", 47_200_000.0, BASE_TS + timedelta(minutes=15))
    add_tx("ACC-PASS-OUT-01", "ACC-PASS-END-01", 46_500_000.0, BASE_TS + timedelta(minutes=27))

    # Shared device / phone / IP accounts
    add_account(
        "ACC-SHARED-01",
        "P-SHARED-01",
        "mule",
        bank="TPB",
        device_id="DEV-MULE-01",
        phone="+84901000201",
        ip="103.200.10.51",
    )
    add_account(
        "ACC-SHARED-02",
        "P-SHARED-02",
        "mule",
        bank="ACB",
        device_id="DEV-MULE-01",
        phone="+84901000202",
        ip="103.200.10.55",
    )
    add_account(
        "ACC-SHARED-03",
        "P-SHARED-03",
        "mule",
        bank="MBB",
        device_id="DEV-MULE-03",
        phone="+84901000101",
        ip="103.200.10.55",
    )
    add_account(
        "ACC-SHARED-04",
        "P-SHARED-04",
        "mule",
        bank="VCB",
        device_id="DEV-MULE-04",
        phone="+84901000101",
        ip="103.200.10.54",
    )

    # Chain 2: V-05 -> ACC-PASS-02 (8m) -> ACC-SHARED-01
    add_account("ACC-PASS-02", "P-PASS-02", "mule", bank="CTG")
    add_tx("ACC-VIC-05", "ACC-PASS-02", 42_000_000.0, BASE_TS + timedelta(minutes=12))
    add_tx("ACC-PASS-02", "ACC-SHARED-01", 41_500_000.0, BASE_TS + timedelta(minutes=20))

    # Chain 3: ACC-PASS-SRC-03 -> ACC-PASS-03 (15m) -> ACC-PASS-OUT-03
    add_account("ACC-PASS-SRC-03", "P-PASS-SRC-03", "sender", bank="VCB")
    add_account("ACC-PASS-03", "P-PASS-03", "mule", bank="TCB")
    add_account("ACC-PASS-OUT-03", "P-PASS-OUT-03", "collector", bank="BIDV")
    add_tx("ACC-PASS-SRC-03", "ACC-PASS-03", 28_000_000.0, BASE_TS + timedelta(minutes=30))
    add_tx("ACC-PASS-03", "ACC-PASS-OUT-03", 27_400_000.0, BASE_TS + timedelta(minutes=45))

    # --- 4. Fan-out (RF-FANOUT) ---
    # ACC-FANOUT-01 (funded by V-04): sends 4.2M each to 6 distinct receivers within 75 min
    add_account("ACC-FANOUT-01", "P-FANOUT-01", "fan_out", bank="VCB")
    add_tx("ACC-VIC-04", "ACC-FANOUT-01", 55_000_000.0, BASE_TS + timedelta(minutes=2))
    for i in range(1, 7):
        dst = f"ACC-FANOUT-DST-{i:02d}"
        add_account(dst, f"P-FANOUT-DST-{i:02d}", "fan_out_dst")
        add_tx("ACC-FANOUT-01", dst, 4_200_000.0, BASE_TS + timedelta(minutes=10 + i * 10))

    # ACC-FANOUT-02: sends 3.8M each to 7 distinct receivers within 90 min
    add_account("ACC-FANOUT-02", "P-FANOUT-02", "fan_out", bank="TCB")
    for i in range(7, 14):
        dst = f"ACC-FANOUT-DST-{i:02d}"
        add_account(dst, f"P-FANOUT-DST-{i:02d}", "fan_out_dst")
        add_tx("ACC-FANOUT-02", dst, 3_800_000.0, BASE_TS + timedelta(minutes=15 + (i - 7) * 12))

    # --- 5. Fan-in (RF-FANIN) ---
    # ACC-FANIN-01: receives 3.5M each from 6 distinct senders within 80 min
    add_account("ACC-FANIN-01", "P-FANIN-01", "fan_in", bank="MBB")
    for i in range(1, 7):
        src = f"ACC-FANIN-SRC-{i:02d}"
        add_account(src, f"P-FANIN-SRC-{i:02d}", "fan_in_src")
        add_tx(src, "ACC-FANIN-01", 3_500_000.0, BASE_TS + timedelta(minutes=5 + i * 12))

    # ACC-FANIN-02: receives 4.1M each from 7 distinct senders within 95 min
    add_account("ACC-FANIN-02", "P-FANIN-02", "fan_in", bank="CTG")
    for i in range(7, 14):
        src = f"ACC-FANIN-SRC-{i:02d}"
        add_account(src, f"P-FANIN-SRC-{i:02d}", "fan_in_src")
        add_tx(src, "ACC-FANIN-02", 4_100_000.0, BASE_TS + timedelta(minutes=8 + (i - 7) * 13))

    # --- 6. Scatter-gather (RF-SCATTER) ---
    # Pattern 1 (funded by V-03): ACC-SCAT-SRC-01 -> 3 mids -> ACC-SCAT-COL-01 (45m dwell)
    add_account("ACC-SCAT-SRC-01", "P-SCAT-SRC-01", "scatter_src", bank="BIDV")
    add_account("ACC-SCAT-COL-01", "P-SCAT-COL-01", "scatter_col", bank="ACB")
    add_tx("ACC-VIC-03", "ACC-SCAT-SRC-01", 60_000_000.0, BASE_TS + timedelta(minutes=0))
    for i in range(1, 4):
        mid = f"ACC-SCAT-MID-{i:02d}"
        add_account(mid, f"P-SCAT-MID-{i:02d}", "scatter_mid")
        add_tx("ACC-SCAT-SRC-01", mid, 20_000_000.0, BASE_TS + timedelta(minutes=10 + i * 5))
        add_tx(mid, "ACC-SCAT-COL-01", 19_600_000.0, BASE_TS + timedelta(minutes=55 + i * 5))

    # Pattern 2: ACC-SCAT-SRC-02 -> 3 mids -> ACC-SCAT-COL-02 (50m dwell)
    add_account("ACC-SCAT-SRC-02", "P-SCAT-SRC-02", "scatter_src", bank="VPB")
    add_account("ACC-SCAT-COL-02", "P-SCAT-COL-02", "scatter_col", bank="TPB")
    for i in range(4, 7):
        mid = f"ACC-SCAT-MID-{i:02d}"
        add_account(mid, f"P-SCAT-MID-{i:02d}", "scatter_mid")
        add_tx("ACC-SCAT-SRC-02", mid, 18_000_000.0, BASE_TS + timedelta(minutes=15 + (i - 4) * 5))
        add_tx(mid, "ACC-SCAT-COL-02", 17_500_000.0, BASE_TS + timedelta(minutes=65 + (i - 4) * 5))

    # --- 7. Cycle (RF-CYCLE) ---
    # 3-hop cycle: ACC-CYC-01 -> ACC-CYC-02 -> ACC-CYC-03 -> ACC-CYC-01
    for i in range(1, 4):
        add_account(f"ACC-CYC-{i:02d}", f"P-CYC-{i:02d}", "cycle")
    add_tx("ACC-CYC-01", "ACC-CYC-02", 32_000_000.0, BASE_TS + timedelta(minutes=0))
    add_tx("ACC-CYC-02", "ACC-CYC-03", 31_800_000.0, BASE_TS + timedelta(minutes=40))
    add_tx("ACC-CYC-03", "ACC-CYC-01", 31_500_000.0, BASE_TS + timedelta(minutes=80))

    # 4-hop cycle: ACC-CYC-04 -> ACC-CYC-05 -> ACC-CYC-06 -> ACC-CYC-07 -> ACC-CYC-04
    for i in range(4, 8):
        add_account(f"ACC-CYC-{i:02d}", f"P-CYC-{i:02d}", "cycle")
    add_tx("ACC-CYC-04", "ACC-CYC-05", 24_000_000.0, BASE_TS + timedelta(minutes=5))
    add_tx("ACC-CYC-05", "ACC-CYC-06", 23_700_000.0, BASE_TS + timedelta(minutes=40))
    add_tx("ACC-CYC-06", "ACC-CYC-07", 23_400_000.0, BASE_TS + timedelta(minutes=75))
    add_tx("ACC-CYC-07", "ACC-CYC-04", 23_100_000.0, BASE_TS + timedelta(minutes=110))

    # --- 8. Clean negative-control accounts (ACC-CLEAN-01 .. ACC-CLEAN-10) ---
    clean_accounts: list[str] = []
    for i in range(1, 11):
        clean_id = f"ACC-CLEAN-{i:02d}"
        cp_id = f"ACC-CLEAN-CP-{i:02d}"
        clean_accounts.append(clean_id)
        add_account(clean_id, f"P-CLEAN-{i:02d}", "clean")
        add_account(cp_id, f"P-CLEAN-CP-{i:02d}", "clean_counterparty")
        # Two ordinary transfers spaced 7 days apart, well below 9M threshold, no pass-through
        add_tx(clean_id, cp_id, 1_200_000.0 + i * 100_000.0, BASE_TS - timedelta(days=14 + i))
        add_tx(clean_id, cp_id, 2_100_000.0 + i * 100_000.0, BASE_TS - timedelta(days=7 + i))

    # --- 9. Background traffic (strictly isolated from planted & clean accounts) ---
    n_bg = max(20, n_accounts - len(accounts))
    bg_ids: list[str] = []
    for i in range(1, n_bg + 1):
        bg_id = f"ACC-BG-{i:05d}"
        bg_ids.append(bg_id)
        add_account(bg_id, f"P-BG-{i:05d}", "background")

    bg_start = datetime(2026, 3, 1, 0, 0, 0, tzinfo=UTC)
    span_minutes = 90 * 24 * 60  # 90 days before BASE_TS
    n_bg_edges = n_bg * 10
    for _ in range(n_bg_edges):
        src_idx = rng.randrange(n_bg)
        dst_idx = rng.randrange(n_bg - 1)
        if dst_idx >= src_idx:
            dst_idx += 1
        amount = float(rng.randint(15, 750) * 10_000)  # 150k - 7.5M VND (below 9M)
        ts = bg_start + timedelta(minutes=rng.randrange(span_minutes))
        fmt = rng.choice(_FORMATS)
        add_tx(bg_ids[src_idx], bg_ids[dst_idx], amount, ts, fmt=fmt)

    # Write parquet files
    pl.DataFrame(persons).write_parquet(out_dir / "persons.parquet")
    pl.DataFrame(accounts).write_parquet(out_dir / "accounts.parquet")
    pl.DataFrame(
        transfers,
        schema={
            "src": pl.Utf8,
            "dst": pl.Utf8,
            "amount": pl.Float64,
            "ts": pl.Datetime("us", "UTC"),
            "format": pl.Utf8,
        },
    ).write_parquet(out_dir / "transfers.parquet")
    pl.DataFrame(identities).write_parquet(out_dir / "identities.parquet")

    ground_truth: dict[str, Any] = {
        "seed": seed,
        "base_ts": BASE_TS.isoformat(),
        "victims": {f"V-{i:02d}": f"ACC-VIC-{i:02d}" for i in range(1, 6)},
        "detectors": {
            "structuring": ["ACC-STRUCT-01", "ACC-STRUCT-02", "ACC-STRUCT-03"],
            "rapid_pass_through": [
                "ACC-PASS-01",
                "ACC-PASS-OUT-01",
                "ACC-PASS-02",
                "ACC-PASS-03",
            ],
            "fan_out": ["ACC-FANOUT-01", "ACC-FANOUT-02"],
            "fan_in": ["ACC-FANIN-01", "ACC-FANIN-02"],
            "scatter_gather": [
                "ACC-SCAT-SRC-01",
                "ACC-SCAT-COL-01",
                "ACC-SCAT-SRC-02",
                "ACC-SCAT-COL-02",
            ],
            "cycle": [
                "ACC-CYC-01",
                "ACC-CYC-02",
                "ACC-CYC-03",
                "ACC-CYC-04",
                "ACC-CYC-05",
                "ACC-CYC-06",
                "ACC-CYC-07",
            ],
            "shared_device": [
                "ACC-SHARED-01",
                "ACC-SHARED-02",
                "ACC-SHARED-03",
                "ACC-SHARED-04",
            ],
        },
        "shared_identifiers": {
            "Device": "DEV-MULE-01",
            "Phone": "+84901000101",
            "IP": "103.200.10.55",
        },
        "clean_accounts": clean_accounts,
    }
    (out_dir / "ground_truth.json").write_text(json.dumps(ground_truth, indent=2), encoding="utf-8")

    return {
        "persons": len(persons),
        "accounts": len(accounts),
        "transfers": len(transfers),
        "identities": len(identities),
    }
