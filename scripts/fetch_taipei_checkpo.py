"""Fetch or convert Taipei City school-lunch caterer demerit tables (checkpo).

Usage:
    # Interactive browser login (reuses persistent profile outside the git repo):
    uv run --with playwright python scripts/fetch_taipei_checkpo.py

    # Convert an existing raw scrape JSON without opening Chrome:
    uv run python scripts/fetch_taipei_checkpo.py --from-raw /path/to/checkpo_data.json
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlparse

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "data" / "taipei_checkpo.json"
PROFILE_DIR = Path.home() / ".cache" / "school-lunch-watch" / "chrome-profile"
START_URL = "https://eatingright.tp.edu.tw/checkpo/index.php"
SOURCE_NAME = "臺北市學校午餐營養探索樂園（午餐記點查詢）"


def _parse_int(value: str) -> int:
    digits = re.sub(r"\D", "", value or "")
    return int(digits) if digits else 0


def _parse_float(value: str) -> float:
    m = re.search(r"-?\d+(?:\.\d+)?", value or "")
    return float(m.group(0)) if m else 0.0


def _norm_date(value: str) -> str | None:
    s = (value or "").strip().replace("/", "-")
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if not m:
        return None
    y, mo, d = (int(x) for x in m.groups())
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _semester_id_from_url(url: str) -> int | None:
    qs = parse_qs(urlparse(url).query)
    if "id" in qs and qs["id"]:
        try:
            return int(qs["id"][0])
        except ValueError:
            return None
    return None


def _parse_year_sem(text: str) -> tuple[int, int] | None:
    m = re.search(r"(\d{2,3})\s*學年度\s*第\s*([12])\s*學期", text or "")
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def normalize_raw(raw: dict, fetched_at: str | None = None) -> dict:
    """Convert raw checkpo scrape payload into clean data/taipei_checkpo.json structure."""
    sem_meta_by_id: dict[int, dict] = {}
    for api in raw.get("captured_api") or []:
        if str(api.get("url") or "").endswith("apisemester.php"):
            try:
                body = json.loads(api.get("body") or "{}")
            except json.JSONDecodeError:
                continue
            for item in body.get("data") or []:
                if isinstance(item, dict) and item.get("idnum") is not None:
                    sem_meta_by_id[int(item["idnum"])] = item
            break

    by_key: dict[tuple[int, int], dict] = {}
    for page_obj in raw.get("semesters") or []:
        url = str(page_obj.get("url") or "")
        sid = _semester_id_from_url(url)
        div2_text = str(page_obj.get("div2_text") or "")

        meta = sem_meta_by_id.get(sid) if sid is not None else None
        if meta:
            year = _parse_int(str(meta.get("classyear") or ""))
            sem = _parse_int(str(meta.get("classname") or ""))
            label = f"{meta.get('classyear', '').strip()} {meta.get('classname', '').strip()}".strip()
            start_date = _norm_date(str(meta.get("sdate") or ""))
            end_date = _norm_date(str(meta.get("edate") or ""))
        else:
            parsed = _parse_year_sem(div2_text)
            if not parsed:
                continue
            year, sem = parsed
            label = f"{year}學年度 第{sem}學期"
            start_date, end_date = None, None
            # Try matching apisemester metadata by year & semester
            for m_id, m_item in sem_meta_by_id.items():
                if (_parse_int(str(m_item.get("classyear") or "")) == year
                        and _parse_int(str(m_item.get("classname") or "")) == sem):
                    sid = m_id
                    start_date = _norm_date(str(m_item.get("sdate") or ""))
                    end_date = _norm_date(str(m_item.get("edate") or ""))
                    break

        if not year or sem not in (1, 2):
            continue

        tables = page_obj.get("tables") or []
        rows = tables[0][1:] if tables and len(tables[0]) > 1 else []
        vendors: list[dict] = []
        for r in rows:
            if not r or len(r) < 4:
                continue
            name = str(r[0] or "").strip()
            if not name:
                continue
            vendors.append({
                "name": name,
                "taipei_schools": _parse_int(str(r[1])),
                "minor_avg": round(_parse_float(str(r[2])), 2),
                "major_avg": round(_parse_float(str(r[3])), 2),
                "updated_at": _norm_date(str(r[4])) if len(r) > 4 else None,
            })

        if not vendors:
            continue

        key = (year, sem)
        existing = by_key.get(key)
        # Prefer explicit ?id= page or richer row set
        if existing is None or (sid is not None and existing["id"] is None) or len(vendors) > len(existing["vendors"]):
            by_key[key] = {
                "id": sid,
                "academic_year": year,
                "semester": sem,
                "label": label,
                "short_label": f"{year}-{sem}",
                "start_date": start_date,
                "end_date": end_date,
                "vendors": vendors,
            }

    semesters = [by_key[k] for k in sorted(by_key, reverse=True)]
    return {
        "source": SOURCE_NAME,
        "source_url": START_URL,
        "fetched_at": fetched_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "semesters": semesters,
    }


def _extract_dom(page) -> dict:
    return page.evaluate(
        """() => {
            const semesterLinks = Array.from(document.querySelectorAll('a[href*="index.php?id="]')).map(a => ({
                href: a.getAttribute('href'),
                text: (a.innerText || '').replace(/\\s+/g, ' ').trim(),
            }));
            const xpathRes = document.evaluate(
                '//*[@id="container"]/div[2]',
                document,
                null,
                XPathResult.FIRST_ORDERED_NODE_TYPE,
                null
            );
            const div2 = xpathRes.singleNodeValue;
            const tables = Array.from(document.querySelectorAll('table')).map(tbl =>
                Array.from(tbl.querySelectorAll('tr')).map(tr =>
                    Array.from(tr.querySelectorAll('th, td')).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim())
                )
            );
            return {
                url: window.location.href,
                semester_links: semesterLinks,
                div2_text: div2 ? (div2.innerText || '').trim() : '',
                tables,
            };
        }"""
    )


def fetch_interactive(login_timeout_s: int = 300) -> dict:
    """Open Chrome with a persistent profile for Taipei SSO login and scrape all semester tables."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is required. Run: uv run --with playwright python scripts/fetch_taipei_checkpo.py") from exc

    captured_api: list[dict] = []
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            channel="chrome",
        )

        def on_response(resp):
            url = resp.url
            if "eatingright.tp.edu.tw/checkpo/apis/" not in url:
                return
            try:
                body = resp.text()
            except Exception:
                return
            captured_api.append({"url": url, "status": resp.status, "body": body})

        context.on("response", on_response)
        page = context.pages[0] if context.pages else context.new_page()

        print(f"Opening {START_URL} (profile: {PROFILE_DIR})", flush=True)
        page.goto(START_URL, wait_until="domcontentloaded", timeout=30_000)

        deadline = time.time() + login_timeout_s
        target_page = None
        while time.time() < deadline:
            for tab in context.pages:
                try:
                    cur = tab.url
                except Exception:
                    continue
                if cur.startswith("https://eatingright.tp.edu.tw/checkpo/") and "sso.php" not in cur:
                    target_page = tab
                    break
            if target_page is not None:
                break
            page.wait_for_timeout(500)

        if target_page is None:
            context.close()
            raise TimeoutError("Timed out waiting for Taipei SSO login.")

        try:
            target_page.wait_for_load_state("networkidle", timeout=15_000)
        except Exception:
            pass
        target_page.wait_for_timeout(2000)

        first = _extract_dom(target_page)
        semesters = [first]
        seen_urls = {first["url"]}

        for link in first.get("semester_links") or []:
            href = link.get("href")
            if not href:
                continue
            full_url = urljoin(target_page.url, href)
            if full_url in seen_urls:
                continue
            seen_urls.add(full_url)
            print(f"Fetching {full_url} ({link.get('text', '')})", flush=True)
            target_page.goto(full_url, wait_until="domcontentloaded", timeout=30_000)
            try:
                target_page.wait_for_load_state("networkidle", timeout=10_000)
            except Exception:
                pass
            target_page.wait_for_timeout(1200)
            semesters.append(_extract_dom(target_page))

        context.close()
        return {"semesters": semesters, "captured_api": captured_api}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fetch or convert Taipei checkpo vendor demerit tables.")
    ap.add_argument("--from-raw", help="Path to an existing raw scrape JSON file")
    ap.add_argument("--out", default=str(DEFAULT_OUT), help="Output JSON path (default: data/taipei_checkpo.json)")
    ap.add_argument("--timeout", type=int, default=300, help="SSO login timeout in seconds")
    args = ap.parse_args(argv)

    if args.from_raw:
        raw_path = Path(args.from_raw)
        raw = json.loads(raw_path.read_text(encoding="utf-8"))
        mtime = datetime.fromtimestamp(raw_path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds")
        clean = normalize_raw(raw, fetched_at=mtime)
    else:
        raw = fetch_interactive(login_timeout_s=args.timeout)
        clean = normalize_raw(raw)

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(clean, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    total_rows = sum(len(s["vendors"]) for s in clean["semesters"])
    uniq_vendors = len({v["name"] for s in clean["semesters"] for v in s["vendors"]})
    print(f"Wrote {out_path}: {len(clean['semesters'])} semesters, {uniq_vendors} unique vendors, {total_rows} rows.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
