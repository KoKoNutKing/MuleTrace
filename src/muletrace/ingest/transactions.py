"""Transaction layer ingest (design §7B).

IBM AML HI-Small CSV -> cut a 50-100k edge subgraph with polars -> overlay generated
identities (Person, Phone, Device, IP) -> add 5 demo victims -> add VND accounts with
near-10M structuring -> load Account and (Account)-[:SENT {amount, ts, format}]->(Account).

Raw downloads go to data/raw/ (git-ignored). Only the cut subgraph is committed.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

from muletrace.config import DATA_DIR
from muletrace.graph.store import Store

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE CONSTRAINT account_id_key IF NOT EXISTS FOR (a:Account) REQUIRE a.id IS NODE KEY",
    "CREATE INDEX person_id_idx IF NOT EXISTS FOR (p:Person) ON (p.id)",
    "CREATE INDEX device_id_idx IF NOT EXISTS FOR (d:Device) ON (d.id)",
    "CREATE INDEX phone_number_idx IF NOT EXISTS FOR (p:Phone) ON (p.number)",
    "CREATE INDEX ip_address_idx IF NOT EXISTS FOR (i:IP) ON (i.address)",
)

_VIET_BANKS: tuple[str, ...] = (
    "VCB",
    "TCB",
    "BIDV",
    "MBB",
    "VPB",
    "ACB",
    "CTG",
    "TPB",
)


def ensure_transaction_schema(store: Store) -> None:
    """Create NODE KEY constraint on Account.id and indexes on identity nodes."""
    for stmt in _SCHEMA_STATEMENTS:
        store.write(stmt)


def _to_utc_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    raise TypeError(f"unsupported timestamp value: {type(value)!r}")


def cut_ibm_subgraph(csv_path: Path, max_edges: int = 100_000, seed: int = 7) -> Path:
    """Cut a connected subgraph rich in laundering patterns; write parquet under data/."""
    out_dir = DATA_DIR / "transactions"
    out_dir.mkdir(parents=True, exist_ok=True)

    df = pl.read_csv(csv_path, infer_schema_length=10_000)
    cols = df.columns
    # IBM HI-Small has duplicate "Account" column names (polars renames 2nd to Account_duplicated_0)
    src_col = cols[2]
    dst_col = cols[4]
    from_bank_col = cols[1]
    to_bank_col = cols[3]
    ts_col = cols[0]
    amount_col = cols[5]
    currency_col = cols[6]
    format_col = cols[9]
    laundering_col = cols[10]

    normalized = df.select(
        pl.col(src_col).cast(pl.Utf8).alias("src"),
        pl.col(dst_col).cast(pl.Utf8).alias("dst"),
        pl.col(from_bank_col).cast(pl.Utf8).alias("src_bank"),
        pl.col(to_bank_col).cast(pl.Utf8).alias("dst_bank"),
        pl.col(amount_col).cast(pl.Float64).alias("amount"),
        pl.col(currency_col).cast(pl.Utf8).alias("currency"),
        pl.col(format_col).cast(pl.Utf8).alias("format"),
        pl.col(ts_col)
        .str.strptime(pl.Datetime("us"), "%Y/%m/%d %H:%M", strict=False)
        .dt.replace_time_zone("UTC")
        .alias("ts"),
        pl.col(laundering_col).cast(pl.Int64).alias("is_laundering"),
    ).drop_nulls(["ts", "amount"])

    # Keep all laundering edges plus connected 1-hop neighborhood edges up to max_edges
    laundering = normalized.filter(pl.col("is_laundering") == 1)
    seed_accounts = pl.concat(
        [laundering.select(pl.col("src").alias("id")), laundering.select(pl.col("dst").alias("id"))]
    ).unique()

    neighbor_edges = normalized.filter(
        (pl.col("is_laundering") == 0)
        & (
            pl.col("src").is_in(seed_accounts["id"].implode())
            | pl.col("dst").is_in(seed_accounts["id"].implode())
        )
    )

    remaining = max(0, max_edges - laundering.height)
    if neighbor_edges.height > remaining:
        neighbor_edges = neighbor_edges.sample(n=remaining, seed=seed, shuffle=True)

    cut = pl.concat([laundering, neighbor_edges])

    src_accs = cut.select(
        pl.col("src").alias("id"),
        pl.col("src_bank").alias("bank"),
        pl.col("currency"),
    )
    dst_accs = cut.select(
        pl.col("dst").alias("id"),
        pl.col("dst_bank").alias("bank"),
        pl.col("currency"),
    )
    accounts = (
        pl.concat([src_accs, dst_accs])
        .unique(subset=["id"], keep="first")
        .with_columns(
            pl.lit("ibm").alias("role"),
            pl.concat_str([pl.lit("P-"), pl.col("id")]).alias("person_id"),
        )
    )
    transfers = cut.select(["src", "dst", "amount", "ts", "format"])

    accounts.write_parquet(out_dir / "accounts.parquet")
    transfers.write_parquet(out_dir / "transfers.parquet")
    return out_dir


def overlay_identities(seed: int = 7, data_dir: Path | None = None) -> None:
    """Generate fake people, phones, devices, IPs; some shared between mule accounts."""
    target_dir = data_dir or (DATA_DIR / "transactions")
    rng = random.Random(seed)
    accounts = pl.read_parquet(target_dir / "accounts.parquet")
    acc_ids: list[str] = accounts["id"].to_list()

    persons_rows: list[dict[str, Any]] = []
    identities_rows: list[dict[str, Any]] = []
    person_ids: list[str] = []

    shared_devices = [f"DEV-IBM-SHARED-{i:02d}" for i in range(1, 6)]
    for idx, acc_id in enumerate(acc_ids):
        pid = f"P-IBM-{idx + 1:05d}"
        person_ids.append(pid)
        persons_rows.append(
            {
                "id": pid,
                "name": f"Synthetic Person {idx + 1:05d}",
                "is_victim": False,
            }
        )
        # Share devices among the first 10 accounts in pairs
        dev_id = shared_devices[idx // 2] if idx < 10 else f"DEV-IBM-{idx + 1:05d}"
        phone_num = f"+8490{1000000 + idx:07d}"
        ip_addr = f"10.{(idx // 62500) % 250}.{(idx // 250) % 250}.{(idx % 250) + 1}"
        if idx >= 10 and rng.random() < 0.002:
            dev_id = rng.choice(shared_devices)
        identities_rows.append({"account_id": acc_id, "kind": "device", "value": dev_id})
        identities_rows.append({"account_id": acc_id, "kind": "phone", "value": phone_num})
        identities_rows.append({"account_id": acc_id, "kind": "ip", "value": ip_addr})

    updated_accounts = accounts.with_columns(pl.Series("person_id", person_ids))
    updated_accounts.write_parquet(target_dir / "accounts.parquet")
    pl.DataFrame(persons_rows).write_parquet(target_dir / "persons.parquet")
    pl.DataFrame(identities_rows).write_parquet(target_dir / "identities.parquet")


def add_victims_and_vnd_structuring(seed: int = 7, data_dir: Path | None = None) -> None:
    """Append 5 victims V-01..V-05 and VND accounts with near-10M transfers in short windows."""
    target_dir = data_dir or (DATA_DIR / "transactions")
    rng = random.Random(seed)
    base_ts = datetime(2026, 6, 1, 9, 0, 0, tzinfo=UTC)

    persons_df = pl.read_parquet(target_dir / "persons.parquet")
    accounts_df = pl.read_parquet(target_dir / "accounts.parquet")
    transfers_df = pl.read_parquet(target_dir / "transfers.parquet")
    identities_df = pl.read_parquet(target_dir / "identities.parquet")

    new_persons: list[dict[str, Any]] = []
    new_accounts: list[dict[str, Any]] = []
    new_transfers: list[dict[str, Any]] = []
    new_identities: list[dict[str, Any]] = []

    for i in range(1, 6):
        pid = f"V-{i:02d}"
        aid = f"ACC-VIC-{i:02d}"
        new_persons.append({"id": pid, "name": f"Demo Victim {i:02d}", "is_victim": True})
        new_accounts.append(
            {
                "id": aid,
                "bank": _VIET_BANKS[i % len(_VIET_BANKS)],
                "currency": "VND",
                "role": "victim",
                "person_id": pid,
            }
        )
        new_identities.append({"account_id": aid, "kind": "device", "value": f"DEV-VIC-{i:02d}"})
        new_identities.append({"account_id": aid, "kind": "phone", "value": f"+849800000{i:02d}"})
        new_identities.append({"account_id": aid, "kind": "ip", "value": f"10.99.0.{i}"})

    # Add a VND structuring mule receiving 4 near-10M transfers within 75 minutes
    mule_pid = "P-VND-STRUCT-01"
    mule_aid = "ACC-VND-STRUCT-01"
    new_persons.append({"id": mule_pid, "name": "VND Mule Struct 01", "is_victim": False})
    new_accounts.append(
        {
            "id": mule_aid,
            "bank": "VCB",
            "currency": "VND",
            "role": "structuring",
            "person_id": mule_pid,
        }
    )
    new_identities.append({"account_id": mule_aid, "kind": "device", "value": "DEV-VND-STR-01"})

    for k, amt in enumerate((9_500_000.0, 9_700_000.0, 9_800_000.0, 9_600_000.0)):
        src_aid = "ACC-VIC-01" if k < 2 else "ACC-VIC-02"
        new_transfers.append(
            {
                "src": src_aid,
                "dst": mule_aid,
                "amount": amt + rng.choice((0.0, 50_000.0)),
                "ts": base_ts + timedelta(minutes=k * 20),
                "format": "Napas247",
            }
        )

    pl.concat([persons_df, pl.DataFrame(new_persons)]).unique(subset=["id"]).write_parquet(
        target_dir / "persons.parquet"
    )
    pl.concat([accounts_df, pl.DataFrame(new_accounts)]).unique(subset=["id"]).write_parquet(
        target_dir / "accounts.parquet"
    )
    new_tx_df = pl.DataFrame(
        new_transfers,
        schema={
            "src": pl.Utf8,
            "dst": pl.Utf8,
            "amount": pl.Float64,
            "ts": pl.Datetime("us", "UTC"),
            "format": pl.Utf8,
        },
    )
    pl.concat([transfers_df, new_tx_df]).write_parquet(target_dir / "transfers.parquet")
    pl.concat([identities_df, pl.DataFrame(new_identities)]).write_parquet(
        target_dir / "identities.parquet"
    )


def ingest_transactions(store: Store, data_dir: Path) -> dict[str, int]:
    """Bulk load parquet files with `store.write_rows` (UNWIND batches); return counts."""
    ensure_transaction_schema(store)

    persons_df = pl.read_parquet(data_dir / "persons.parquet")
    accounts_df = pl.read_parquet(data_dir / "accounts.parquet")
    transfers_df = pl.read_parquet(data_dir / "transfers.parquet")
    identities_df = pl.read_parquet(data_dir / "identities.parquet")

    persons_count = store.write_rows(
        """
        UNWIND $rows AS r
        MERGE (p:Person {id: r.id})
        SET p.name = r.name, p.is_victim = r.is_victim
        """,
        persons_df.iter_rows(named=True),
    )

    accounts_count = store.write_rows(
        """
        UNWIND $rows AS r
        MERGE (a:Account {id: r.id})
        SET a.bank = r.bank, a.currency = r.currency, a.role = r.role
        WITH a, r
        MATCH (p:Person {id: r.person_id})
        MERGE (p)-[:OWNS]->(a)
        """,
        accounts_df.iter_rows(named=True),
    )

    tx_rows = (
        {
            "src": str(row["src"]),
            "dst": str(row["dst"]),
            "amount": float(row["amount"]),
            "ts": _to_utc_datetime(row["ts"]),
            "format": str(row["format"]),
        }
        for row in transfers_df.iter_rows(named=True)
    )
    transfers_count = store.write_rows(
        """
        UNWIND $rows AS r
        MATCH (a:Account {id: r.src}), (b:Account {id: r.dst})
        CREATE (a)-[:SENT {amount: r.amount, ts: r.ts, format: r.format}]->(b)
        """,
        tx_rows,
    )

    devices_df = identities_df.filter(pl.col("kind") == "device")
    phones_df = identities_df.filter(pl.col("kind") == "phone")
    ips_df = identities_df.filter(pl.col("kind") == "ip")

    unique_devices = devices_df.select(pl.col("value").alias("id")).unique()
    unique_phones = phones_df.select(pl.col("value").alias("number")).unique()
    unique_ips = ips_df.select(pl.col("value").alias("address")).unique()

    devices_count = store.write_rows(
        "UNWIND $rows AS r MERGE (:Device {id: r.id})",
        unique_devices.iter_rows(named=True),
    )
    phones_count = store.write_rows(
        "UNWIND $rows AS r MERGE (:Phone {number: r.number})",
        unique_phones.iter_rows(named=True),
    )
    ips_count = store.write_rows(
        "UNWIND $rows AS r MERGE (:IP {address: r.address})",
        unique_ips.iter_rows(named=True),
    )

    store.write_rows(
        """
        UNWIND $rows AS r
        MATCH (a:Account {id: r.account_id}), (d:Device {id: r.value})
        MERGE (a)-[:USES_DEVICE]->(d)
        """,
        devices_df.select(["account_id", "value"]).iter_rows(named=True),
    )
    store.write_rows(
        """
        UNWIND $rows AS r
        MATCH (a:Account {id: r.account_id}), (ph:Phone {number: r.value})
        MERGE (a)-[:USES_PHONE]->(ph)
        """,
        phones_df.select(["account_id", "value"]).iter_rows(named=True),
    )
    store.write_rows(
        """
        UNWIND $rows AS r
        MATCH (a:Account {id: r.account_id}), (ip:IP {address: r.value})
        MERGE (a)-[:USES_IP]->(ip)
        """,
        ips_df.select(["account_id", "value"]).iter_rows(named=True),
    )

    return {
        "persons": persons_count,
        "accounts": accounts_count,
        "transfers": transfers_count,
        "devices": devices_count,
        "phones": phones_count,
        "ips": ips_count,
    }
