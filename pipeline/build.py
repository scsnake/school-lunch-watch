"""Build the static JSON data set.

Usage:
    uv run python -m pipeline.build --days 60 --sample 15
    uv run python -m pipeline.build --full
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import aggregate as agg
from . import enrich, moe, records as rec
from .http import Fetcher
from .score import recent_flags, score_company
from .util import iso, is_valid_fda_id, norm_name, normalize_ubn, truthy_text

log = logging.getLogger("pipeline")
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "site" / "public" / "data"

KITCHEN_MODE_LABELS = {"catered": "團膳", "self": "自立廚房", "mixed": "團膳＋自立廚房", "unknown": "未知"}


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _src_status(total: int, errors: int) -> str:
    if total == 0:
        return "unavailable"
    if errors == 0:
        return "ok"
    return "unavailable" if errors >= total else "partial"


def kitchen_mode(types: set[str | None]) -> str:
    commercial = "005" in types
    own = bool(types & moe.SCHOOL_KITCHEN_TYPES)
    if commercial and own:
        return "mixed"
    if commercial:
        return "catered"
    if own:
        return "self"
    return "unknown"


def company_key_for_kitchen(profile: dict, kid: int) -> tuple[str, str | None]:
    ubn = normalize_ubn(profile.get("CompanyId"))
    if profile.get("KitchenType") == "005" and ubn:
        return ubn, ubn
    return f"k{kid}", ubn


def build(args) -> dict:
    today = date.today()
    start, end = today - timedelta(days=args.days), today
    f = Fetcher(cache_dir=args.cache, workers=args.workers, ttl_hours=args.ttl_hours, use_cache=not args.refresh)
    sources_meta: list[dict] = []

    # ---- 1. schools ----------------------------------------------------------
    log.info("listing schools")
    directory_list = moe.list_schools(f)
    directory = {s["school_id"]: s for s in directory_list}
    chosen = directory_list
    if not args.full and args.sample and args.sample < len(chosen):
        chosen = sorted(random.Random(args.seed).sample(chosen, args.sample), key=lambda s: s["school_id"])
    log.info("schools: %d total, %d selected", len(directory_list), len(chosen))

    # ---- 2. kitchens + lunch batches per school -------------------------------
    school_batches: dict[int, list[dict]] = {}
    school_kitchen_days: dict[int, dict[int, list[str]]] = {}
    school_errors = 0

    def crawl_school(s):
        sid = s["school_id"]
        batches = moe.lunch_batches(f, sid, start, end)
        offered = moe.offered_kitchens(f, sid, start, end)
        return batches, offered

    for s, res, err in f.pmap(crawl_school, chosen):
        sid = s["school_id"]
        if err:
            school_errors += 1
            log.warning("school %s failed: %s", sid, err)
            school_batches[sid], school_kitchen_days[sid] = [], {}
            continue
        batches, offered = res
        school_batches[sid] = batches
        days: dict[int, set[str]] = defaultdict(set)
        for b in batches:
            days[b["KitchenId"]].add(b["date"])
        for k in offered:  # fallback when the meal list lacks a kitchen
            if k["KitchenId"] not in days:
                for o in k.get("offering") or []:
                    d = moe.parse_date(o.get("MenuDate"))
                    if o.get("MenuType") == 1 and d and start <= d <= end:
                        days[k["KitchenId"]].add(d.isoformat())
        school_kitchen_days[sid] = {kid: sorted(v) for kid, v in days.items() if v}

    # ---- 3. kitchen profiles + native reverse lookup -------------------------
    kitchen_ids = sorted({kid for d in school_kitchen_days.values() for kid in d})
    log.info("kitchens: %d", len(kitchen_ids))
    profiles: dict[int, dict] = {}
    prof_err = 0
    for kid, res, err in f.pmap(lambda k: moe.kitchen_profile(f, k), kitchen_ids):
        if err or not res:
            prof_err += 1
            log.warning("kitchen %s profile failed: %s", kid, err)
        else:
            profiles[kid] = res
    commercial_ids = [k for k, p in profiles.items() if p.get("KitchenType") == "005"]
    offering: dict[int, list[dict]] = {}
    off_err = 0
    for kid, res, err in f.pmap(lambda k: moe.offering_schools(f, k), commercial_ids):
        if err:
            off_err += 1
        else:
            offering[kid] = res

    # ---- 4. dishes (recent 5 days) + ingredients (latest N days per pair) ------
    school_recent_dates: dict[int, list[str]] = {}
    dish_jobs: list[str] = []
    for sid, batches in school_batches.items():
        dates = sorted({b["date"] for b in batches})[-5:]
        school_recent_dates[sid] = dates
        dish_jobs += [b["BatchDataId"] for b in batches if b["date"] in dates]
    dishes_by_batch: dict[str, list[dict]] = {}
    dish_err = 0
    for bid, res, err in f.pmap(lambda b: moe.dishes(f, b), sorted(set(dish_jobs))):
        if err:
            dish_err += 1
        else:
            dishes_by_batch[bid] = res

    ing_jobs: list[tuple[int, int, str, str]] = []  # sid, kid, date, batch id
    for sid, kdays in school_kitchen_days.items():
        by_key = {(b["KitchenId"], b["date"]): b["BatchDataId"] for b in school_batches[sid]}
        for kid, days in kdays.items():
            for d in days[-args.ingredient_days:]:
                if (kid, d) in by_key:
                    ing_jobs.append((sid, kid, d, by_key[(kid, d)]))
    log.info("fetching ingredients for %d batches", len(ing_jobs))
    rows_by_pair: dict[tuple[int, int], dict[str, list[dict]]] = defaultdict(dict)
    ing_err = 0
    for job, res, err in f.pmap(lambda j: moe.ingredients(f, j[3]), ing_jobs):
        if err:
            ing_err += 1
            continue
        sid, kid, d, _ = job
        rows_by_pair[(sid, kid)][d] = res
    pair_aggs = {pair: agg.aggregate_ingredients(rows) for pair, rows in rows_by_pair.items()}

    moe_errors = school_errors + prof_err + off_err + dish_err + ing_err
    moe_total = len(chosen) + len(kitchen_ids) + len(commercial_ids) + len(set(dish_jobs)) + len(ing_jobs)
    sources_meta.append({
        "id": "moe", "name": "教育部 午餐食材登錄平臺", "url": moe.BASE,
        "status": _src_status(moe_total, moe_errors), "record_count": len(ing_jobs),
        "note": f"{len(chosen)} 所學校、{len(kitchen_ids)} 間廚房、{len(ing_jobs)} 份食材登錄；請求失敗 {moe_errors} 次",
    })

    # ---- 5. companies --------------------------------------------------------
    kitchen_key: dict[int, str] = {}
    companies: dict[str, dict] = {}

    def get_company(key: str, ubn: str | None, name: str) -> dict:
        return companies.setdefault(key, {
            "key": key, "ubn": ubn, "name": name, "roles": set(), "kitchen_ids": set(),
            "kitchen_type": None, "haccp": None, "fda_id": None, "address": None, "tel": None,
            "owner": None, "qualifier": None, "fda_ids": set(), "nutritionist": None, "chef": None, "manufacturers": set(),
            "moea": None, "pcc": [], "news": [], "caterer_stats": {"lines": 0, "cert": 0, "ubn_valid": 0, "origin_lot": 0.0},
            "supplier_stats": {"lines": 0, "cert": 0, "origin_lot": 0.0}, "supplier_ids": [],
            "crawled": {"caterer": {}, "supplier": {}},
        })

    for kid in kitchen_ids:
        p = profiles.get(kid)
        if not p:
            name = next((b["KitchenName"] for bs in school_batches.values() for b in bs if b["KitchenId"] == kid), f"廚房 {kid}")
            key, ubn = f"k{kid}", None
            c = get_company(key, ubn, name)
        else:
            key, ubn = company_key_for_kitchen(p, kid)
            c = get_company(key, ubn, p.get("KitchenName") or f"廚房 {kid}")
            ktype = p.get("KitchenType")
            c["kitchen_type"] = ktype
            c["roles"].add("caterer" if ktype == "005" else "school_kitchen" if ktype in moe.SCHOOL_KITCHEN_TYPES else "kitchen")
            c["haccp"] = c["haccp"] or (p.get("HACCP") if truthy_text(p.get("HACCP")) else None)
            fda = p.get("fdaCompanyId") or next((i.get("fdaCompanyId") for i in p.get("fda_info") or []), None)
            c["fda_id"] = c["fda_id"] or fda
            c["address"] = c["address"] or p.get("Address")
            c["tel"] = c["tel"] or p.get("Tel")
            c["owner"] = c["owner"] or p.get("Owner")
            c["qualifier"] = c.get("qualifier") or (p.get("Qualifier") if truthy_text(p.get("Qualifier")) else None)
            c["nutritionist"] = c["nutritionist"] or p.get("Nutritionist")
            c["chef"] = c["chef"] or p.get("Chef")
            c["fda_info"] = (c.get("fda_info") or []) + (p.get("fda_info") or [])
            for i in [{"fdaCompanyId": p.get("fdaCompanyId")}] + list(p.get("fda_info") or []):
                if i.get("fdaCompanyId"):
                    c["fda_ids"].add(i["fdaCompanyId"])
        kitchen_key[kid] = key
        c["kitchen_ids"].add(kid)

    for (sid, kid), a in pair_aggs.items():
        ckey = kitchen_key[kid]
        c = companies[ckey]
        t = a["totals"]
        cs = c["caterer_stats"]
        for k in ("lines", "cert", "ubn_valid", "origin_lot"):
            cs[k] += t[k]
        for skey, s in a["suppliers"].items():
            sc = get_company(skey, s["ubn"], s["name"])
            sc["roles"].add("supplier")
            sc["fda_id"] = sc["fda_id"] or s["fda_id"]
            sc["manufacturers"] |= s["manufacturers"]
            ss = sc["supplier_stats"]
            ss["lines"] += s["lines"]
            ss["cert"] += s["cert"]
            ss["origin_lot"] += s["origin_lot"]
    for skey, per_school in agg.build_supplier_reverse_index(pair_aggs).items():
        companies[skey]["crawled"]["supplier"] = {sid: len(days) for sid, days in per_school.items()}
    for kid, per_school in agg.build_kitchen_school_index(school_kitchen_days).items():
        companies[kitchen_key[kid]]["crawled"]["caterer"].update(per_school)

    # ---- 6. enrichment (best effort) ------------------------------------------
    ubn_companies = [c for c in companies.values() if c["ubn"]]
    ubn_companies.sort(key=lambda c: (("caterer" not in c["roles"]), -c["supplier_stats"]["lines"]))
    enrich_targets = [c for c in ubn_companies if "caterer" in c["roles"]] + \
                     [c for c in ubn_companies if "caterer" not in c["roles"]][: args.max_suppliers_enrich]
    log.info("enriching %d companies via g0v", len(enrich_targets))
    g0v_err = g0v_found = 0
    for c, res, err in f.pmap(lambda c: enrich.fetch_g0v_company(f, c["ubn"]), enrich_targets):
        if err:
            g0v_err += 1
        elif res:
            g0v_found += 1
            c["moea"] = res
    sources_meta.append({
        "id": "g0v_company", "name": "g0v 公司登記查詢（經濟部商工登記）", "url": "https://company.g0v.ronny.tw/",
        "status": _src_status(len(enrich_targets), g0v_err), "record_count": g0v_found,
        "note": f"查詢 {len(enrich_targets)} 家（團膳全部＋供應商前 {args.max_suppliers_enrich} 家），查得 {g0v_found} 家，失敗 {g0v_err} 家",
    })
    caterers_ubn = [c for c in companies.values() if "caterer" in c["roles"] and c["ubn"]]
    pcc_err = pcc_found = 0
    for c in caterers_ubn:  # sequential: the PCC API rate-limits parallel callers (HTTP 429)
        try:
            c["pcc"] = enrich.fetch_pcc(f, c["ubn"], today)
            pcc_found += len(c["pcc"])
        except Exception as e:  # noqa: BLE001
            pcc_err += 1
            log.warning("pcc %s failed: %s", c["ubn"], e)
    sources_meta.append({
        "id": "pcc", "name": "政府電子採購網（g0v PCC API）", "url": "https://pcc-api.openfun.app/",
        "status": _src_status(len(caterers_ubn), pcc_err), "record_count": pcc_found,
        "note": f"僅查詢團膳業者 {len(caterers_ubn)} 家，取近 3 年含午餐／團膳／食材／餐盒／伙食關鍵字之決標，最多 10 筆；失敗 {pcc_err} 家",
    })

    caterers_all = [c for c in companies.values() if "caterer" in c["roles"]]
    news_err = news_found = 0
    for c in caterers_all:
        try:
            c["news"] = enrich.fetch_google_news(f, c["name"], today)
            news_found += len(c["news"])
        except Exception as e:  # noqa: BLE001
            news_err += 1
            log.warning("google_news %s failed: %s", c["name"], e)
    sources_meta.append({
        "id": "google_news", "name": "Google News 食安／團膳相關新聞（近一年）", "url": "https://news.google.com/",
        "status": _src_status(len(caterers_all), news_err), "record_count": news_found,
        "note": f"查詢團膳業者 {len(caterers_all)} 家，標題須含簡稱且符合食安／團膳關鍵字，每家最多 6 則（不列入評分扣分）；失敗 {news_err} 家",
    })

    record_results = rec.load_all(f)
    for r in record_results:
        sources_meta.append(r.meta())
    checkpo = rec.load_taipei_checkpo()
    hyg = rec.load_hygiene(f)
    sources_meta.extend(r.meta() for r in hyg.sources)
    by_ubn, by_name = rec.index_records(record_results)
    source_names = {r.id: r.name for r in record_results}
    links = enrich.shared_links({
        k: {"name": c["name"], "address": (c["moea"] or {}).get("address"),
            "representative": (c["moea"] or {}).get("representative")}
        for k, c in companies.items() if c["moea"]})

    # ---- 7. score ----------------------------------------------------------------
    for c in companies.values():
        primary_caterer = "caterer" in c["roles"]
        if primary_caterer:
            cs = c["caterer_stats"]
            r = agg.rates(cs["lines"], cs["cert"], cs["ubn_valid"], cs["origin_lot"])
        else:
            ss = c["supplier_stats"]
            r = agg.rates(ss["lines"], ss["cert"], None, ss["origin_lot"])
        c.update(r)
        c["moea_status"] = (c["moea"] or {}).get("status")
        c["taipei_demerits"] = rec.match_taipei_checkpo(
            checkpo, [c["name"], (c["moea"] or {}).get("name")], primary_caterer
        )
        c["records"] = rec.match_records(c["ubn"], c["name"], by_ubn, by_name, source_names)
        c["records"].extend(rec.taipei_checkpo_records(c["taipei_demerits"], today))
        c["records"].sort(key=lambda x: x.get("date") or "", reverse=True)
        c["hygiene"] = (rec.match_hygiene(hyg, [c["name"], (c["moea"] or {}).get("name")], sorted(c["fda_ids"] | ({c["fda_id"]} if c["fda_id"] else set())))
                        if primary_caterer else None)
        res = score_company({**c, "roles": c["roles"]}, c["records"], today)
        c.update(score=res["score"], is_school_kitchen=res["is_school_kitchen"],
                 score_breakdown=res["score_breakdown"], flag_count=len(res["flags"]))
        # 3Q1C rate for school kitchens still comes from caterer stats (set above only when roles had caterer)
        if c["is_school_kitchen"]:
            cs = c["caterer_stats"]
            c.update(agg.rates(cs["lines"], cs["cert"], cs["ubn_valid"], cs["origin_lot"]))
        c["role_list"] = sorted(c["roles"])

    # ---- 8. served schools -------------------------------------------------------
    for c in companies.values():
        served: dict[int, dict] = {}
        for role, kids in (("caterer", c["kitchen_ids"] if c["roles"] & {"caterer", "school_kitchen", "kitchen"} else set()),):
            off: list[dict] = []
            for kid in kids:
                off += offering.get(kid, [])
            c["nationwide_school_count"] = len({o["SchoolId"] for o in off}) if off else None
            for s in agg.served_schools(off, c["crawled"]["caterer"], directory, "團膳業者" if c["kitchen_type"] == "005" else "學校廚房"):
                served[s["school_id"]] = s
        if "supplier" in c["roles"]:
            for s in agg.served_schools(None, c["crawled"]["supplier"], directory, "食材供應商"):
                if s["school_id"] in served:
                    served[s["school_id"]]["role"] += "／食材供應商"
                else:
                    served[s["school_id"]] = s
        c["served_schools"] = sorted(served.values(), key=lambda x: (x["city"], x["district"], x["name"]))
        c.setdefault("nationwide_school_count", None)

    # ---- 9. write output -----------------------------------------------------------
    out: Path = Path(args.out)
    for sub in ("schools", "companies"):
        for old in (out / sub).glob("*.json"):
            old.unlink()
    flagged = 0
    companies_index = []
    for c in sorted(companies.values(), key=lambda c: (c["name"] or "", c["key"])):
        if c["flag_count"]:
            flagged += 1
        companies_index.append({
            "key": c["key"], "ubn": c["ubn"], "name": c["name"], "roles": c["role_list"], "score": c["score"],
            "is_school_kitchen": c["is_school_kitchen"], "haccp": bool(c["haccp"]),
            "fda_id": c["fda_id"], "moea_status": c["moea_status"],
            "tp_ntpc_school_count": len(c["served_schools"]),
            "nationwide_school_count": c["nationwide_school_count"], "flag_count": c["flag_count"],
            "news_count": len(c.get("news") or []), "cert_rate": _r(c["cert_rate"]),
            "demerit_latest": _demerit_latest(c.get("taipei_demerits")),
        })
        write_json(out / "companies" / f"{c['key']}.json", company_detail(c, links.get(c["key"], []), len(chosen), args))
    write_json(out / "companies.json", companies_index)
    write_json(out / "taipei_demerits.json", _build_taipei_demerits_output(checkpo, companies))

    schools_index = []
    for s in directory_list:
        sid = s["school_id"]
        crawled = sid in school_kitchen_days
        detail = school_detail(s, crawled, school_kitchen_days.get(sid, {}), school_batches.get(sid, []), kitchen_key,
                               companies, pair_aggs, dishes_by_batch, school_recent_dates.get(sid, []), start, end)
        if crawled:
            write_json(out / "schools" / f"{sid}.json", detail)
        schools_index.append({
            "school_id": sid, "name": s["name"], "city": s["city"], "district": s["district"],
            "level": s.get("level", ""), "kitchen_mode": detail["kitchen_mode"], "crawled": crawled,
            "caterers": [{"key": k["key"], "name": k["name"], "score": k["score"], "has_flags": k["has_flags"],
                          "news_count": k.get("news_count", 0), "demerit_latest": k.get("demerit_latest")}
                         for k in detail["caterers"]],
            "supplier_count": len(detail["suppliers"]), "cert_rate": detail["stats"]["cert_rate"],
            "avg_caterer_score": detail["stats"]["avg_caterer_score"],
        })
    write_json(out / "schools.json", schools_index)

    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "period_start": start.isoformat(), "period_end": end.isoformat(), "days": args.days,
        "school_count": len(chosen), "directory_school_count": len(directory_list),
        "sample_mode": not args.full and bool(args.sample) and args.sample < len(directory_list),
        "caterer_count": sum(1 for c in companies.values() if "caterer" in c["roles"]),
        "supplier_count": sum(1 for c in companies.values() if "supplier" in c["roles"]),
        "school_kitchen_count": sum(1 for c in companies.values() if c["is_school_kitchen"]),
        "flagged_company_count": flagged,
        "ingredient_days": args.ingredient_days,
        "sources": sources_meta,
    }
    write_json(out / "meta.json", meta)
    f.close()
    log.info("http stats: %s", f.stats)
    return meta


def _r(v):
    return None if v is None else round(v, 3)


def _demerit_latest(td: dict | None) -> dict | None:
    if not td or not td.get("latest"):
        return None
    lat = td["latest"]
    return {
        "short_label": lat["short_label"],
        "label": lat["label"],
        "taipei_schools": lat["taipei_schools"],
        "minor_avg": lat["minor_avg"],
        "major_avg": lat["major_avg"],
        "updated_at": lat["updated_at"],
    }


def _build_taipei_demerits_output(checkpo: dict | None, companies: dict[str, dict]) -> dict:
    """Enrich checkpo semester tables with matched company_key, ubn, and score for the ranking page."""
    if not checkpo:
        return {"source": rec.CHECKPO_SOURCE_NAME, "source_url": rec.CHECKPO_URL, "fetched_at": None, "semesters": []}
    matched_by_vendor: dict[str, dict] = {}
    for c in companies.values():
        td = c.get("taipei_demerits")
        if not td:
            continue
        matched_by_vendor[norm_name(td["vendor_name"])] = {
            "company_key": c["key"],
            "ubn": c["ubn"],
            "score": c["score"],
            "match": td["match"],
        }
    semesters_out = []
    for s in checkpo.get("semesters") or []:
        vendors_out = []
        for v in s.get("vendors") or []:
            hit = matched_by_vendor.get(norm_name(v.get("name"))) or {}
            vendors_out.append({
                "name": v["name"],
                "taipei_schools": int(v["taipei_schools"]),
                "minor_avg": float(v["minor_avg"]),
                "major_avg": float(v["major_avg"]),
                "updated_at": v.get("updated_at"),
                "company_key": hit.get("company_key"),
                "ubn": hit.get("ubn"),
                "score": hit.get("score"),
                "match": hit.get("match"),
            })
        semesters_out.append({
            "id": s.get("id"),
            "academic_year": s.get("academic_year"),
            "semester": s.get("semester"),
            "label": s.get("label"),
            "short_label": s.get("short_label"),
            "start_date": s.get("start_date"),
            "end_date": s.get("end_date"),
            "vendors": vendors_out,
        })
    return {
        "source": checkpo.get("source") or rec.CHECKPO_SOURCE_NAME,
        "source_url": checkpo.get("source_url") or rec.CHECKPO_URL,
        "fetched_at": checkpo.get("fetched_at"),
        "semesters": semesters_out,
    }


def company_detail(c: dict, shared: list[dict], crawled_schools: int, args) -> dict:
    moea = c["moea"] or {}
    profile = {
        "ubn": c["ubn"], "name": c["name"], "kitchen_type": c["kitchen_type"],
        "kitchen_type_label": moe.KITCHEN_TYPE_LABELS.get(c["kitchen_type"]),
        "address": c["address"] or moea.get("address"), "tel": c["tel"], "owner": c["owner"],
        "nutritionist": c["nutritionist"], "chef": c["chef"], "qualifier": c["qualifier"], "haccp": c["haccp"],
        "fda_id": c["fda_id"], "fda_id_valid": is_valid_fda_id(c["fda_id"]),
        "moea_status": c["moea_status"], "capital": moea.get("capital"),
        "representative": moea.get("representative"), "manufacturers": sorted(c["manufacturers"])[:30],
        "links": ([{"label": "經濟部商工登記（g0v）", "url": f"https://company.g0v.ronny.tw/id/{c['ubn']}"}] if c["ubn"] else []),
    }
    note = None
    if "supplier" in c["roles"] and not c["is_school_kitchen"]:
        note = f"食材供應商的服務學校數僅統計本次檢查的 {crawled_schools} 所學校與最近 {args.ingredient_days} 個供餐日的抽樣。"
    return {
        "key": c["key"], "name": c["name"], "ubn": c["ubn"], "roles": c["role_list"],
        "is_school_kitchen": c["is_school_kitchen"], "score": c["score"],
        "score_breakdown": c["score_breakdown"], "profile": profile,
        "kitchen_ids": sorted(c["kitchen_ids"]), "qualifier": c["qualifier"],
        "nutritionist": c["nutritionist"], "chef": c["chef"], "fda_ids": sorted(c["fda_ids"]),
        "hygiene": c["hygiene"],
        "traceability": {"cert_rate": _r(c["cert_rate"]), "supplier_ubn_rate": _r(c["supplier_ubn_rate"]),
                         "origin_lot_rate": _r(c["origin_lot_rate"]),
                         "ingredient_lines": c["caterer_stats"]["lines"] if "supplier" not in c["roles"] or "caterer" in c["roles"]
                         else c["supplier_stats"]["lines"]},
        "flag_count": c["flag_count"], "records": c["records"], "taipei_demerits": c.get("taipei_demerits"),
        "pcc_tenders": c["pcc"],
        "news": c.get("news") or [], "news_count": len(c.get("news") or []),
        "shared_links": shared, "served_schools": c["served_schools"],
        "tp_ntpc_school_count": len(c["served_schools"]),
        "nationwide_school_count": c["nationwide_school_count"], "coverage_note": note,
    }


def school_detail(s, crawled, kdays, batches, kitchen_key, companies, pair_aggs, dishes_by_batch,
                  recent_dates, start, end) -> dict:
    sid = s["school_id"]
    types = {companies[kitchen_key[k]]["kitchen_type"] for k in kdays}
    mode = kitchen_mode(types)
    caterers = []
    for kid, days in sorted(kdays.items()):
        c = companies[kitchen_key[kid]]
        caterers.append({
            "key": c["key"], "kitchen_id": kid, "name": c["name"], "kitchen_type": c["kitchen_type"],
            "kitchen_type_label": moe.KITCHEN_TYPE_LABELS.get(c["kitchen_type"], "未知"),
            "is_school_kitchen": c["is_school_kitchen"], "score": c["score"], "has_flags": c["flag_count"] > 0,
            "news_count": len(c.get("news") or []),
            "demerit_latest": _demerit_latest(c.get("taipei_demerits")),
            "haccp": bool(c["haccp"]), "fda_id": c["fda_id"], "serving_days": len(days),
            "first_day": days[0], "last_day": days[-1], "address": c["address"],
        })
    # suppliers: merge across kitchens of this school
    sup: dict[str, dict] = {}
    tot = {"lines": 0, "cert": 0, "ubn_valid": 0, "origin_lot": 0.0}
    sampled_days: set[str] = set()
    for (psid, kid), a in pair_aggs.items():
        if psid != sid:
            continue
        for k in ("lines", "cert", "ubn_valid", "origin_lot"):
            tot[k] += a["totals"][k]
        sampled_days |= set(a["totals"]["dates"])
        for skey, v in a["suppliers"].items():
            e = sup.setdefault(skey, {"lines": 0, "cert": 0, "days": set(), "kitchens": set()})
            e["lines"] += v["lines"]
            e["cert"] += v["cert"]
            e["days"] |= v["days"]
            e["kitchens"].add(kitchen_key[kid])
    suppliers = []
    for skey, e in sup.items():
        c = companies[skey]
        suppliers.append({
            "key": skey, "ubn": c["ubn"], "name": c["name"], "frequency": len(e["days"]), "lines": e["lines"],
            "cert_rate": _r(e["cert"] / e["lines"]) if e["lines"] else None, "score": c["score"],
            "has_flags": c["flag_count"] > 0, "via_kitchens": sorted(e["kitchens"]),
        })
    suppliers.sort(key=lambda x: (-x["frequency"], -x["lines"], x["name"]))
    menus = []
    for b in sorted(batches, key=lambda b: (b["date"], b["KitchenId"])):
        if b["date"] in recent_dates:
            menus.append({
                "date": b["date"], "kitchen_key": kitchen_key.get(b["KitchenId"]), "kitchen_name": b.get("KitchenName"),
                "calorie": b.get("Calorie"),
                "dishes": [{"name": d.get("DishName"), "type": d.get("DishType")}
                           for d in dishes_by_batch.get(b["BatchDataId"], [])],
            })
    menus.sort(key=lambda m: m["date"], reverse=True)
    scored = [x["score"] for x in caterers if x["score"] is not None]
    r = agg.rates(tot["lines"], tot["cert"], tot["ubn_valid"], tot["origin_lot"])
    return {
        "school_id": sid, "name": s["name"], "city": s["city"], "district": s["district"],
        "level": s.get("level", ""),
        "kitchen_mode": KITCHEN_MODE_LABELS[mode], "kitchen_mode_code": mode,
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "caterers": caterers, "suppliers": suppliers, "recent_menus": menus,
        "stats": {
            "cert_rate": _r(r["cert_rate"]), "supplier_ubn_rate": _r(r["supplier_ubn_rate"]),
            "origin_lot_rate": _r(r["origin_lot_rate"]), "ingredient_lines": tot["lines"],
            "sampled_days": len(sampled_days), "supplier_count": len(suppliers),
            "avg_caterer_score": round(sum(scored) / len(scored), 1) if scored else None,
        },
    }


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Build school-lunch-watch static data")
    p.add_argument("--days", type=int, default=60, help="look-back window in calendar days")
    p.add_argument("--sample", type=int, default=15, help="number of random schools (ignored with --full)")
    p.add_argument("--full", action="store_true", help="all Taipei/New Taipei K-12 schools")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--ingredient-days", type=int, default=8, help="latest serving days sampled per school+kitchen")
    p.add_argument("--max-suppliers-enrich", type=int, default=700)
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--ttl-hours", type=float, default=24)
    p.add_argument("--refresh", action="store_true", help="ignore the disk cache")
    p.add_argument("--cache", default=str(ROOT / "cache"))
    p.add_argument("--out", default=str(DEFAULT_OUT))
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    meta = build(args)
    print(json.dumps({k: v for k, v in meta.items() if k != "sources"}, ensure_ascii=False, indent=2))
    for s in meta["sources"]:
        print(f"  [{s['status']:<11}] {s['id']:<14} n={s['record_count']:<6} {s['note']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
