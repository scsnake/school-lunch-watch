"""Pure aggregation helpers: ingredient stats and reverse-lookup indexes."""
from __future__ import annotations

from collections import defaultdict

from .moe import is_3q1c
from .util import normalize_ubn, short_hash, truthy_text, ubn_checksum_ok


def supplier_key(raw_ubn, name) -> tuple[str, str | None, bool]:
    """Return (company_key, ubn_or_None, ubn_is_valid).

    A supplier with a usable 8-digit UBN is keyed by it. Otherwise it gets a stable
    hash key from its name, so one supplier does not split into many entries.
    """
    ubn = normalize_ubn(raw_ubn)
    if ubn:
        return ubn, ubn, ubn_checksum_ok(ubn)
    return "x" + short_hash((name or "unknown").strip()), None, False


def origin_lot_score(row: dict) -> float:
    """0, 0.5 or 1: share of {origin, lot number} that the row fills in."""
    origin = truthy_text(row.get("Origin")) or truthy_text(row.get("IngredientSourceNameList"))
    lot = truthy_text(row.get("LotNumber"))
    return (int(origin) + int(lot)) / 2


def _new_sup(name, ubn):
    return {"name": name, "ubn": ubn, "lines": 0, "cert": 0, "origin_lot": 0.0, "days": set(),
            "manufacturers": set(), "fda_id": None, "ubn_valid": False}


def aggregate_ingredients(rows_by_date: dict[str, list[dict]]) -> dict:
    """Aggregate ingredient rows for one (school, kitchen) pair.

    rows_by_date maps ISO date -> ingredient rows. Returns totals and a per-supplier dict.
    """
    tot = {"lines": 0, "cert": 0, "ubn_valid": 0, "origin_lot": 0.0, "dates": sorted(rows_by_date)}
    sups: dict[str, dict] = {}
    for day, rows in rows_by_date.items():
        for row in rows:
            key, ubn, valid = supplier_key(row.get("SupplierCompanyId"), row.get("SupplierName"))
            s = sups.setdefault(key, _new_sup((row.get("SupplierName") or "").strip() or "（未填供應商）", ubn))
            cert = is_3q1c(row.get("Certification"))
            ol = origin_lot_score(row)
            s["lines"] += 1
            s["cert"] += int(cert)
            s["origin_lot"] += ol
            s["days"].add(day)
            s["ubn_valid"] = valid
            if truthy_text(row.get("Manufacturer")):
                s["manufacturers"].add(row["Manufacturer"].strip())
            if not s["fda_id"]:
                s["fda_id"] = _fda_id_of(row)
            tot["lines"] += 1
            tot["cert"] += int(cert)
            tot["ubn_valid"] += int(valid)
            tot["origin_lot"] += ol
    return {"totals": tot, "suppliers": sups}


def _fda_id_of(row: dict) -> str | None:
    if truthy_text(row.get("fdaCompanyId")):
        return row["fdaCompanyId"]
    for info in row.get("fdaInfo") or []:
        if truthy_text(info.get("fdaCompanyId")):
            return info["fdaCompanyId"]
    return None


def rates(lines: int, cert: int, ubn_valid: int | None, origin_lot: float) -> dict:
    """Ratios in 0..1, or None when there are no lines."""
    if not lines:
        return {"cert_rate": None, "supplier_ubn_rate": None, "origin_lot_rate": None}
    return {"cert_rate": cert / lines,
            "supplier_ubn_rate": None if ubn_valid is None else ubn_valid / lines,
            "origin_lot_rate": origin_lot / lines}


def build_supplier_reverse_index(pair_aggs: dict[tuple[int, int], dict]) -> dict[str, dict[int, set[str]]]:
    """supplier_key -> {school_id: set(days)} from per-(school, kitchen) aggregates."""
    idx: dict[str, dict[int, set[str]]] = defaultdict(lambda: defaultdict(set))
    for (school_id, _kid), agg in pair_aggs.items():
        for skey, s in agg["suppliers"].items():
            idx[skey][school_id] |= s["days"]
    return {k: dict(v) for k, v in idx.items()}


def build_kitchen_school_index(school_kitchen_days: dict[int, dict[int, list[str]]]) -> dict[int, dict[int, int]]:
    """kitchen_id -> {school_id: serving day count}."""
    idx: dict[int, dict[int, int]] = defaultdict(dict)
    for sid, kitchens in school_kitchen_days.items():
        for kid, days in kitchens.items():
            idx[kid][sid] = len(set(days))
    return dict(idx)


def served_schools(offering: list[dict] | None, crawled: dict[int, int | None], directory: dict[int, dict],
                   role: str) -> list[dict]:
    """Taipei/New Taipei elementary schools served by one company.

    offering: native MOE reverse-lookup rows (may include schools of any type/county).
    crawled: school_id -> day count for schools we crawled that this company served.
    directory: school_id -> school info for all Taipei/New Taipei elementary schools.
    """
    ids: dict[int, int | None] = {}
    for o in offering or []:
        sid = o.get("SchoolId")
        if sid in directory:
            ids[sid] = None
    for sid, days in crawled.items():
        if sid in directory:
            ids[sid] = days
    out = []
    for sid, days in ids.items():
        s = directory[sid]
        out.append({"school_id": sid, "name": s["name"], "city": s["city"], "district": s["district"],
                    "level": s.get("level", ""), "role": role, "days": days})
    out.sort(key=lambda x: (x["city"], x["district"], x["name"]))
    return out
