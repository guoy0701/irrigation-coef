"""python -m unittest discover -s tests -v   （在仓库根目录运行）"""
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from xml.etree import ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import irrigation_coef as cli  # noqa: E402
from irrcoef import coef, ydzs  # noqa: E402
from irrcoef.tables import to_num  # noqa: E402

EX = os.path.join(ROOT, "examples")


def read_text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


PLANTED = json.loads(read_text(os.path.join(EX, "PLANTED.json")))


def D(i, kind, gross, design=None, eff=1000.0, irr=1000.0, source="自流", wt="", prev=None):
    d = {k: (None if v[1] == "n" else "") for k, v in coef.DISTRICT_COLS.items()}
    d.update(_row=2, id=i, name=i, kind=kind, design_area=design, eff_area=eff, irr_area=irr, source=source,
             well_type=wt, intake=gross, prev=prev)
    return d


def C(did, crop, area, quota=None, zone=""):
    return {"_row": 2, "did": did, "zone": zone, "crop": crop, "area": area, "quota": quota}


def F(did, crop, fid, method, **kw):
    f = {k: (None if v[1] == "n" else "") for k, v in coef.FIELD_COLS.items()}
    f.update(_row=2, did=did, crop=crop, fid=fid, method=method, n="1")
    f.update(kw)
    return f


def R(kind, sub, gross, eff=None, count=None, prev=None):
    return {"_row": 2, "kind": kind, "sub": sub, "gross": gross, "eff_area": eff, "count": count, "prev": prev}


def quota_sample(did, kind, net_w, area, gross, **kw):
    """一个用调查净定额算净水量的样点：系数 = net_w*area/1e4/gross。"""
    return D(did, kind, gross, irr=area, eff=area, **kw), C(did, "水稻", area, quota=net_w)


def run_quiet(argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = cli.main(argv)
    return code, buf.getvalue()


def bad_levels(fs):
    return [f for f in fs if f.level in ("错误", "警告")]


class TestFieldFormulas(unittest.TestCase):
    def test_soil_531(self):
        out = []
        w = coef.field_event_w(F("A", "小麦", "f1", "土壤", H=0.6, bd=1.4, th1=15.0, th2=20.0), out)
        self.assertAlmostEqual(w, 420 / 15.0, 6)       # 10²×1.4×1×0.6×5 = 420 m³/hm² = 28 m³/亩
        self.assertEqual(out, [])

    def test_soil_rain_deducted(self):
        w = coef.field_event_w(F("A", "小麦", "f1", "土壤", H=0.6, bd=1.4, th1=15.0, th2=20.0, rain=6.0), [])
        self.assertAlmostEqual(w, (420 - 60) / 15.0, 6)

    def test_paddy_532_rain(self):
        # 灌后 70 mm 里有 10 mm 是降水，灌前 10 mm：净 50 mm = 500 m³/hm²
        w = coef.field_event_w(F("A", "水稻", "f1", "水层", h1=10.0, h2=70.0, rain=10.0), [])
        self.assertAlmostEqual(w, 500 / 15.0, 6)

    def test_inflow_5361_default_k(self):
        w = coef.field_event_w(F("A", "小麦", "f1", "进水", win=200.0, wout=20.0, farea=4.0), [])
        self.assertAlmostEqual(w, 180 * 0.90 / 4.0, 6)
        w2 = coef.field_event_w(F("A", "水稻", "f1", "进水", win=200.0, wout=0.0, farea=4.0, k=0.95), [])
        self.assertAlmostEqual(w2, 47.5, 6)

    def test_sprinkler_drip_quota_min(self):
        out = []
        w = coef.field_event_w(F("A", "小麦", "f1", "喷灌", win=200.0, farea=4.0, eta_s=0.8, quota=30.0), out)
        self.assertAlmostEqual(w, 30.0)                 # 40 > 定额 30，取小（5.3.6-4）
        self.assertEqual([f.rule for f in out], ["F03"])
        self.assertAlmostEqual(coef.field_event_w(F("A", "菜", "f1", "滴灌", win=60.0, farea=4.0), []), 15.0)

    def test_reversed_soil_moisture(self):
        out = []
        self.assertIsNone(coef.field_event_w(F("A", "小麦", "f1", "土壤", H=0.6, bd=1.4, th1=20.0, th2=15.0), out))
        self.assertEqual(out[0].rule, "F01")
        self.assertEqual(out[0].level, "错误")

    def test_season_sum_and_mean(self):
        fs = [F("A", "小麦", "f1", "滴灌", win=40.0, farea=4.0, n="1"), F("A", "小麦", "f1", "滴灌", win=40.0, farea=4.0, n="2"),
              F("A", "小麦", "f2", "滴灌", win=120.0, farea=4.0)]
        s = coef.field_season(fs, [])
        self.assertAlmostEqual(s[("A", "", "小麦")]["w"], (20.0 + 30.0) / 2)   # 5.3.7 求和，5.4.1 平均
        self.assertEqual(s[("A", "", "小麦")]["n_fields"], 2)


class TestClassification(unittest.TestCase):
    def test_scale_and_tier(self):
        self.assertEqual(coef.kind_of_area(9999), "小型")
        self.assertEqual(coef.kind_of_area(10000), "中型")
        self.assertEqual(coef.kind_of_area(299999), "中型")
        self.assertEqual(coef.kind_of_area(300000), "大型")
        self.assertEqual(coef.tier_of_area(49999), "一档")
        self.assertEqual(coef.tier_of_area(50000), "二档")
        self.assertEqual(coef.tier_of_area(150000), "三档")

    def test_norm_well_and_num(self):
        self.assertEqual(coef.norm_well("低压管道输水"), "管灌")
        self.assertEqual(coef.norm_well("防渗渠道输水地面灌"), "防渗")
        self.assertEqual(coef.norm_well("土质渠道"), "土渠")
        self.assertEqual(coef.norm_well("微喷"), "微灌")
        self.assertEqual(coef.norm_well("滴灌"), "微灌")
        self.assertEqual(coef.norm_well("喷灌"), "喷灌")
        self.assertEqual(to_num("１,234.5"), 1234.5)
        self.assertIsNone(to_num("—"))

    def test_gross_rules(self):
        d = D("A", "小型", 100.0)
        d.update(other=5.0, nonag=10.0, spill=2.0)
        self.assertEqual(coef.gross_of(d), (93.0, "计量"))
        w = D("W", "纯井", None)
        w.update(kwh=10000.0, mu=3.0)
        self.assertEqual(coef.gross_of(w), (3.0, "以电折水"))


class TestRegion(unittest.TestCase):
    def build(self, weight="gross"):
        ds, cs = [], []
        for did, kind, w, area, g, design, src, wt in [
            ("B1", "大型", 300, 10000, 600.0, 400000, "自流", ""),     # η=0.5
            ("B2", "大型", 300, 10000, 500.0, 350000, "自流", ""),     # η=0.6
            ("M1", "中型", 300, 10000, 600.0, 20000, "提水", ""),      # 一档 0.5
            ("M2", "中型", 300, 10000, 500.0, 30000, "自流", ""),      # 一档 0.6
            ("M3", "中型", 300, 10000, 400.0, 100000, "自流", ""),     # 二档 0.75
            ("S1", "小型", 300, 1000, 50.0, 2000, "自流", ""),         # 0.6
            ("S2", "小型", 300, 1000, 40.0, 3000, "提水", ""),         # 0.75
            ("W1", "纯井", 200, 100, 2.5, None, "井", "管灌"),          # 0.8
            ("W2", "纯井", 200, 100, 2.0, None, "井", "喷灌")]:         # 1.0 → 不合理，换成 0.9
            if did == "W2":
                g = 200 * 100 / 1e4 / 0.9
            d, c = quota_sample(did, kind, w, area, g, design=design, source=src, wt=wt)
            ds.append(d)
            cs.append(c)
        region = [R("大型", "", 1100.0, eff=20000), R("中型", "一档", 3000.0, eff=50000), R("中型", "二档", 1000.0, eff=30000),
                  R("小型", "", 500.0, eff=20000), R("纯井", "管灌", 300.0, eff=9000), R("纯井", "喷灌", 100.0, eff=1000)]
        return coef.compute({"districts": ds, "fields": [], "crops": cs, "region": region}, {"weight": weight})

    def test_hand_calc_gross(self):
        r = self.build()
        cl = r["classes"]
        self.assertAlmostEqual(cl["大型"]["eta"], (0.5 * 600 + 0.6 * 500) / 1100, 9)          # 9.3.1
        self.assertAlmostEqual(cl["中型"]["eta"], (0.55 * 3000 + 0.75 * 1000) / 4000, 9)       # 9.3.2
        self.assertAlmostEqual(cl["小型"]["eta"], (0.6 + 0.75) / 2, 9)                          # 9.3.3
        self.assertAlmostEqual(cl["纯井"]["eta"], (0.8 * 300 + 0.9 * 100) / 400, 9)             # 9.3.4
        e = (cl["大型"]["eta"] * 1100 + cl["中型"]["eta"] * 4000 + cl["小型"]["eta"] * 500 + cl["纯井"]["eta"] * 400) / 6000
        self.assertAlmostEqual(r["eta_region"], e, 9)                                            # 9.3.5
        self.assertEqual(bad_levels(r["findings"]), [])

    def test_area_weight_option(self):
        r = self.build("area")
        cl = r["classes"]
        self.assertAlmostEqual(cl["中型"]["eta"], (0.55 * 50000 + 0.75 * 30000) / 80000, 9)
        self.assertAlmostEqual(cl["大型"]["eta"], 0.55, 9)    # 两个样点有效面积相同
        self.assertNotAlmostEqual(r["eta_region"], self.build()["eta_region"], 4)

    def test_missing_region_weight_R01_and_R02(self):
        d, c = quota_sample("M1", "中型", 300, 10000, 600.0, design=20000)
        r = coef.compute({"districts": [d], "fields": [], "crops": [c], "region": [R("中型", "二档", 100.0)]})
        rules = {f.rule for f in r["findings"]}
        self.assertIn("R01", rules)
        d2, c2 = quota_sample("S1", "小型", 300, 1000, 50.0, design=2000)
        r2 = coef.compute({"districts": [d2], "fields": [], "crops": [c2], "region": [R("小型", "", 40.0)]})
        self.assertIn("R02", {f.rule for f in r2["findings"]})

    def test_year_change_warnings(self):
        d, c = quota_sample("S1", "小型", 300, 1000, 50.0, design=2000, prev=0.55)       # 0.6 vs 0.55
        r = coef.compute({"districts": [d], "fields": [], "crops": [c],
                          "region": [R("小型", "", 500.0), R("区域", "", None, prev=0.58)]})
        rules = [f.rule for f in r["findings"] if f.level == "警告"]
        self.assertIn("Y01", rules)
        self.assertIn("Y02", rules)


class TestChecks(unittest.TestCase):
    def test_area_checks(self):
        d = D("S1", "小型", 50.0, design=2000, eff=1000, irr=1200)
        r = coef.compute({"districts": [d], "fields": [], "crops": [C("S1", "水稻", 1200, 300)], "region": [R("小型", "", 500.0)]})
        self.assertIn("A01", {f.rule for f in r["findings"]})
        d = D("S2", "小型", 50.0, design=2000, eff=1000, irr=1000)
        r = coef.compute({"districts": [d], "fields": [], "crops": [C("S2", "水稻", 1500, 100), C("S2", "小麦", 900, 50)],
                          "region": [R("小型", "", 500.0)]})
        self.assertIn("A03", {f.rule for f in r["findings"]})

    def test_few_fields_and_wash_and_quota(self):
        d = D("S1", "小型", 50.0, design=2000, eff=1000, irr=1000)
        fs = [F("S1", "水稻", "f1", "滴灌", win=1200.0, farea=4.0)]   # 300 m³/亩，只有 1 块田
        cs = [C("S1", "水稻", 1000), C("S1", "淋洗盐碱", 200, quota=40.0), C("S1", "绿肥", 0, quota=10.0)]
        r = coef.compute({"districts": [d], "fields": fs, "crops": cs, "region": [R("小型", "", 500.0)]})
        rules = [f.rule for f in r["findings"]]
        self.assertIn("F02", rules)
        self.assertIn("A06", rules)
        s = r["samples"][0]
        self.assertAlmostEqual(s["net"], (300 * 1000 + 40 * 200) / 1e4, 9)     # 公式 5.4.4 加淋洗水量
        self.assertAlmostEqual(s["crop_area"], 1000)                              # 淋洗面积不算作物面积

    def test_type_mismatch(self):
        d, c = quota_sample("X", "中型", 300, 1000, 50.0, design=8000)
        r = coef.compute({"districts": [d], "fields": [], "crops": [c], "region": [R("中型", "一档", 500.0)]})
        self.assertIn("C01", {f.rule for f in r["findings"] if f.level == "错误"})
        self.assertTrue(r["samples"][0]["bad"])


class TestExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_clean_example_no_false_alarm(self):
        r = coef.compute(coef.load(os.path.join(EX, "coef_ok")))
        self.assertEqual(bad_levels(r["findings"]), [])
        self.assertEqual(len(r["samples"]), 12)
        self.assertEqual(sum(1 for s in r["samples"] if s["kind"] == "纯井"), 4)
        self.assertTrue(0.5 < r["eta_region"] < 0.65)

    def test_error_example_all_caught(self):
        r = coef.compute(coef.load(os.path.join(EX, "coef_errors")))
        errs = [f for f in r["findings"] if f.level == "错误"]
        planted_ids = {p["id"] for p in PLANTED["coef_errors"]}
        self.assertEqual(len(PLANTED["coef_errors"]), 4)
        for p in PLANTED["coef_errors"]:
            self.assertTrue(any(f.rule == p["rule"] and p["id"] in f.where for f in errs), p)
        for f in bad_levels(r["findings"]):            # 没有误报：每条错误/警告都落在埋错的样点上
            self.assertTrue(any(i in f.where for i in planted_ids), f)
        bad = {s["id"] for s in r["samples"] if s["bad"]}
        self.assertEqual(bad, planted_ids)

    def test_xlsx_equals_csv(self):
        a = coef.compute(coef.load(os.path.join(EX, "coef_ok")))
        b = coef.compute(coef.load(os.path.join(EX, "coef_ok.xlsx")))
        self.assertAlmostEqual(a["eta_region"], b["eta_region"], 12)

    def test_cli_report_md_docx(self):
        out = os.path.join(self.tmp, "c")
        code, text = run_quiet(["calc", os.path.join(EX, "coef_ok"), "-o", out, "--year", "2026"])
        self.assertEqual(code, 0)
        md = read_text(os.path.join(out, "成果报告初稿.md"))
        for h in ("## 1 概述", "## 4 测算方法", "## 6 区域灌溉水有效利用系数", "## 7 合理性分析", "省级复核为准"):
            self.assertIn(h, md)
        summ = json.loads(read_text(os.path.join(out, "summary.json")))
        with zipfile.ZipFile(os.path.join(out, "成果报告初稿.docx")) as z:
            xml = z.read("word/document.xml").decode("utf-8")
            ET.fromstring(xml)
        self.assertIn("%.4f" % summ["eta_region"], xml)
        code2, _ = run_quiet(["calc", os.path.join(EX, "coef_errors"), "-o", os.path.join(self.tmp, "c2")])
        self.assertEqual(code2, 1)

    def test_template_headers_roundtrip(self):
        out = os.path.join(self.tmp, "t")
        run_quiet(["template", "-o", out])
        from irrcoef.tables import load_sheet
        p = os.path.join(out, "灌溉系数-输入模板.xlsx")
        for names, cols in ((["样点灌区"], coef.DISTRICT_COLS), (["典型田块"], coef.FIELD_COLS), (["区域汇总"], coef.REGION_COLS)):
            rows, unknown = load_sheet(p, names, cols)
            self.assertEqual(unknown, [])
        rows, unknown = load_sheet(os.path.join(out, "以电折水-输入模板.xlsx"), ["机井档案"], ydzs.ARCHIVE_COLS)
        self.assertEqual(unknown, [])


# ------------------------------------------------------------ 以电折水
def T(well, unit, q, e, minutes=40, town="甲镇"):
    return {"_row": 2, "well": well, "unit": unit, "town": town, "pump_kw": 15.0, "depth": 80, "pump_type": "",
            "minutes": minutes, "q": q, "e": e}


def A(well, meter, unit, kwh, kw=15.0, town="甲镇", area=100, permit=None, quota=None):
    return {"_row": 2, "well": well, "meter": meter, "town": town, "unit": unit, "pump_kw": kw, "kwh": kwh,
            "area": area, "permit": permit, "quota": quota}


class TestYdzs(unittest.TestCase):
    def test_mu_and_merge(self):
        r = ydzs.compute({"tests": [T("w1", "U", 30, 10), T("w1", "U", 33, 10), T("w2", "U", 30, 10), T("w3", "U", 30, 10)],
                          "archive": [], "prev": []})
        w1 = next(w for w in r["wells"] if w["well"] == "w1")
        self.assertAlmostEqual(w1["mu"], 63 / 20)               # ΣQ/ΣE
        self.assertAlmostEqual(r["units"]["U"]["mu"], (3.15 + 3 + 3) / 3)

    def test_quartiles_excel_inc(self):
        self.assertEqual(ydzs.quartiles([1, 2, 3, 4]), (1.75, 3.25))

    def test_outlier_methods(self):
        ws = [("a", 3.0), ("b", 3.1), ("c", 3.2), ("d", 3.3), ("e", 3.9), ("f", 1.5)]
        o = dict(ydzs.DEFAULTS)
        self.assertEqual(set(ydzs.outliers(ws, dict(o, method="range"))), {"f"})
        self.assertEqual(set(ydzs.outliers(ws, dict(o, method="iqr"))), {"e", "f"})
        self.assertEqual(set(ydzs.outliers(ws, dict(o, method="both"))), {"e", "f"})
        self.assertEqual(set(ydzs.outliers(ws, dict(o, method="range", mu_min=1.0, mu_max=5.0))), set())

    def test_cv_and_fold(self):
        tests = [T("w%d" % i, "U", m * 10, 10) for i, m in enumerate([2.8, 3.0, 3.2])]
        arch = [A("a1", "m1", "U", 1000, permit=2500, area=10, quota=200), A("a2", "m2", "U", 2000, town="乙乡")]
        r = ydzs.compute({"tests": tests, "archive": arch, "prev": []})
        u = r["units"]["U"]
        self.assertAlmostEqual(u["mu"], 3.0)
        self.assertAlmostEqual(u["cv"], 0.2 / 3.0, 9)
        self.assertAlmostEqual(r["tot_v"], 9000.0)                  # V = E × μ
        self.assertAlmostEqual(r["towns"]["乙乡"]["v"], 6000.0)
        self.assertEqual([f["well"] for f in r["over_permit"]], ["a1"])    # 3000 > 2500
        self.assertEqual([f["well"] for f in r["over_quota"]], ["a1"])     # 300 m³/亩 > 200

    def test_archive_rules_unit(self):
        tests = [T("w%d" % i, "U", 30, 10) for i in range(3)] + [T("v1", "V", 25, 10)]
        arch = [A("a1", "m1", "U", 0), A("a2", "m2", "U", 1000), A("a2", "m3", "U", 500), A("a4", "m4", "V", 800),
                A("a5", "m5", "U", 1000, kw=None)]
        r = ydzs.compute({"tests": tests, "archive": arch, "prev": [{"unit": "U", "mu": 2.5}]})
        got = {(f.rule, f.level) for f in r["findings"]}
        self.assertIn(("K06", "警告"), got)     # 电量 0
        self.assertIn(("K04", "警告"), got)     # 一井多表
        self.assertIn(("K08", "警告"), got)     # V 单元只有 1 眼样本井
        self.assertIn(("Y11", "警告"), got)     # 3.0 vs 2.5 = +20%

    def test_short_test_warning(self):
        r = ydzs.compute({"tests": [T("w1", "U", 30, 10, minutes=8)], "archive": [], "prev": []})
        self.assertIn("M02", {f.rule for f in r["findings"]})

    def test_clean_example(self):
        r = ydzs.compute(ydzs.load(os.path.join(EX, "ydzs_ok")))
        self.assertEqual(r["n_archive"], 300)
        self.assertEqual(len(r["wells"]), 24)
        self.assertEqual([f for f in r["findings"] if f.level == "错误"], [])
        warns = [f for f in r["findings"] if f.level == "警告"]
        self.assertEqual(sorted(f.rule for f in warns), ["M05", "M05"])
        self.assertEqual(sorted(r_["well"] for r_ in PLANTED["ydzs_abnormal_samples"]),
                         sorted(w["well"] for w in r["wells"] if w.get("drop")))

    def test_error_example(self):
        r = ydzs.compute(ydzs.load(os.path.join(EX, "ydzs_errors")))
        errs = [f for f in r["findings"] if f.level == "错误"]
        self.assertEqual(len(PLANTED["ydzs_errors"]), 4)
        for p in PLANTED["ydzs_errors"]:
            self.assertTrue(any(f.rule == p["rule"] and p["id"] in f.where for f in errs), p)
        self.assertEqual(len(errs), 4)
        self.assertEqual(sorted(f.rule for f in r["findings"] if f.level == "警告"), ["M05", "M05"])
        w89 = next(f for f in r["folded"] if f["well"] == "W089")
        self.assertEqual(w89["kwh"], 0.0)                              # 重复填报的电量只算一次
        self.assertEqual(sum(1 for f in r["folded"] if f["well"] == "W150"), 1)

    def test_cli_ydzs_xlsx(self):
        tmp = tempfile.mkdtemp()
        try:
            code, text = run_quiet(["ydzs", os.path.join(EX, "ydzs_errors.xlsx"), "-o", tmp])
            self.assertEqual(code, 1)
            for n in ("以电折水报告初稿.md", "以电折水报告初稿.docx", "单井折算.csv", "乡镇汇总.csv", "超许可清单.csv", "检查清单.csv"):
                self.assertTrue(os.path.exists(os.path.join(tmp, n)), n)
            with zipfile.ZipFile(os.path.join(tmp, "以电折水报告初稿.docx")) as z:
                ET.fromstring(z.read("word/document.xml"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
