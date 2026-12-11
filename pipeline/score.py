"""Transparent 0-100 scoring. Every point is listed in `score_breakdown`."""
from __future__ import annotations

from datetime import date

from .records import tfda_haccp_verified
from .util import is_valid_fda_id, months_between, truthy_text

SCHOOL_KITCHEN_TYPES = {"006", "007"}
LOOKBACK_MONTHS = 24

_ACTIVE_WORDS = ("核准設立", "營業中", "存續", "核准登記", "正常")
_INACTIVE_WORDS = ("解散", "廢止", "撤銷", "停業", "歇業", "破產", "清算", "撤回", "註銷", "合併消滅")


def moea_active(status) -> bool | None:
    """True/False for a known company status, None when unknown."""
    if not truthy_text(status):
        return None
    s = str(status)
    if any(w in s for w in _INACTIVE_WORDS):
        return False
    if any(w in s for w in _ACTIVE_WORDS):
        return True
    return False


def _row(label, points, max_points, detail):
    return {"label": label, "points": round(points, 1), "max_points": max_points, "detail": detail}


def recent_flags(records: list[dict], today: date) -> list[dict]:
    """Records that deduct points: verified and inside the last 24 months."""
    out = []
    for r in records:
        if not r.get("verified") or not r.get("points"):
            continue
        d = r.get("date")
        if d is None:
            continue
        if isinstance(d, str):
            d = date.fromisoformat(d)
        if 0 <= months_between(d, today) <= LOOKBACK_MONTHS:
            out.append(r)
    return out


def _ratio(c: dict, key: str) -> float | None:
    v = c.get(key)
    return None if v is None else max(0.0, min(1.0, float(v)))


def _pct(v):
    return "無資料" if v is None else f"{v * 100:.0f}%"


def _public_records_row(flags: list[dict], noun: str) -> dict:
    deduct = sum(r.get("points", 0) for r in flags)
    pts = max(0.0, 30 - deduct)
    detail = (f"近 24 個月無已核實的{noun}紀錄" if not flags
              else f"近 24 個月 {len(flags)} 筆{noun}紀錄，共扣 {min(deduct, 30):g} 分")
    return _row("公開紀錄訊號", pts, 30, detail)


def score_caterer(c: dict, flags: list[dict]) -> list[dict]:
    fda = is_valid_fda_id(c.get("fda_id"))
    haccp_self = truthy_text(c.get("haccp"))
    tfda_src = tfda_haccp_verified(c.get("hygiene"))
    haccp = haccp_self or bool(tfda_src)
    if haccp_self:
        haccp_detail = "已填報 HACCP 資訊" + (f"，並經{tfda_src}佐證" if tfda_src else "")
    elif tfda_src:
        haccp_detail = f"學校平臺未填報 HACCP，但經{tfda_src}查得"
    else:
        haccp_detail = "未填報 HACCP，且查無食藥署 HACCP 名單／證書"
    active = moea_active(c.get("moea_status"))
    cert, ubn_r, ol = _ratio(c, "cert_rate"), _ratio(c, "supplier_ubn_rate"), _ratio(c, "origin_lot_rate")
    return [
        _row("食藥署登錄字號", 15 if fda else 0, 15, "有效的 FDA 登錄字號" if fda else "無有效登錄字號"),
        _row("HACCP", 15 if haccp else 0, 15, haccp_detail),
        _row("公司登記狀態", 10 if active else 0, 10,
             "經濟部登記：" + str(c.get("moea_status")) if active is not None else "查無經濟部登記資料（不得分）"),
        _row("三章一Q 比率", 15 * (cert or 0), 15, f"食材具三章一Q 認證比率 {_pct(cert)}"),
        _row("供應商統編有效率", 10 * (ubn_r or 0), 10, f"供應商統編有效比率 {_pct(ubn_r)}"),
        _row("產地與批號完整度", 5 * (ol or 0), 5, f"產地／批號填寫完整度 {_pct(ol)}"),
        _public_records_row(flags, "違規／扣點／不合格"),
    ]


def score_supplier(c: dict, flags: list[dict]) -> list[dict]:
    fda = is_valid_fda_id(c.get("fda_id"))
    active = moea_active(c.get("moea_status"))
    cert, ol = _ratio(c, "cert_rate"), _ratio(c, "origin_lot_rate")
    return [
        _row("食藥署登錄字號", 20 if fda else 0, 20, "有效的 FDA 登錄字號" if fda else "無有效登錄字號"),
        _row("公司登記狀態", 20 if active else 0, 20,
             "經濟部登記：" + str(c.get("moea_status")) if active is not None else "查無經濟部登記資料（不得分）"),
        _row("三章一Q 比率", 20 * (cert or 0), 20, f"所供食材具三章一Q 認證比率 {_pct(cert)}"),
        _row("產地與批號完整度", 10 * (ol or 0), 10, f"產地／批號填寫完整度 {_pct(ol)}"),
        _public_records_row(flags, "違規／抽驗不合格"),
    ]


def score_company(c: dict, records: list[dict], today: date) -> dict:
    """Return {score, is_school_kitchen, score_breakdown, flags}."""
    roles = set(c.get("roles") or [])
    flags = recent_flags(records, today)
    if c.get("kitchen_type") in SCHOOL_KITCHEN_TYPES and "supplier" not in roles:
        return {"score": None, "is_school_kitchen": True, "score_breakdown": [], "flags": flags}
    if "caterer" in roles:
        rows = score_caterer(c, flags)
    elif "supplier" in roles:
        rows = score_supplier(c, flags)
    else:  # kitchen of unknown type: do not guess
        return {"score": None, "is_school_kitchen": False, "score_breakdown": [], "flags": flags}
    total = round(sum(r["points"] for r in rows))
    return {"score": max(0, min(100, total)), "is_school_kitchen": False,
            "score_breakdown": rows, "flags": flags}
