"""Best-effort vendor enrichment: g0v company registry and g0v PCC tender awards."""
from __future__ import annotations

from email.utils import parsedate_to_datetime
import re
import time
from datetime import date, timedelta
from urllib.parse import quote_plus
import xml.etree.ElementTree as ET

from .http import FetchError, Fetcher
from .util import iso, norm_address, norm_name, parse_date

G0V_COMPANY = "https://company.g0v.ronny.tw/api/show/{ubn}"
PCC_SEARCH = "https://pcc-api.openfun.app/api/searchbycompanyid?query={ubn}"
LUNCH_KEYWORDS = ("午餐", "團膳", "食材", "餐盒", "伙食")


def _first(d: dict, keys) -> str | None:
    for k in keys:
        v = d.get(k)
        if isinstance(v, dict):  # some registers return {name: ...}
            v = " ".join(str(x) for x in v.values())
        if v not in (None, "", {}, []):
            return str(v).replace("\u00a0", " ").strip()
    return None


def parse_g0v_company(body: dict) -> dict | None:
    """Extract the fields we use. Returns None when the UBN was not found."""
    data = (body or {}).get("data")
    if not isinstance(data, dict) or not data:
        return None
    # 商業登記 (sole proprietorship) records nest data differently; flatten one level.
    status = _first(data, ["公司狀況", "現況", "登記現況"])
    name = _first(data, ["公司名稱", "商業名稱", "名稱"])
    if isinstance(data.get("公司名稱"), list):
        name = " ".join(map(str, data["公司名稱"]))
    return {
        "name": name,
        "status": status,
        "capital": _first(data, ["資本總額(元)", "資本額(元)", "資本額"]),
        "representative": _first(data, ["代表人姓名", "負責人姓名"]),
        "address": _first(data, ["公司所在地", "地址", "商業所在地"]),
    }


def fetch_g0v_company(f: Fetcher, ubn: str) -> dict | None:
    body = f.get_json(G0V_COMPANY.format(ubn=ubn), ttl=7 * 24 * 3600, retries=2, timeout=20)
    return parse_g0v_company(body)


def parse_pcc_records(body: dict, today: date, years: int = 3, limit: int = 10) -> list[dict]:
    """Keep recent lunch-related awards, newest first."""
    cutoff = today - timedelta(days=365 * years)
    seen, out = set(), []
    for r in (body or {}).get("records", []):
        brief = r.get("brief") or {}
        title = brief.get("title") or ""
        d = parse_date(r.get("date"))
        if not d or d < cutoff or not any(k in title for k in LUNCH_KEYWORDS):
            continue
        key = (r.get("unit_id"), r.get("job_number"), brief.get("type"), r.get("date"))
        if key in seen:
            continue
        seen.add(key)
        out.append({
            "title": title,
            "type": brief.get("type"),
            "unit_name": r.get("unit_name"),
            "date": iso(d),
            "job_number": r.get("job_number"),
            "url": r.get("source_url") or r.get("tender_api_url"),
        })
    out.sort(key=lambda x: x["date"], reverse=True)
    return out[:limit]


PCC_SLEEP = 0.6
PCC_429_RETRIES = 5


def fetch_pcc(f: Fetcher, ubn: str, today: date, sleep: float = PCC_SLEEP) -> list[dict]:
    """Fetch one UBN. Call sequentially: sleeps `sleep` s after each non-cached request,
    and retries HTTP 429 with exponential backoff (2, 4, 8, 16 s ...)."""
    url = PCC_SEARCH.format(ubn=ubn)
    for attempt in range(PCC_429_RETRIES + 1):
        hits = f.stats["cache_hits"]
        try:
            body = f.get_json(url, ttl=7 * 24 * 3600, retries=0, timeout=30)
        except FetchError as e:
            if "HTTP 429" in str(e) and attempt < PCC_429_RETRIES:
                time.sleep(2 ** (attempt + 1))
                continue
            time.sleep(sleep)
            raise
        if f.stats["cache_hits"] == hits:  # network request, not cache
            time.sleep(sleep)
        return parse_pcc_records(body, today)
    raise FetchError(f"HTTP 429 for {url}")


def shared_links(companies: dict[str, dict]) -> dict[str, list[dict]]:
    """Find companies that share an address or representative (from g0v data).

    `companies` maps key -> {name, address, representative}. Returns key -> links.
    """
    by_addr: dict[str, list[str]] = {}
    by_rep: dict[str, list[str]] = {}
    for key, c in companies.items():
        a = norm_address(c.get("address"))
        if a:
            by_addr.setdefault(a, []).append(key)
        r = norm_name(c.get("representative"))
        if r:
            by_rep.setdefault(r, []).append(key)
    out: dict[str, list[dict]] = {}

    def add(groups: dict[str, list[str]], kind: str, label_key: str):
        for keys in groups.values():
            if len(keys) < 2:
                continue
            for k in keys:
                out.setdefault(k, []).append({
                    "type": kind,
                    "value": companies[k].get(label_key),
                    "companies": [{"key": o, "name": companies[o].get("name")} for o in keys if o != k],
                })

    add(by_addr, "address", "address")
    add(by_rep, "representative", "representative")
    return out


_LEGAL_SUFFIX_RE = re.compile(r"(股份有限公司|有限公司|兩合公司|無限公司|企業社|實業社)$")
NEWS_KEYWORDS = "(營養午餐 OR 團膳 OR 食安 OR 違規 OR 裁罰 OR 稽查 OR 記點 OR 異物 OR 食物中毒 OR 衛生局)"
NEWS_RSS = "https://news.google.com/rss/search?q={q}&hl=zh-TW&gl=TW&ceid=TW:zh-Hant"
NEWS_SLEEP = 0.25


def news_query_name(name: str | None) -> str:
    """Strip legal entity suffixes so news headlines match (e.g. 新北食品股份有限公司 -> 新北食品)."""
    s = (name or "").strip()
    s = _LEGAL_SUFFIX_RE.sub("", s).strip()
    return s


def parse_google_news_rss(xml_text: str, query_name: str, today: date, days: int = 365, limit: int = 6) -> list[dict]:
    """Parse Google News RSS XML, keeping only recent items whose title explicitly contains `query_name`."""
    if not xml_text or not query_name or len(query_name) < 3:
        return []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    cutoff = today - timedelta(days=days)
    out: list[dict] = []
    seen: set[str] = set()
    for it in root.findall(".//item"):
        raw_title = (it.findtext("title") or "").strip()
        if not raw_title or query_name not in raw_title:
            continue
        link = (it.findtext("link") or "").strip()
        source = (it.findtext("source") or "").strip()
        title = raw_title
        if source and title.endswith(f" - {source}"):
            title = title[: -(len(source) + 3)].strip()
        pub_raw = (it.findtext("pubDate") or "").strip()
        pub_date: date | None = None
        if pub_raw:
            try:
                pub_date = parsedate_to_datetime(pub_raw).date()
            except Exception:  # noqa: BLE001
                pub_date = None
        if pub_date and pub_date < cutoff:
            continue
        dedup_key = title[:24]
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        out.append({
            "title": title,
            "source": source or "Google News",
            "date": iso(pub_date),
            "url": link,
        })
    out.sort(key=lambda x: x["date"] or "", reverse=True)
    return out[:limit]


def fetch_google_news(f: Fetcher, name: str, today: date, sleep: float = NEWS_SLEEP) -> list[dict]:
    """Fetch recent food-safety/lunch news for one caterer via Google News RSS."""
    qname = news_query_name(name)
    if len(qname) < 3:
        return []
    q = f'"{qname}" {NEWS_KEYWORDS}'
    url = NEWS_RSS.format(q=quote_plus(q))
    hits = f.stats["cache_hits"]
    text = f.get_text(url, ttl=24 * 3600, retries=1, timeout=20)
    if f.stats["cache_hits"] == hits and sleep:
        time.sleep(sleep)
    return parse_google_news_rss(text, qname, today)
