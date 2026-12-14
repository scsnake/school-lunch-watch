from datetime import date

from pipeline.aggregate import (aggregate_ingredients, build_kitchen_school_index,
                                build_supplier_reverse_index, served_schools, supplier_key)
from pipeline.enrich import parse_g0v_company, parse_pcc_records, shared_links
from pipeline.moe import is_3q1c
from pipeline.records import (
    SourceResult,
    demerit_deduction,
    fetch_eatingright,
    index_records,
    match_records,
    match_taipei_checkpo,
    normalize_rows,
    rows_from_text,
    taipei_checkpo_records,
)
from pipeline.score import moea_active, recent_flags, score_company
from pipeline.util import (
    caterer_base_name,
    is_valid_fda_id,
    norm_name,
    normalize_ubn,
    parse_date,
    truthy_text,
    ubn_checksum_ok,
)

TODAY = date(2026, 12, 11)


# ---- UBN normalization --------------------------------------------------------
def test_normalize_ubn_variants():
    assert normalize_ubn("25036878") == "25036878"
    assert normalize_ubn(" 2503-6878 ") == "25036878"
    assert normalize_ubn("２５０３６８７８") == "25036878"
    assert normalize_ubn(5036878) == "05036878"  # lost leading zero
    assert normalize_ubn("1234") is None
    assert normalize_ubn("") is None
    assert normalize_ubn(None) is None
    assert normalize_ubn("00000000") is None


def test_ubn_checksum():
    assert ubn_checksum_ok("25036878")
    assert ubn_checksum_ok("54100343")
    assert not ubn_checksum_ok("12345678")
    assert not ubn_checksum_ok(None)


def test_helpers():
    assert is_valid_fda_id("F-125036878-00000-2")
    assert not is_valid_fda_id("abc")
    assert not truthy_text("-") and not truthy_text("") and truthy_text("HACCP 認證")
    assert norm_name("雙翼食品有限公司 ") == norm_name("雙翼食品（有限公司）")
    assert parse_date("113/05/02") == date(2024, 5, 2)
    assert parse_date("2026/10/12") == date(2026, 10, 12)
    assert parse_date(20260908) == date(2026, 9, 8)
    assert parse_date("garbage") is None


# ---- scoring ------------------------------------------------------------------
def _caterer(**kw):
    base = {"roles": {"caterer"}, "kitchen_type": "005", "fda_id": "F-125036878-00000-2", "haccp": "有",
            "moea_status": "核准設立", "cert_rate": 1.0, "supplier_ubn_rate": 1.0, "origin_lot_rate": 1.0}
    base.update(kw)
    return base


def test_caterer_perfect_score():
    r = score_company(_caterer(), [], TODAY)
    assert r["score"] == 100
    assert sum(x["max_points"] for x in r["score_breakdown"]) == 100
    assert all({"label", "points", "max_points", "detail"} <= x.keys() for x in r["score_breakdown"])


def test_caterer_missing_credentials():
    r = score_company(_caterer(fda_id=None, haccp="", moea_status=None, cert_rate=0.5,
                               supplier_ubn_rate=0.5, origin_lot_rate=0.0), [], TODAY)
    # 0 + 0 + 0 | 7.5 + 5 + 0 | 30
    assert r["score"] == round(7.5 + 5 + 30)


def test_inactive_company_gets_no_points():
    assert moea_active("解散") is False
    assert moea_active("核准設立") is True
    assert moea_active(None) is None
    r = score_company(_caterer(moea_status="解散"), [], TODAY)
    assert r["score"] == 90


def test_deductions_window_and_floor():
    recent = {"verified": True, "points": 5, "date": "2026-06-01"}
    old = {"verified": True, "points": 5, "date": "2023-01-01"}
    unverified = {"verified": False, "points": 5, "date": "2026-06-01"}
    assert recent_flags([recent, old, unverified], TODAY) == [recent]
    r = score_company(_caterer(), [recent, old, unverified], TODAY)
    assert r["score"] == 95 and len(r["flags"]) == 1
    many = [{"verified": True, "points": 20, "date": "2026-11-01"}] * 3
    assert score_company(_caterer(), many, TODAY)["score"] == 70  # floor at 0 of the 30 points


def test_supplier_score():
    c = {"roles": {"supplier"}, "fda_id": "H-154100343-00000-5", "moea_status": "核准設立",
         "cert_rate": 0.5, "origin_lot_rate": 1.0}
    r = score_company(c, [], TODAY)
    assert r["score"] == round(20 + 20 + 10 + 10 + 30)
    assert sum(x["max_points"] for x in r["score_breakdown"]) == 100


def test_school_kitchen_has_no_score():
    r = score_company({"roles": {"school_kitchen"}, "kitchen_type": "006", "cert_rate": 0.9}, [], TODAY)
    assert r["score"] is None and r["is_school_kitchen"] is True
    r7 = score_company({"roles": {"school_kitchen"}, "kitchen_type": "007"}, [], TODAY)
    assert r7["score"] is None and r7["is_school_kitchen"]


# ---- ingredients / reverse lookup ---------------------------------------------
def _row(name, ubn, cert=True, origin="臺灣", lot="L1"):
    return {"SupplierName": name, "SupplierCompanyId": ubn, "Origin": origin, "LotNumber": lot,
            "Certification": [{"SourceCertification": "溯源農糧產品"}] if cert else [],
            "Manufacturer": "良朋", "fdaInfo": [{"fdaCompanyId": "H-154100343-00000-5"}]}


def test_3q1c_detection():
    assert is_3q1c([{"SourceCertification": "CAS台灣優良農產品"}])
    assert is_3q1c([{"SourceCertification": "產銷履歷"}])
    assert not is_3q1c([])
    assert not is_3q1c([{"SourceCertification": "ISO22000"}])


def test_supplier_key():
    assert supplier_key("54100343", "A")[0] == "54100343"
    k1 = supplier_key("", "無統編行")
    assert k1[0].startswith("x") and k1[1] is None and k1 == supplier_key("-", "無統編行")


def test_aggregate_ingredients():
    a = aggregate_ingredients({
        "2026-12-01": [_row("良朋農產", "54100343"), _row("某行", "", cert=False, origin="", lot="")],
        "2026-12-02": [_row("良朋農產", "54100343")],
    })
    assert a["totals"]["lines"] == 3 and a["totals"]["cert"] == 2
    s = a["suppliers"]["54100343"]
    assert s["lines"] == 2 and s["days"] == {"2026-12-01", "2026-12-02"} and s["fda_id"].startswith("H-")
    assert a["totals"]["origin_lot"] == 2.0


def test_reverse_indexes():
    a1 = aggregate_ingredients({"2026-12-01": [_row("良朋農產", "54100343")]})
    a2 = aggregate_ingredients({"2026-12-01": [_row("良朋農產", "54100343")], "2026-12-02": [_row("良朋農產", "54100343")]})
    idx = build_supplier_reverse_index({(1, 10): a1, (2, 10): a2})
    assert idx["54100343"] == {1: {"2026-12-01"}, 2: {"2026-12-01", "2026-12-02"}}
    kidx = build_kitchen_school_index({1: {10: ["2026-12-01", "2026-12-02"]}, 2: {10: ["2026-12-01"], 11: ["2026-12-03"]}})
    assert kidx == {10: {1: 2, 2: 1}, 11: {2: 1}}


def test_served_schools_filters_to_directory():
    directory = {1: {"name": "甲國小", "city": "臺北市", "district": "中山區"},
                 2: {"name": "乙國小", "city": "新北市", "district": "板橋區"}}
    offering = [{"SchoolId": 1}, {"SchoolId": 999}, {"SchoolId": 2}]
    out = served_schools(offering, {2: 14}, directory, "團膳業者")
    assert {s["school_id"] for s in out} == {1, 2}
    days = {s["school_id"]: s["days"] for s in out}
    assert days == {1: None, 2: 14}


# ---- enrichment / records -----------------------------------------------------
def test_parse_g0v_company():
    body = {"data": {"公司狀況": "核准設立", "公司名稱": "雙翼食品有限公司", "資本總額(元)": "16,800,000",
                     "代表人姓名": "魏聖哲", "公司所在地": "新北市樹林區忠愛街3號2樓\u00a0\u00a0"}}
    p = parse_g0v_company(body)
    assert p["status"] == "核准設立" and p["representative"] == "魏聖哲" and p["address"].endswith("2樓")
    assert parse_g0v_company({"data": ""}) is None


def test_parse_pcc_filters_keywords_and_age():
    def rec(date_, title, job):
        return {"date": date_, "brief": {"title": title, "type": "決標公告"}, "job_number": job,
                "unit_id": "u", "unit_name": "某校", "source_url": f"https://pcc/{job}"}
    body = {"records": [rec(20260908, "115學年度午餐採購案", "A"), rec(20260101, "電腦採購", "B"),
                        rec(20200101, "午餐採購", "C"), rec(20251201, "團膳服務", "D"),
                        rec(20251201, "團膳服務", "D")]}
    out = parse_pcc_records(body, TODAY)
    assert [r["job_number"] for r in out] == ["A", "D"]  # keyword + 3-year window + dedupe
    assert out[0]["url"] == "https://pcc/A" and out[0]["date"] == "2026-09-08"


def test_shared_links():
    cs = {"a": {"name": "甲", "address": "台北市中山區1號", "representative": "王大明"},
          "b": {"name": "乙", "address": "臺北市中山區 1號", "representative": "李小華"},
          "c": {"name": "丙", "address": "高雄", "representative": "王大明"}}
    links = shared_links(cs)
    assert {l["type"] for l in links["a"]} == {"address", "representative"}
    assert [l["type"] for l in links["b"]] == ["address"]
    assert [l["type"] for l in links["c"]] == ["representative"]


def test_record_parsing_and_matching():
    csv_text = "\ufeff進口商名稱,主旨,發布日期\n雙翼食品有限公司,奶油刮刀,113/05/02\n,無名,2025/01/01\n"
    rows = rows_from_text(csv_text)
    recs, skipped = normalize_rows(rows, "tfda", "http://x", "tfda_nonconforming", 4, name_keys=("進口商名稱",))
    assert skipped == 1 and recs[0]["date"] == "2024-05-02"
    tfda_json = '[[{"進口商名稱":"甲公司"},{"主旨":"x"},{"發布日期":"2026/01/01"}]]'
    assert rows_from_text(tfda_json)[0]["進口商名稱"] == "甲公司"
    by_ubn, by_name = index_records([SourceResult("tfda", "TFDA", "u", "ok", 1, "", recs)])
    m = match_records(None, "雙翼食品（有限公司）", by_ubn, by_name, {"tfda": "TFDA"})
    assert len(m) == 1 and m[0]["match"] == "name_exact" and m[0]["verified"]
    assert match_records(None, "雙翼食品", by_ubn, by_name, {}) == []  # no fuzzy matching


def test_haccp_verified_by_tfda_when_platform_empty():
    from pipeline.records import HygieneData, match_hygiene
    data = HygieneData(rows={
        "tfda_haccp_factory": [], "tfda_ghp": [], "taipei_ghp": [{"業者名稱店名": "上將食品", "食品業者登錄字號": "A-1", "評核結果": "優"}],
        "tfda_haccp_cert": [{"廠商名稱": "上將食品", "證書編號": "X1", "證書狀況": "有效", "證書有效期限": "2027/01/02",
                             "最大安全生產量": "3000 餐食份/日", "食品衛生管理專責人員": "王"}],
        "tfda_tier2_qc": [{"工廠或製造場所名稱": "別名", "食品業者登錄字號": "F-1", "驗證業別": "餐盒", "驗證效期": "112/01/01~115/01/01"}]})
    h = match_hygiene(data, ["上將食品"], ["F-1"])
    assert h["haccp_cert"]["status"] == "有效" and h["haccp_cert"]["valid_until"] == "2027-01-02"
    assert h["tier2_qc"]["match"] == "fda_id"
    assert h["ghp_grades"][0]["grade"] == "優" and h["ghp_grades"][0]["match"] == "name_exact"
    r = score_company(_caterer(haccp="", hygiene=h), [], TODAY)
    assert r["score"] == 100
    assert "食藥署" in [x for x in r["score_breakdown"] if x["label"] == "HACCP"][0]["detail"]
    r2 = score_company(_caterer(haccp="", hygiene=match_hygiene(None, ["x"], [])), [], TODAY)
    assert r2["score"] == 85


def test_taipei_checkpo_matching_and_scoring():
    assert caterer_base_name("中原食品工業開發股份有限公司(北市南湖國小)") == "中原食品工業開發"
    assert caterer_base_name("上將食品有限公司") == "上將食品"
    assert demerit_deduction(0.0, 0.0) == 0.0
    assert demerit_deduction(0.1, 0.0) == 0.5
    assert demerit_deduction(0.3, 0.3) == 3.0
    assert demerit_deduction(2.0, 1.0) == 8.0

    snap = {
        "fetched_at": "2026-12-14T13:40:07+00:00",
        "semesters": [
            {
                "id": 11,
                "academic_year": 115,
                "semester": 1,
                "label": "115學年度 第1學期",
                "short_label": "115-1",
                "start_date": "2026-08-31",
                "end_date": "2027-01-20",
                "vendors": [
                    {"name": "宏遠國際餐飲股份有限公司", "taipei_schools": 33, "minor_avg": 0.3, "major_avg": 0.3, "updated_at": "2026-11-30"},
                    {"name": "中原食品工業開發股份有限公司", "taipei_schools": 17, "minor_avg": 0.1, "major_avg": 0.0, "updated_at": None},
                    {"name": "百原食品有限公司", "taipei_schools": 1, "minor_avg": 0.0, "major_avg": 0.0, "updated_at": None},
                ],
            }
        ],
    }

    # Exact match for caterer
    m1 = match_taipei_checkpo(snap, ["宏遠國際餐飲股份有限公司"], is_caterer=True)
    assert m1 is not None and m1["match"] == "name_exact" and m1["latest"]["major_avg"] == 0.3
    recs1 = taipei_checkpo_records(m1, TODAY)
    assert len(recs1) == 1 and recs1[0]["points"] == 3.0 and recs1[0]["verified"]
    assert score_company(_caterer(), recs1, TODAY)["score"] == 97

    # Base-name match with school suffix & date clamp when updated_at is missing and end_date > today
    m2 = match_taipei_checkpo(snap, ["中原食品工業開發股份有限公司(北市南湖國小)"], is_caterer=True)
    assert m2 is not None and m2["match"] == "name_base"
    recs2 = taipei_checkpo_records(m2, TODAY)
    assert recs2[0]["date"] == TODAY.isoformat() and recs2[0]["points"] == 0.5

    # Zero demerits produce no deduction records
    m3 = match_taipei_checkpo(snap, ["百原食品有限公司"], is_caterer=True)
    assert m3 is not None and taipei_checkpo_records(m3, TODAY) == []

    # Supplier-only companies must never match
    assert match_taipei_checkpo(snap, ["宏遠國際餐飲股份有限公司"], is_caterer=False) is None

    # Login-required source metadata flag
    er_meta = fetch_eatingright(None).meta()  # type: ignore[arg-type]
    assert er_meta["requires_login"] is True
