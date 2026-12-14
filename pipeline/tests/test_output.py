"""End-to-end build with faked network functions; validates the JSON output schema."""
import json
from argparse import Namespace

from pipeline import build as b
from pipeline import enrich, moe, records
from pipeline.schema import validate_dir

SCHOOLS = [
    {"school_id": 1, "code": "1", "name": "甲國小", "city": "臺北市", "district": "中山區"},
    {"school_id": 2, "code": "2", "name": "乙國小", "city": "新北市", "district": "板橋區"},
]


def _fake_moe(monkeypatch, today):
    from datetime import timedelta
    d1 = (today - timedelta(days=3)).isoformat()
    d2 = (today - timedelta(days=2)).isoformat()

    def batches(f, sid, s, e):
        out = []
        for d in (d1, d2):
            out.append({"BatchDataId": f"{sid}{d}-10", "KitchenId": 10, "KitchenName": "雙翼食品有限公司",
                        "date": d, "Calorie": "700"})
        if sid == 2:
            out.append({"BatchDataId": f"2{d1}-20", "KitchenId": 20, "KitchenName": "乙校自立廚房",
                        "date": d1, "Calorie": "650"})
        return out

    profiles = {
        10: {"KitchenName": "雙翼食品有限公司", "KitchenType": "005", "CompanyId": "25036878", "HACCP": "",
             "fdaCompanyId": "F-125036878-00000-2", "Address": "新北市樹林區", "fda_info": []},
        20: {"KitchenName": "乙校自立廚房", "KitchenType": "006", "CompanyId": "", "HACCP": "", "fda_info": []},
    }
    monkeypatch.setattr(moe, "list_schools", lambda f: SCHOOLS)
    monkeypatch.setattr(moe, "lunch_batches", batches)
    monkeypatch.setattr(moe, "offered_kitchens", lambda f, sid, s, e: [])
    monkeypatch.setattr(moe, "kitchen_profile", lambda f, k: profiles[k])
    monkeypatch.setattr(moe, "offering_schools", lambda f, k: [{"SchoolId": 1}, {"SchoolId": 2}, {"SchoolId": 777}])
    monkeypatch.setattr(moe, "dishes", lambda f, bid: [{"DishName": "白飯", "DishType": "主食", "DishOrder": 1}])
    monkeypatch.setattr(moe, "ingredients", lambda f, bid: [{
        "SupplierCompanyId": "54100343", "SupplierName": "良朋農產有限公司", "Origin": "臺灣", "LotNumber": "A1",
        "Certification": [{"SourceCertification": "產銷履歷"}], "Manufacturer": "良朋",
        "fdaInfo": [{"fdaCompanyId": "H-154100343-00000-5"}]}])
    monkeypatch.setattr(enrich, "fetch_g0v_company", lambda f, ubn: {
        "name": "x", "status": "核准設立", "capital": "1", "representative": "王", "address": "某地"})
    monkeypatch.setattr(enrich, "fetch_pcc", lambda f, ubn, today: [])
    monkeypatch.setattr(records, "load_hygiene", lambda f: records.HygieneData(rows={
        "tfda_haccp_factory": [{"業者名稱": "雙翼食品有限公司", "公告類別": "餐盒食品工廠", "每日最大安全生產量_餐食份": "5000"}],
        "tfda_haccp_cert": [], "tfda_ghp": [], "tfda_tier2_qc": [], "taipei_ghp": []}))
    monkeypatch.setattr(records, "load_all", lambda f: [
        records.SourceResult("tfda", "TFDA", "u", "unavailable", 0, "offline test")])
    monkeypatch.setattr(records, "load_taipei_checkpo", lambda path=None: {
        "source": "臺北市學校午餐營養探索樂園（午餐記點查詢）",
        "source_url": "https://eatingright.tp.edu.tw/checkpo/index.php",
        "fetched_at": "2026-12-14T13:40:07+00:00",
        "semesters": [{
            "id": 11, "academic_year": 115, "semester": 1,
            "label": "115學年度 第1學期", "short_label": "115-1",
            "start_date": "2026-08-31", "end_date": today.isoformat(),
            "vendors": [{
                "name": "雙翼食品有限公司", "taipei_schools": 5,
                "minor_avg": 0.4, "major_avg": 0.0, "updated_at": today.isoformat(),
            }],
        }],
    })


def test_build_output_schema(tmp_path, monkeypatch):
    from datetime import date
    _fake_moe(monkeypatch, date.today())
    args = Namespace(days=30, sample=0, full=True, seed=1, ingredient_days=8, max_suppliers_enrich=10, workers=2,
                     ttl_hours=1, refresh=True, cache=str(tmp_path / "cache"), out=str(tmp_path / "out"))
    meta = b.build(args)
    assert validate_dir(tmp_path / "out") == []
    assert meta["school_count"] == 2 and meta["caterer_count"] == 1 and meta["supplier_count"] == 1
    companies = {c["key"]: c for c in json.loads((tmp_path / "out/companies.json").read_text())}
    assert companies["k20"]["is_school_kitchen"] and companies["k20"]["score"] is None
    assert companies["25036878"]["score"] is not None
    detail = json.loads((tmp_path / "out/companies/25036878.json").read_text())
    assert detail["nationwide_school_count"] == 3 and detail["tp_ntpc_school_count"] == 2  # 777 not in directory
    assert detail["kitchen_ids"] == [10] and "qualifier" in detail and "fda_ids" in detail
    assert detail["hygiene"]["haccp_factory"]["matched"] and detail["hygiene"]["haccp_factory"]["match"] == "name_exact"
    assert detail["taipei_demerits"]["latest"]["minor_avg"] == 0.4
    assert detail["score"] == 99  # 100 - demerit_deduction(0.4, 0.0)
    assert any("食藥署" in r["detail"] for r in detail["score_breakdown"] if r["label"] == "HACCP")
    dem_out = json.loads((tmp_path / "out/taipei_demerits.json").read_text())
    assert dem_out["semesters"][0]["vendors"][0]["company_key"] == "25036878"
    sup = json.loads((tmp_path / "out/companies/54100343.json").read_text())
    assert {s["school_id"] for s in sup["served_schools"]} == {1, 2}
    assert sup["taipei_demerits"] is None
    school2 = json.loads((tmp_path / "out/schools/2.json").read_text())
    assert school2["kitchen_mode"] == "團膳＋自立廚房" and len(school2["recent_menus"]) == 3


def test_validate_reports_problems(tmp_path):
    (tmp_path / "meta.json").write_text("{}")
    assert any("meta" in e for e in validate_dir(tmp_path))
