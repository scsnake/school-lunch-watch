"""Client for the MOE school-meal traceability platform (fatraceschool.k12ea.gov.tw)."""
from __future__ import annotations

import re
from datetime import date

from .http import FetchError, Fetcher, build_url
from .util import parse_date

BASE = "https://fatraceschool.k12ea.gov.tw"
HEADERS = {"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
COUNTIES = {17: "臺北市", 19: "新北市"}
SCHOOL_LEVELS = {2: "國小", 3: "國中", 4: "高中職"}
KITCHEN_TYPE_LABELS = {"005": "團膳業者", "006": "自立廚房", "007": "他校供餐廚房"}
SCHOOL_KITCHEN_TYPES = {"006", "007"}

# 三章一Q: CAS 台灣優良農產品, 產銷履歷 (TAP), 有機, and the traceability QR code (溯源/追溯).
_3Q1C_RE = re.compile(r"CAS|優良農產品|產銷履歷|TAP|有機|溯源|追溯|QR|三章|吉園圃", re.I)


def is_3q1c(certifications) -> bool:
    """True when any certification entry matches the 3Q1C family."""
    for c in certifications or []:
        text = c.get("SourceCertification", "") if isinstance(c, dict) else str(c)
        if _3Q1C_RE.search(text or ""):
            return True
    return False


def _data(f: Fetcher, path: str, params: dict | None = None, ttl: float | None = None):
    url = build_url(BASE + path, params)
    body = f.get_json(url, headers=HEADERS, ttl=ttl)
    if not isinstance(body, dict) or body.get("result") != 1:
        raise FetchError(f"MOE API error for {url}: {str(body)[:200]}")
    return body.get("data")


def list_schools(f: Fetcher) -> list[dict]:
    """All K-12 schools (elementary, junior high, senior high) in Taipei and New Taipei."""
    areas: dict[int, str] = {}
    for cid in COUNTIES:
        for a in _data(f, "/area", {"CountyId": cid}) or []:
            areas[a["AreaId"]] = a["Area"]
    out = []
    for s in _data(f, "/school") or []:
        st = s.get("SchoolType")
        if s.get("CountyId") in COUNTIES and st in SCHOOL_LEVELS:
            out.append({
                "school_id": s["SchoolId"],
                "code": s.get("SchoolCode"),
                "name": s["SchoolName"],
                "city": COUNTIES[s["CountyId"]],
                "district": areas.get(s.get("AreaId"), ""),
                "level": SCHOOL_LEVELS[st],
            })
    out.sort(key=lambda x: x["school_id"])
    return out


def period(start: date, end: date) -> str:
    return f"{start.isoformat()},{end.isoformat()}"


def offered_kitchens(f: Fetcher, school_id: int, start: date, end: date) -> list[dict]:
    return _data(f, "/offered/kitchen", {"SchoolId": school_id, "period": period(start, end)}) or []


def lunch_batches(f: Fetcher, school_id: int, start: date, end: date) -> list[dict]:
    rows = _data(f, "/offered/meal", {"SchoolId": school_id, "period": period(start, end),
                                      "KitchenId": "all", "MenuType": 1}) or []
    for r in rows:
        d = parse_date(r.get("MenuDate"))
        r["date"] = d.isoformat() if d else None
    return [r for r in rows if r.get("date")]


def kitchen_profile(f: Fetcher, kitchen_id: int) -> dict:
    return _data(f, f"/kitchen/{kitchen_id}") or {}


def offering_schools(f: Fetcher, kitchen_id: int) -> list[dict]:
    return _data(f, f"/Offering/School/{kitchen_id}") or []


def dishes(f: Fetcher, batch_id: str) -> list[dict]:
    rows = _data(f, "/dish", {"BatchDataId": batch_id}) or []
    rows.sort(key=lambda r: r.get("DishOrder") or 0)
    return rows


def ingredients(f: Fetcher, batch_id: str) -> list[dict]:
    return _data(f, "/ingredient", {"BatchDataId": batch_id}) or []
