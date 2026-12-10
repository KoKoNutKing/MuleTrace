"""Detector catalogue: one .cypher file per detector in detectors/ (design §5, §8).

Each RedFlag node points to a Detector node by name via DETECTED_BY. A detector that
returns rows "fires"; its rows become [S#] stats or [P#] paths in the evidence pack.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from muletrace.config import DETECTORS_DIR, get_settings
from muletrace.graph.store import Store
from muletrace.models import Evidence

DETECTORS: tuple[str, ...] = (
    "structuring",
    "rapid_pass_through",
    "fan_out",
    "fan_in",
    "scatter_gather",
    "cycle",
    "shared_device",
)

DETECTOR_TO_REDFLAG: dict[str, str] = {
    "structuring": "RF-STRUCT",
    "rapid_pass_through": "RF-PASS",
    "fan_out": "RF-FANOUT",
    "fan_in": "RF-FANIN",
    "scatter_gather": "RF-SCATTER",
    "cycle": "RF-CYCLE",
    "shared_device": "RF-SHARED",
}

_TWO_HOP_NEIGHBORS_CYPHER = """
MATCH (seed:Account)
WHERE seed.id IN $ids
OPTIONAL MATCH (seed)-[:SENT*1..2]-(nbr:Account)
WHERE COUNT { (nbr)-[:SENT]-() } <= $max_degree
WITH collect(DISTINCT seed.id) + collect(DISTINCT nbr.id) AS all_ids
UNWIND all_ids AS aid
WITH DISTINCT aid
WHERE aid IS NOT NULL
RETURN aid AS id
LIMIT 500
"""


@dataclass
class DetectorResult:
    name: str
    fired: bool
    rows: list[dict[str, Any]]
    evidence: list[Evidence]


def load_detector(name: str) -> str:
    if name not in DETECTORS:
        raise KeyError(f"unknown detector: {name}")
    return (DETECTORS_DIR / f"{name}.cypher").read_text(encoding="utf-8")


def _expand_two_hop(store: Store, account_ids: list[str], max_degree: int) -> list[str]:
    """Expand seed account IDs to include 1- and 2-hop SENT neighbors (bounded)."""
    rows = store.query(
        _TWO_HOP_NEIGHBORS_CYPHER,
        {"ids": account_ids, "max_degree": max_degree},
    )
    expanded = [str(r["id"]) for r in rows if r.get("id") is not None]
    # Preserve non-empty seed list if none matched in graph so $ids never becomes None.
    return expanded if expanded else list(account_ids)


def _dedup_preserve(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _fmt_amount(amount: float) -> str:
    return f"{amount:,.0f}"


def _row_to_evidence(name: str, row: dict[str, Any]) -> Evidence:
    red_flag = DETECTOR_TO_REDFLAG[name]

    if name == "structuring":
        account = str(row["account"])
        n = int(row["n"])
        total = float(row["total"])
        senders = [str(s) for s in row.get("senders", [])]
        accounts = _dedup_preserve([account, *senders])
        return Evidence(
            id=f"stat:structuring:{account}",
            kind="stat",
            content=(
                f"Structuring ({red_flag}): account {account} involved in {n} near-threshold "
                f"transfers totaling {_fmt_amount(total)} VND "
                f"(senders: {', '.join(senders)})."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "account": account,
                "n": n,
                "total": total,
                "senders": senders,
            },
        )

    if name == "rapid_pass_through":
        src = str(row["src"])
        mule = str(row["mule"])
        dst = str(row["dst"])
        in_amt = float(row["in_amount"])
        out_amt = float(row["out_amount"])
        dwell_min = float(row["dwell_min"])
        accounts = _dedup_preserve([src, mule, dst])
        return Evidence(
            id=f"path:rapid_pass_through:{src}->{mule}->{dst}",
            kind="path",
            content=(
                f"Rapid pass-through ({red_flag}): {src} -> {mule} ({_fmt_amount(in_amt)}) "
                f"-> {dst} ({_fmt_amount(out_amt)}) in {dwell_min:.1f} min."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "src": src,
                "mule": mule,
                "dst": dst,
                "in_amount": in_amt,
                "out_amount": out_amt,
                "dwell_min": dwell_min,
            },
        )

    if name == "fan_out":
        account = str(row["account"])
        n_receivers = int(row["n_receivers"])
        total = float(row["total"])
        receivers = [str(r) for r in row.get("receivers", [])]
        accounts = _dedup_preserve([account, *receivers])
        return Evidence(
            id=f"stat:fan_out:{account}",
            kind="stat",
            content=(
                f"Fan-out ({red_flag}): account {account} sent {_fmt_amount(total)} "
                f"to {n_receivers} distinct counterparties ({', '.join(receivers[:6])})."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "account": account,
                "n_receivers": n_receivers,
                "total": total,
                "receivers": receivers,
            },
        )

    if name == "fan_in":
        account = str(row["account"])
        n_senders = int(row["n_senders"])
        total = float(row["total"])
        senders = [str(s) for s in row.get("senders", [])]
        accounts = _dedup_preserve([account, *senders])
        return Evidence(
            id=f"stat:fan_in:{account}",
            kind="stat",
            content=(
                f"Fan-in ({red_flag}): account {account} received {_fmt_amount(total)} "
                f"from {n_senders} distinct senders ({', '.join(senders[:6])})."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "account": account,
                "n_senders": n_senders,
                "total": total,
                "senders": senders,
            },
        )

    if name == "scatter_gather":
        src = str(row["src"])
        collector = str(row["collector"])
        intermediaries = [str(m) for m in row.get("intermediaries", [])]
        n_intermediaries = int(row["n_intermediaries"])
        total_in = float(row["total_in"])
        total_out = float(row["total_out"])
        accounts = _dedup_preserve([src, *intermediaries, collector])
        return Evidence(
            id=f"path:scatter_gather:{src}->{collector}",
            kind="path",
            content=(
                f"Scatter-gather ({red_flag}): {src} split {_fmt_amount(total_in)} across "
                f"{n_intermediaries} intermediaries ({', '.join(intermediaries)}) "
                f"re-collected by {collector} ({_fmt_amount(total_out)})."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "src": src,
                "collector": collector,
                "intermediaries": intermediaries,
                "n_intermediaries": n_intermediaries,
                "total_in": total_in,
                "total_out": total_out,
            },
        )

    if name == "cycle":
        origin = str(row["origin"])
        path_accounts = [str(a) for a in row.get("path_accounts", [])]
        hops = int(row["hops"])
        total_amount = float(row["total_amount"])
        unique_accounts = _dedup_preserve(path_accounts)
        cycle_key = "->".join(unique_accounts)
        return Evidence(
            id=f"path:cycle:{cycle_key}",
            kind="path",
            content=(
                f"Cycle ({red_flag}): {hops}-hop circular flow {' -> '.join(path_accounts)} "
                f"totaling {_fmt_amount(total_amount)}."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": unique_accounts,
                "origin": origin,
                "path_accounts": path_accounts,
                "hops": hops,
                "total_amount": total_amount,
            },
        )

    if name == "shared_device":
        identifier_type = str(row["identifier_type"])
        identifier = str(row["identifier"])
        accounts = sorted(str(a) for a in row.get("accounts", []))
        persons = sorted(str(p) for p in row.get("persons", []))
        return Evidence(
            id=f"stat:shared_device:{identifier}",
            kind="stat",
            content=(
                f"Shared {identifier_type} ({red_flag}): {identifier} is shared across "
                f"{len(persons)} distinct persons ({', '.join(persons)}) "
                f"owning accounts {', '.join(accounts)}."
            ),
            score=1.0,
            source="detector",
            meta={
                "detector": name,
                "red_flag": red_flag,
                "accounts": accounts,
                "identifier_type": identifier_type,
                "identifier": identifier,
                "persons": persons,
            },
        )

    raise KeyError(f"unknown detector: {name}")


def run_detectors(
    store: Store,
    names: list[str],
    account_ids: list[str],
    window_h: int = 3,
    *,
    threshold_vnd: float = 10_000_000.0,
    t0: datetime | None = None,
) -> list[DetectorResult]:
    """Run each detector on the accounts and their 2-hop neighbours (or global if empty)."""
    settings = get_settings()
    det_cfg = settings.section("detectors")
    trav_cfg = settings.section("traversal")

    near_ratio = float(det_cfg.get("near_threshold_ratio", 0.9))
    min_hits = int(det_cfg.get("min_hits", 3))
    max_degree = int(trav_cfg.get("supernode_degree", 200))
    max_dwell_min = 30
    min_counterparties = 5

    t0_utc: datetime | None = None
    if t0 is not None:
        t0_utc = t0.replace(tzinfo=UTC) if t0.tzinfo is None else t0.astimezone(UTC)

    expanded_ids: list[str] | None = (
        _expand_two_hop(store, account_ids, max_degree) if account_ids else None
    )

    params: dict[str, Any] = {
        "ids": expanded_ids,
        "threshold": float(threshold_vnd),
        "near_ratio": near_ratio,
        "min_hits": min_hits,
        "min_counterparties": min_counterparties,
        "max_dwell_min": max_dwell_min,
        "window_h": int(window_h),
        "t0": t0_utc,
        "max_degree": max_degree,
    }

    results: list[DetectorResult] = []
    for name in names:
        cypher = load_detector(name)
        rows = store.query(cypher, params)
        seen_ids: set[str] = set()
        evidence: list[Evidence] = []
        for row in rows:
            ev = _row_to_evidence(name, row)
            if ev.id not in seen_ids:
                seen_ids.add(ev.id)
                evidence.append(ev)
        results.append(
            DetectorResult(
                name=name,
                fired=bool(rows),
                rows=rows,
                evidence=evidence,
            )
        )
    return results
