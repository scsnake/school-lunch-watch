"""Schema checks for the generated JSON files (used by tests and as a post-build check)."""
from __future__ import annotations

import json
from pathlib import Path

META_KEYS = {"generated_at", "period_start", "period_end", "days", "school_count", "caterer_count",
             "supplier_count", "flagged_company_count", "sources"}
SOURCE_KEYS = {"id", "name", "url", "status", "record_count", "note"}
SCHOOL_IDX_KEYS = {"school_id", "name", "city", "district", "kitchen_mode", "caterers", "supplier_count",
                   "cert_rate", "avg_caterer_score"}
COMPANY_IDX_KEYS = {"key", "ubn", "name", "roles", "score", "is_school_kitchen", "haccp", "fda_id", "moea_status",
                    "tp_ntpc_school_count", "nationwide_school_count", "flag_count", "cert_rate"}
SCHOOL_KEYS = {"school_id", "name", "city", "district", "kitchen_mode", "caterers", "suppliers", "recent_menus", "stats"}
COMPANY_KEYS = {"key", "name", "ubn", "roles", "score", "is_school_kitchen", "score_breakdown", "profile",
                "flag_count", "records", "taipei_demerits", "pcc_tenders", "shared_links", "served_schools",
                "nationwide_school_count", "kitchen_ids", "qualifier", "nutritionist", "chef", "fda_ids", "hygiene"}
HYGIENE_KEYS = {"haccp_factory", "haccp_cert", "tier2_qc", "ghp_grades"}
BREAKDOWN_KEYS = {"label", "points", "max_points", "detail"}
DEMERIT_DOC_KEYS = {"source_url", "fetched_at", "semesters"}
DEMERIT_SEM_KEYS = {"id", "label", "short_label", "vendors"}
DEMERIT_VENDOR_KEYS = {"name", "taipei_schools", "minor_avg", "major_avg"}
STATUSES = {"ok", "partial", "unavailable"}


def _need(errors: list[str], where: str, obj: dict, keys: set[str]) -> None:
    missing = keys - obj.keys()
    if missing:
        errors.append(f"{where}: missing {sorted(missing)}")


def validate_dir(data_dir: Path | str) -> list[str]:
    d = Path(data_dir)
    errors: list[str] = []

    def load(name):
        p = d / name
        if not p.exists():
            errors.append(f"missing file {name}")
            return None
        return json.loads(p.read_text(encoding="utf-8"))

    meta = load("meta.json")
    if meta is not None:
        _need(errors, "meta", meta, META_KEYS)
        for s in meta.get("sources", []):
            _need(errors, f"meta.source {s.get('id')}", s, SOURCE_KEYS)
            if s.get("status") not in STATUSES:
                errors.append(f"meta.source {s.get('id')}: bad status {s.get('status')}")
    schools = load("schools.json") or []
    for s in schools:
        _need(errors, f"schools.json {s.get('school_id')}", s, SCHOOL_IDX_KEYS)
    companies = load("companies.json") or []
    for c in companies:
        _need(errors, f"companies.json {c.get('key')}", c, COMPANY_IDX_KEYS)
        if c.get("score") is not None and not 0 <= c["score"] <= 100:
            errors.append(f"company {c['key']}: score out of range")
        if c.get("is_school_kitchen") and c.get("score") is not None:
            errors.append(f"company {c['key']}: school kitchen must have null score")
        if not (d / "companies" / f"{c['key']}.json").exists():
            errors.append(f"missing companies/{c['key']}.json")
    for s in schools:
        if s.get("crawled", True) and not (d / "schools" / f"{s['school_id']}.json").exists():
            errors.append(f"missing schools/{s['school_id']}.json")
    for p in (d / "schools").glob("*.json"):
        obj = json.loads(p.read_text(encoding="utf-8"))
        _need(errors, f"schools/{p.name}", obj, SCHOOL_KEYS)
    for p in (d / "companies").glob("*.json"):
        obj = json.loads(p.read_text(encoding="utf-8"))
        _need(errors, f"companies/{p.name}", obj, COMPANY_KEYS)
        if "caterer" in (obj.get("roles") or []):
            if not isinstance(obj.get("hygiene"), dict):
                errors.append(f"companies/{p.name}: caterer without hygiene object")
            else:
                _need(errors, f"companies/{p.name} hygiene", obj["hygiene"], HYGIENE_KEYS)
        for row in obj.get("score_breakdown", []):
            _need(errors, f"companies/{p.name} breakdown", row, BREAKDOWN_KEYS)
        if obj.get("score") is not None and not obj.get("score_breakdown"):
            errors.append(f"companies/{p.name}: scored company without breakdown")
    dem_path = d / "taipei_demerits.json"
    if dem_path.exists():
        dem = json.loads(dem_path.read_text(encoding="utf-8"))
        _need(errors, "taipei_demerits.json", dem, DEMERIT_DOC_KEYS)
        sems = dem.get("semesters")
        if not isinstance(sems, list):
            errors.append("taipei_demerits.json: semesters must be a list")
        else:
            for sem in sems:
                _need(errors, f"taipei_demerits semester {sem.get('short_label')}", sem, DEMERIT_SEM_KEYS)
                for v in sem.get("vendors") or []:
                    _need(errors, f"taipei_demerits {sem.get('short_label')} {v.get('name')}", v, DEMERIT_VENDOR_KEYS)
    return errors
