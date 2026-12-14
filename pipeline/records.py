"""Public safety-record sources (demerits, inspections, sampling failures).

Each source returns a `SourceResult` with an honest status:
  ok          - fetched and parsed, rows available
  partial     - fetched but something was skipped (rows without usable fields)
  unavailable - not configured, unreachable, or the format changed
Records are matched to companies by UBN when the dataset has one, otherwise by
exact normalized name (labelled `match: "name_exact"`). Fuzzy matches are never used.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from bs4 import BeautifulSoup

from .http import Fetcher
from .util import caterer_base_name, iso, norm_name, normalize_ubn, parse_date

log = logging.getLogger("pipeline.records")

UBN_KEYS = ("統一編號", "統編", "公司統編", "營利事業統一編號", "業者統一編號", "廠商統編", "商業統一編號")
NAME_KEYS = ("業者名稱", "廠商名稱", "公司名稱", "進口商名稱", "製造廠或出口商名稱", "供應商名稱",
             "廠商", "業者", "團膳業者", "團膳廠商", "名稱", "場所名稱", "營業場所名稱")
DATE_KEYS = ("發布日期", "裁處日期", "處分日期", "檢查日期", "抽驗日期", "稽查日期", "日期", "違規日期", "查核日期")
TITLE_KEYS = ("主旨", "違規事項", "違規原因", "缺失內容", "不符合規定原因", "原因", "檢驗結果", "缺失事項", "事由", "品名")


@dataclass
class SourceResult:
    id: str
    name: str
    url: str
    status: str = "unavailable"
    record_count: int = 0
    note: str = ""
    records: list[dict] = field(default_factory=list)
    requires_login: bool = False

    def meta(self) -> dict:
        out = {"id": self.id, "name": self.name, "url": self.url, "status": self.status,
               "record_count": self.record_count, "note": self.note}
        if self.requires_login:
            out["requires_login"] = True
        return out


def _pick(row: dict, keys) -> str | None:
    for k in keys:
        v = row.get(k)
        if v not in (None, ""):
            return str(v).strip()
    return None


def rows_from_text(text: str) -> list[dict]:
    """Parse JSON (list of dicts, or TFDA list-of-list-of-single-key dicts) or CSV into rows."""
    text = text.lstrip("\ufeff").strip()
    if not text:
        return []
    if text[0] in "[{":
        data = json.loads(text)
        if isinstance(data, dict):
            for k in ("records", "result", "data", "items"):
                if isinstance(data.get(k), (list, dict)):
                    data = data[k]
                    break
            if isinstance(data, dict) and isinstance(data.get("results"), list):
                data = data["results"]
        rows = []
        for item in data if isinstance(data, list) else []:
            if isinstance(item, dict):
                rows.append(item)
            elif isinstance(item, list):  # TFDA export: [{"k": v}, {"k2": v2}, ...]
                merged = {}
                for part in item:
                    if isinstance(part, dict):
                        merged.update(part)
                rows.append(merged)
        return rows
    return list(csv.DictReader(io.StringIO(text)))


def rows_from_html_tables(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for table in soup.find_all("table"):
        trs = table.find_all("tr")
        if len(trs) < 2:
            continue
        headers = [c.get_text(strip=True) for c in trs[0].find_all(["th", "td"])]
        for tr in trs[1:]:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])]
            if len(cells) == len(headers):
                rows.append(dict(zip(headers, cells)))
    return rows


def normalize_rows(rows: list[dict], source: str, source_url: str, kind: str, points: float,
                   name_keys=NAME_KEYS, link_key: str | None = None) -> tuple[list[dict], int]:
    """Convert raw rows to record dicts. Returns (records, skipped_count)."""
    out, skipped = [], 0
    for row in rows:
        name = _pick(row, name_keys)
        ubn = normalize_ubn(_pick(row, UBN_KEYS))
        d = parse_date(_pick(row, DATE_KEYS))
        if not (name or ubn):
            skipped += 1
            continue
        title = _pick(row, TITLE_KEYS) or kind
        out.append({
            "source": source,
            "kind": kind,
            "ubn": ubn,
            "name": name,
            "name_norm": norm_name(name),
            "date": iso(d),
            "title": title,
            "detail": {k: v for k, v in row.items() if v not in (None, "")},
            "url": (row.get(link_key) if link_key and row.get(link_key) else source_url),
            "points": points,
        })
    return out, skipped


def _fetch_generic(f: Fetcher, rid: str, name: str, url: str | None, kind: str, points: float,
                   html: bool = False, name_keys=NAME_KEYS, home: str = "") -> SourceResult:
    res = SourceResult(rid, name, url or home)
    if not url:
        res.note = f"未設定可用的開放資料網址（可用環境變數覆寫）；本次未檢查此來源。"
        return res
    try:
        text = f.get_text(url, ttl=24 * 3600, retries=1, timeout=45)
        rows = rows_from_html_tables(text) if html else rows_from_text(text)
    except Exception as e:  # noqa: BLE001 - resilience is the contract here
        res.note = f"無法取得或解析：{type(e).__name__}: {str(e)[:120]}"
        return res
    records, skipped = normalize_rows(rows, rid, url, kind, points, name_keys=name_keys)
    res.records = records
    res.record_count = len(records)
    if not rows:
        res.note = "來源可連線，但解析不到任何資料列（格式可能已變更）。"
        return res
    res.status = "partial" if skipped else "ok"
    res.note = f"共 {len(rows)} 列，可用 {len(records)} 列" + (f"，略過 {skipped} 列無名稱／統編" if skipped else "")
    return res


# --- individual sources -------------------------------------------------------

TFDA_URL = "https://data.fda.gov.tw/opendata/exportDataList.do?method=ExportData&InfoId=52&logType=2"


def fetch_tfda(f: Fetcher) -> SourceResult:
    """TFDA 不符合食品資訊 (import inspection failures). Matches importer/manufacturer by name."""
    res = _fetch_generic(f, "tfda", "食藥署 不符合規定食品資訊", TFDA_URL, "tfda_nonconforming", 4,
                         name_keys=("進口商名稱",), home="https://data.fda.gov.tw/")
    if res.status in ("ok", "partial"):
        res.note += "；以進口商名稱完全比對（非統編），僅供參考"
    return res


CHECKPO_SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "taipei_checkpo.json"
CHECKPO_URL = "https://eatingright.tp.edu.tw/checkpo/index.php"
CHECKPO_SOURCE_NAME = "臺北市學校午餐營養探索樂園（午餐記點查詢）"


def demerit_deduction(minor_avg: float, major_avg: float) -> float:
    """Calibrated score deduction per semester from per-school minor/major demerit averages."""
    if minor_avg <= 0 and major_avg <= 0:
        return 0.0
    weighted = minor_avg + 3.0 * major_avg
    return round(min(8.0, max(0.5, weighted * 2.5)), 1)


def load_taipei_checkpo(path: Path | str | None = None) -> dict | None:
    """Load the clean Taipei checkpo demerit snapshot JSON if present and non-empty."""
    env_path = os.environ.get("SLW_CHECKPO_SNAPSHOT")
    target = Path(path) if path is not None else (Path(env_path) if env_path else CHECKPO_SNAPSHOT)
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        log.warning("failed to parse Taipei checkpo snapshot at %s", target)
        return None
    if not isinstance(data, dict) or not data.get("semesters"):
        return None
    return data


def match_taipei_checkpo(snapshot: dict | None, names: list[str | None], is_caterer: bool) -> dict | None:
    """Match a caterer against the Taipei checkpo snapshot (exact norm_name first, then base name)."""
    if not is_caterer or not snapshot:
        return None
    sems = snapshot.get("semesters") or []
    clean_names = [n for n in names if n]
    if not clean_names or not sems:
        return None

    exact_targets = {norm_name(n) for n in clean_names if norm_name(n)}
    base_targets = {caterer_base_name(n) for n in clean_names if caterer_base_name(n)}

    matched_vendor: str | None = None
    match_kind: str | None = None
    for s in sems:
        for v in s.get("vendors") or []:
            vname = str(v.get("name") or "").strip()
            if vname and norm_name(vname) in exact_targets:
                matched_vendor = vname
                match_kind = "name_exact"
                break
        if matched_vendor:
            break

    if not matched_vendor:
        for s in sems:
            for v in s.get("vendors") or []:
                vname = str(v.get("name") or "").strip()
                if vname and caterer_base_name(vname) in base_targets:
                    matched_vendor = vname
                    match_kind = "name_base"
                    break
            if matched_vendor:
                break

    if not matched_vendor or not match_kind:
        return None

    target_norm = norm_name(matched_vendor)
    rows: list[dict] = []
    for s in sems:
        for v in s.get("vendors") or []:
            if norm_name(v.get("name")) != target_norm:
                continue
            rows.append({
                "id": s.get("id"),
                "academic_year": s.get("academic_year"),
                "semester": s.get("semester"),
                "label": s.get("label"),
                "short_label": s.get("short_label"),
                "start_date": s.get("start_date"),
                "end_date": s.get("end_date"),
                "taipei_schools": int(v.get("taipei_schools") or 0),
                "minor_avg": float(v.get("minor_avg") or 0.0),
                "major_avg": float(v.get("major_avg") or 0.0),
                "updated_at": v.get("updated_at"),
            })
            break

    if not rows:
        return None
    return {
        "vendor_name": matched_vendor,
        "match": match_kind,
        "fetched_at": snapshot.get("fetched_at"),
        "latest": rows[0],
        "semesters": rows,
    }


def taipei_checkpo_records(matched: dict | None, today: date) -> list[dict]:
    """Convert matched checkpo semester rows with demerits (>0) into verified score-deducting records."""
    if not matched:
        return []
    out: list[dict] = []
    for s in matched.get("semesters") or []:
        minor = float(s.get("minor_avg") or 0.0)
        major = float(s.get("major_avg") or 0.0)
        if minor <= 0 and major <= 0:
            continue
        d = parse_date(s.get("updated_at")) or parse_date(s.get("end_date"))
        if d is not None and d > today:
            d = today
        pts = demerit_deduction(minor, major)
        out.append({
            "source": "eatingright",
            "source_name": CHECKPO_SOURCE_NAME,
            "kind": "taipei_demerit",
            "date": iso(d),
            "title": f"{s['label']}：平均每校記小點 {minor:.1f}、記大點 {major:.1f}（供餐 {s['taipei_schools']} 校）",
            "url": CHECKPO_URL,
            "points": pts,
            "match": matched["match"],
            "verified": True,
        })
    return out


def fetch_eatingright(f: Fetcher) -> SourceResult:
    """Taipei 學校午餐 demerit source: uses committed SSO snapshot when available."""
    if not os.environ.get("SLW_EATINGRIGHT_URL"):
        snap = load_taipei_checkpo()
        if snap:
            sems = snap.get("semesters") or []
            total_rows = sum(len(s.get("vendors") or []) for s in sems)
            nonzero_rows = sum(
                1 for s in sems for v in (s.get("vendors") or [])
                if float(v.get("minor_avg") or 0) > 0 or float(v.get("major_avg") or 0) > 0
            )
            n_vendors = len({v.get("name") for s in sems for v in (s.get("vendors") or []) if v.get("name")})
            newest = sems[0].get("short_label") or sems[0].get("label")
            oldest = sems[-1].get("short_label") or sems[-1].get("label")
            fetched_date = str(snap.get("fetched_at") or "")[:10] or "未知"
            return SourceResult(
                "eatingright",
                CHECKPO_SOURCE_NAME,
                CHECKPO_URL,
                status="ok",
                record_count=total_rows,
                note=(f"手動 SSO 快照（更新於 {fetched_date}）：涵蓋 {oldest} 至 {newest} 共 {len(sems)} 學期、"
                      f"{n_vendors} 家廠商、{total_rows} 筆學期紀錄（{nonzero_rows} 筆有記點）；"
                      "須以臺北市校園單一身分登入本機更新，CI 無法自動抓取。"),
                records=[],
                requires_login=True,
            )
    url = os.environ.get("SLW_EATINGRIGHT_URL", "https://eatingright.tp.edu.tw/")
    res = _fetch_generic(f, "eatingright", "臺北市學校午餐營養探索樂園（廠商缺失／扣點）", url,
                         "taipei_demerit", 5, html=True, home="https://eatingright.tp.edu.tw/")
    res.requires_login = True
    if res.status in ("ok", "partial"):
        usable = [r for r in res.records if r["name"]]
        res.records = usable
        res.record_count = len(usable)
        if not usable:
            res.status = "unavailable"
            res.note = "臺北市午餐記點系統位於校園單一簽入（SSO）後台，無公開開放資料 API。"
    else:
        res.note = "臺北市午餐記點系統位於校園單一簽入（SSO）後台，無公開開放資料 API。"
    return res


TAIPEI_API = "https://data.taipei/api/v1/dataset/{rid}?scope=resourceAquire&limit=1000"
TAIPEI_SAMPLING = (("113", "3fc106cb-c8aa-4f74-8dbc-3272c7ffcae0"), ("112", "bb347e3d-626a-46e5-bb96-9061e8d08c26"))
TAIPEI_GHP_ID = "c5646d80-9118-4439-b924-075f96371d75"


def fetch_taipei_rows(f: Fetcher, rid: str) -> list[dict]:
    """All rows of a data.taipei dataset, following `offset` pagination."""
    base = TAIPEI_API.format(rid=rid)
    rows: list[dict] = []
    offset = 0
    while True:
        url = base + (f"&offset={offset}" if offset else "")
        body = f.get_json(url, ttl=24 * 3600, retries=1, timeout=45)
        result = (body or {}).get("result") or {}
        part = result.get("results") or []
        rows += [r for r in part if isinstance(r, dict)]
        count = int(result.get("count") or 0)
        offset += 1000
        if not part or offset >= count:
            return rows


def fetch_taipei_sampling(f: Fetcher) -> SourceResult:
    """臺北市食品抽驗不合格清冊 (113 + 112). `抽驗地點` is 'name/address'; match the name part."""
    home = "https://data.taipei/"
    res = SourceResult("taipei_sampling", "臺北市資料大平臺 食品抽驗不合格清冊（112–113年）", home)
    rows, errs = [], []
    for year, rid in TAIPEI_SAMPLING:
        try:
            part = fetch_taipei_rows(f, rid)
        except Exception as e:  # noqa: BLE001
            errs.append(f"{year}年：{type(e).__name__}")
            continue
        for r in part:
            r = dict(r)
            r["_place"] = str(r.get("抽驗地點") or "").split("/")[0].strip()
            rows.append(r)
    if not rows:
        res.note = "無法取得資料：" + "、".join(errs) if errs else "來源可連線，但無資料列。"
        return res
    fails = [r for r in rows if "不符合" in str(r.get("檢驗結果") or "")]
    records, skipped = normalize_rows(fails, "taipei_sampling", home, "taipei_sampling_fail", 4, name_keys=("_place",))
    res.records, res.record_count = records, len(records)
    res.status = "partial" if (errs or skipped) else "ok"
    res.note = (f"共 {len(rows)} 列（112、113年），不合格 {len(fails)} 列；以抽驗地點店名完全比對（name_exact）；114–115年資料尚未於 data.taipei 上架"
                + (f"；失敗：{'、'.join(errs)}" if errs else ""))
    return res


def fetch_taipei_imap(f: Fetcher) -> SourceResult:
    url = os.environ.get("SLW_TAIPEI_IMAP_URL")
    res = _fetch_generic(f, "taipei_imap", "臺北市食藥粧網路地圖（iMAP 稽查結果）", url, "taipei_imap", 4,
                         home="https://imap.health.gov.taipei/")
    if not url:
        res.note = "data.taipei 僅提供單列連結；實測官方網站 imap.health.gov.taipei 無回應（ERR_EMPTY_RESPONSE），目前無法抓取。"
    return res


def fetch_ntpc(f: Fetcher) -> SourceResult:
    url = os.environ.get("SLW_NTPC_URL")
    res = _fetch_generic(f, "ntpc_sampling", "新北市食材登錄平台／食品抽驗開放資料", url, "ntpc_sampling", 4,
                         home="https://data.ntpc.gov.tw/")
    if not url:
        res.note = "foodtracer.health.ntpc.gov.tw 實測為「系統維護暨暫停服務」；data.ntpc.gov.tw 食品抽驗僅為 PDF／網頁連結索引，無結構化廠商明細。"
    return res


ALL_FETCHERS = (fetch_eatingright, fetch_taipei_imap, fetch_taipei_sampling, fetch_ntpc, fetch_tfda)


def load_all(f: Fetcher) -> list[SourceResult]:
    results = []
    for fn in ALL_FETCHERS:
        try:
            results.append(fn(f))
        except Exception as e:  # noqa: BLE001
            log.exception("record source failed")
            results.append(SourceResult(fn.__name__, fn.__name__, "", "unavailable", 0, f"內部錯誤：{e}"))
    return results


# --- matching -------------------------------------------------------------------

def index_records(results: list[SourceResult]) -> tuple[dict[str, list[dict]], dict[str, list[dict]]]:
    by_ubn: dict[str, list[dict]] = {}
    by_name: dict[str, list[dict]] = {}
    for res in results:
        for r in res.records:
            if r["ubn"]:
                by_ubn.setdefault(r["ubn"], []).append(r)
            if r["name_norm"]:
                by_name.setdefault(r["name_norm"], []).append(r)
    return by_ubn, by_name


def match_records(ubn: str | None, name: str | None, by_ubn, by_name, source_names: dict[str, str]) -> list[dict]:
    """Records for one company. UBN match wins; exact-name match is labelled as such."""
    out, seen = [], set()
    candidates = []
    if ubn:
        candidates += [(r, "ubn") for r in by_ubn.get(ubn, [])]
    n = norm_name(name)
    if n:
        candidates += [(r, "name_exact") for r in by_name.get(n, [])]
    for r, how in candidates:
        ident = (r["source"], r["date"], r["title"], r["name_norm"])
        if ident in seen:
            continue
        seen.add(ident)
        out.append({
            "source": r["source"],
            "source_name": source_names.get(r["source"], r["source"]),
            "kind": r["kind"],
            "date": r["date"],
            "title": r["title"],
            "url": r["url"],
            "points": r["points"],
            "match": how,
            "verified": True,  # UBN or exact full-name match; fuzzy matches are never produced
        })
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    return out


# --- hygiene / operational credentials (TFDA + data.taipei) ---------------------------

TFDA_EXPORT = "https://data.fda.gov.tw/data/opendata/export/{n}/json"
HYGIENE_SOURCES = (
    ("tfda_haccp_factory", "食藥署 餐盒食品工廠 HACCP 符合性稽查名單", 28),
    ("tfda_haccp_cert", "食藥署 餐飲業 HACCP 衛生評鑑證明", 17),
    ("tfda_ghp", "食藥署 餐飲業優良業者名單（GHP 衛生分級）", 10),
    ("tfda_tier2_qc", "食藥署 第二級品管驗證通過名單", 192),
)


@dataclass
class HygieneData:
    sources: list[SourceResult] = field(default_factory=list)
    rows: dict[str, list[dict]] = field(default_factory=dict)

    def __post_init__(self):
        self._idx: dict[tuple[str, str, str], list[dict]] = {}

    def build_index(self) -> None:
        name_keys = {"tfda_haccp_factory": "業者名稱", "tfda_haccp_cert": "廠商名稱", "tfda_ghp": "業者名稱",
                     "tfda_tier2_qc": "工廠或製造場所名稱", "taipei_ghp": "業者名稱店名"}
        fda_keys = {"tfda_tier2_qc": "食品業者登錄字號", "taipei_ghp": "食品業者登錄字號"}
        self._idx = {}
        for sid, rows in self.rows.items():
            for r in rows:
                n = norm_name(r.get(name_keys[sid]))
                if n:
                    self._idx.setdefault((sid, "name", n), []).append(r)
                if sid in fda_keys and r.get(fda_keys[sid]):
                    self._idx.setdefault((sid, "fda", str(r[fda_keys[sid]]).strip()), []).append(r)

    def lookup(self, sid: str, names, fda_ids=()) -> tuple[list[dict], str | None]:
        """FDA-id match first (when the dataset has ids), then exact normalized name."""
        if not self._idx and self.rows:
            self.build_index()
        for fid in fda_ids or ():
            hit = self._idx.get((sid, "fda", str(fid).strip()))
            if hit:
                return hit, "fda_id"
        for n in names:
            hit = self._idx.get((sid, "name", norm_name(n))) if n else None
            if hit:
                return hit, "name_exact"
        return [], None


def _fetch_rows_source(f: Fetcher, sid: str, name: str, url: str, home: str, loader) -> tuple[SourceResult, list[dict]]:
    res = SourceResult(sid, name, home)
    try:
        rows = loader()
    except Exception as e:  # noqa: BLE001 - graceful degradation
        res.note = f"無法取得或解析：{type(e).__name__}: {str(e)[:120]}"
        return res, []
    if not rows:
        res.note = "來源可連線，但解析不到任何資料列（格式可能已變更）。"
        return res, []
    res.status, res.record_count = "ok", len(rows)
    res.note = f"共 {len(rows)} 列；以統一編號以外的欄位（登錄字號／完整名稱）完全比對，不使用模糊比對"
    return res, rows


def load_hygiene(f: Fetcher) -> HygieneData:
    data = HygieneData()
    for sid, name, n in HYGIENE_SOURCES:
        url = TFDA_EXPORT.format(n=n)
        res, rows = _fetch_rows_source(
            f, sid, name, url, f"https://data.fda.gov.tw/opendata/exportDataList.do?method=ExportData&InfoId={n}",
            lambda url=url: rows_from_text(f.get_text(url, ttl=24 * 3600, retries=1, timeout=60)))
        data.sources.append(res)
        data.rows[sid] = rows
    res, rows = _fetch_rows_source(
        f, "taipei_ghp", "臺北市資料大平臺 餐飲衛生管理分級評核（優／良）",
        "", "https://data.taipei/", lambda: fetch_taipei_rows(f, TAIPEI_GHP_ID))
    data.sources.append(res)
    data.rows["taipei_ghp"] = rows
    data.build_index()
    return data


def _num_text(v) -> str | None:
    s = str(v).strip() if v not in (None, "") else ""
    return s or None


def match_hygiene(data: HygieneData | None, names, fda_ids) -> dict:
    """Structured `hygiene` object for one company. Exact matches only."""
    names = [n for n in names if n]
    out = {
        "haccp_factory": {"matched": False}, "haccp_cert": {"matched": False},
        "tier2_qc": {"matched": False}, "ghp_grades": [],
    }
    if data is None:
        return out
    rows, how = data.lookup("tfda_haccp_factory", names)
    if rows:
        r = rows[0]
        out["haccp_factory"] = {
            "matched": True, "max_daily_meals": _num_text(r.get("每日最大安全生產量_餐食份")),
            "category": r.get("公告類別"), "match": how, "source_url": "https://data.fda.gov.tw/opendata/exportDataList.do?method=ExportData&InfoId=28"}
    rows, how = data.lookup("tfda_haccp_cert", names)
    if rows:
        # prefer a valid certificate, then the latest expiry
        def rank(r):
            d = parse_date(r.get("證書有效期限"))
            return (r.get("證書狀況") == "有效", d.isoformat() if d else "")
        r = max(rows, key=rank)
        d = parse_date(r.get("證書有效期限"))
        out["haccp_cert"] = {
            "matched": True, "cert_no": r.get("證書編號"), "status": r.get("證書狀況"),
            "valid_until": iso(d) or _num_text(r.get("證書有效期限")),
            "max_daily_meals": _num_text(r.get("最大安全生產量")),
            "manager": _num_text(r.get("食品衛生管理專責人員")), "match": how}
    rows, how = data.lookup("tfda_tier2_qc", names, fda_ids)
    if rows:
        r = rows[0]
        out["tier2_qc"] = {"matched": True, "category": r.get("驗證業別"),
                           "valid_until": r.get("驗證效期"), "match": how}
    for sid, src in (("tfda_ghp", "tfda_ghp"), ("taipei_ghp", "taipei_ghp")):
        rows, how = data.lookup(sid, names, fda_ids)
        seen = set()
        for r in rows:
            grade = r.get("等級") or r.get("評核結果")
            year = r.get("年度")
            if (year, grade) in seen:
                continue
            seen.add((year, grade))
            out["ghp_grades"].append({"source": src, "year": _num_text(year), "grade": grade, "match": how})
    out["ghp_grades"].sort(key=lambda g: g["year"] or "", reverse=True)
    return out


def tfda_haccp_verified(hygiene: dict | None) -> str | None:
    """Return the TFDA source label when HACCP is verified in InfoId 28 or a valid InfoId 17 cert."""
    h = hygiene or {}
    if (h.get("haccp_factory") or {}).get("matched"):
        return "食藥署餐盒食品工廠 HACCP 符合性稽查名單（InfoId=28）"
    cert = h.get("haccp_cert") or {}
    if cert.get("matched") and cert.get("status") == "有效":
        return "食藥署餐飲業 HACCP 衛生評鑑證書（InfoId=17，狀態有效）"
    return None
