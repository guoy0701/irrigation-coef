"""生成合成样例（虚构“示例县”，数据全部随机合成，不对应任何真实灌区）。

  python examples/make_examples.py

写出：
  examples/coef_ok/        灌溉系数 干净样例（CSV 四张表）  + coef_ok.xlsx
  examples/coef_errors/    同一份数据埋 4 处错
  examples/ydzs_ok/        以电折水 干净档案（含 2 眼异常样本井，应被剔除）
  examples/ydzs_errors/    同一份数据档案埋 4 处错        + ydzs_errors.xlsx
  examples/PLANTED.json    埋了哪些错，测试按它核对
"""
import copy
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from irrcoef import coef, ydzs  # noqa: E402
from irrcoef.xlsxio import write_xlsx  # noqa: E402


def heads(cols):
    return [v[0][0] for v in cols.values()]


def write_csvs(d, tables):
    os.makedirs(d, exist_ok=True)
    for name, (head, rows) in tables.items():
        with open(os.path.join(d, name + ".csv"), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)


def write_book(path, tables):
    write_xlsx(path, [(n, [h] + r, None) for n, (h, r) in tables.items()])


# ------------------------------------------------------------ 灌溉系数
# 编号, 名称, 类型, 设计面积, 有效面积, 实灌面积, 水源, 灌溉类型, 目标系数, 非农分水, 弃水, 片区, 作物
DISTRICTS = [
    ("D01", "东淠灌区（示例县段）", "大型", 320000, 300000, 285000, "自流", "", 0.552, 600.0, 150.0, ["上游", "下游"], {"水稻": 0.70, "小麦": 0.53}),
    ("D02", "青龙中型灌区", "中型", 32000, 30000, 28000, "提水", "", 0.561, 20.0, 0.0, [""], {"水稻": 0.75, "小麦": 0.50}),
    ("D03", "白石中型灌区", "中型", 45000, 42000, 39500, "自流", "", 0.548, 35.0, 12.0, [""], {"水稻": 0.72, "小麦": 0.55}),
    ("D04", "红旗中型灌区", "中型", 98000, 90000, 86000, "自流", "", 0.566, 80.0, 25.0, [""], {"水稻": 0.70, "小麦": 0.52}),
    ("D05", "李庄小型灌区", "小型", 3000, 2900, 2800, "提水", "", 0.603, 0.0, 0.0, [""], {"水稻": 0.80, "小麦": 0.45}),
    ("D06", "王圩小型灌区", "小型", 1800, 1750, 1700, "自流", "", 0.611, 0.0, 0.0, [""], {"水稻": 0.78, "小麦": 0.50}),
    ("D07", "塘坊小型灌区", "小型", 900, 880, 860, "提水", "", 0.594, 0.0, 0.0, [""], {"水稻": 0.82, "小麦": 0.40}),
    ("D08", "井灌样点 J1", "纯井", None, 130, 125, "井", "管灌", 0.812, 0.0, 0.0, [""], {"小麦": 1.0, "玉米": 0.80}),
    ("D09", "井灌样点 J2", "纯井", None, 118, 115, "井", "管灌", 0.798, 0.0, 0.0, [""], {"小麦": 1.0, "玉米": 0.75}),
    ("D10", "井灌样点 J3", "纯井", None, 160, 150, "井", "喷灌", 0.853, 0.0, 0.0, [""], {"小麦": 1.0, "玉米": 0.70}),
    ("D11", "井灌样点 J4", "纯井", None, 60, 58, "井", "微灌", 0.902, 0.0, 0.0, [""], {"蔬菜": 1.0}),
    ("D12", "新河中型灌区", "中型", 120000, 110000, 104000, "提水", "", 0.571, 60.0, 0.0, [""], {"水稻": 0.68, "小麦": 0.56}),
]

# 区域汇总：类型, 分档, 灌区数量, 有效灌溉面积_亩, 毛灌溉水量_万m3（大型按样点毛水量自动补）
REGION = [
    ("大型", "", 1, 300000, None),
    ("中型", "一档", 6, 165000, 7600.0),
    ("中型", "二档", 2, 200000, 9300.0),
    ("小型", "", 120, 90000, 3900.0),
    ("纯井", "管灌", 900, 60000, 1050.0),
    ("纯井", "喷灌", 200, 12000, 190.0),
    ("纯井", "微灌", 80, 4000, 52.0),
]


def field_rows(rng, did, zone, crop, method_hint):
    """一个片区一种作物 3 个典型田块的逐次灌水记录。"""
    rows = []
    for k in range(1, 4):
        fid = "%s-%s%s-%d" % (did, zone[:1] if zone else "", crop[:1], k)
        area = round(rng.uniform(2.0, 6.0), 2)
        if crop == "水稻":
            # 泡田 + 7 次补水，水层法
            for n in range(1, 9):
                h1 = 0 if n == 1 else rng.choice([0, 5, 10, 15])
                h2 = (h1 + rng.randint(105, 125)) if n == 1 else (h1 + rng.randint(42, 58))
                rain = rng.choice([0, 0, 0, 8, 12]) if n > 1 else 0
                rows.append([did, zone, crop, fid, area, n, "水层", "", "", "", "", h1, h2 + rain, rain, "", "", "", "", ""])
        elif method_hint == "喷灌":
            for n in range(1, 4 if crop == "小麦" else 3):
                win = round(area * rng.uniform(34, 40), 1)
                rows.append([did, zone, crop, fid, area, n, "喷灌", "", "", "", "", "", "", "", win, "", "", 0.80, 40])
        elif method_hint == "微灌":
            for n in range(1, 9):
                win = round(area * rng.uniform(13, 17), 1)
                rows.append([did, zone, crop, fid, area, n, "滴灌", "", "", "", "", "", "", "", win, "", "", "", 20])
        else:
            times = 2 if crop == "小麦" and method_hint == "地表" else (3 if crop == "小麦" else 2)
            for n in range(1, times + 1):
                th1 = round(rng.uniform(14.0, 16.5), 1)
                th2 = round(th1 + rng.uniform(4.2, 6.0), 1)
                rain = rng.choice([0, 0, 5])
                rows.append([did, zone, crop, fid, area, n, "土壤", 0.6 if n == 1 else 0.8, 1.38, th1, th2, "", "", rain,
                             "", "", "", "", ""])
    return rows


def build_coef():
    rng = random.Random(20261204)
    drows, frows, crows = [], [], []
    for (did, name, kind, design, eff, irr, src, wt, eta, nonag, spill, zones, crops) in DISTRICTS:
        hint = wt if kind == "纯井" and wt in ("喷灌", "微灌") else ("地表" if kind != "纯井" else "井")
        for z in zones:
            zshare = 1.0 / len(zones)
            for crop, ratio in crops.items():
                frows += field_rows(rng, did, z, crop, hint)
                crows.append([did, z, crop, round(irr * ratio * zshare), ""])
        drows.append([did, name, kind, design or "", eff, irr, src, wt, None, "", nonag or "", spill or "", "", "", eta])
    # 算各灌区净水量，按目标系数反推引水量
    data = {"districts": [], "fields": [], "crops": [], "region": []}
    tmp = os.path.join(HERE, "_tmp_coef")
    tables = coef_tables(drows, frows, crows, [])
    write_csvs(tmp, tables)
    d0 = coef.load(tmp)
    seasons = coef.field_season(d0["fields"], [])
    for r in drows:
        did = r[0]
        net = 0.0
        for c in crows:
            if c[0] == did:
                net += seasons[(did, c[1], c[2])]["w"] * c[3]
        net /= 10000.0
        eta = r[-1]
        gross = net / eta
        if did == "D08":   # 这个井灌样点没装水表，用以电折水：用电量 × 系数
            mu = 2.85
            r[12] = round(gross * 10000 / mu, 0)
            r[13] = mu
            r[8] = ""
        else:
            r[8] = round(gross + (r[10] or 0) + (r[11] or 0), 2)
        r[-1] = round(eta - 0.004 if did != "D10" else eta + 0.006, 3)   # 上年系数：与今年差几千分之一
        data  # noqa
    big_gross = next(r[8] for r in drows if r[0] == "D01") - 750.0
    region = []
    for (k, sub, n, eff, g) in REGION:
        region.append([k, sub, n, eff, round(big_gross + 0.5, 2) if g is None else g, ""])
    tables = coef_tables(drows, frows, crows, region)
    write_csvs(tmp, tables)
    res = coef.compute(coef.load(tmp))
    # 上年分类、区域系数：比今年低千分之三到五
    for r in region:
        cl = res["classes"].get(r[0])
        if r[0] in ("大型", "小型"):
            r[5] = round(cl["eta"] - 0.004, 4)
    region.append(["区域", "", "", "", "", round(res["eta_region"] - 0.005, 4)])
    tables = coef_tables(drows, frows, crows, region)
    for n in os.listdir(tmp):
        os.remove(os.path.join(tmp, n))
    os.rmdir(tmp)
    return tables


def coef_tables(drows, frows, crows, region):
    return {
        "样点灌区": (heads(coef.DISTRICT_COLS), [list(r) for r in drows]),
        "典型田块": (heads(coef.FIELD_COLS), [list(r) for r in frows]),
        "作物面积": (heads(coef.CROP_COLS), [list(r) for r in crows]),
        "区域汇总": (heads(coef.REGION_COLS), [list(r) for r in region]),
    }


def plant_coef(tables):
    t = copy.deepcopy(tables)
    planted = []
    ds = t["样点灌区"][1]
    # 1 王圩小型灌区引水量少录一位（79.x -> 7.9x）：净大于毛
    d06 = next(r for r in ds if r[0] == "D06")
    d06[8] = round(d06[8] / 10, 2)
    planted.append({"id": "D06", "rule": "G03", "what": "引水总量少录一位，净大于毛"})
    # 2 青龙中型灌区设计面积少打一个 0：类型与面积不符
    d02 = next(r for r in ds if r[0] == "D02")
    d02[3] = 3200
    planted.append({"id": "D02", "rule": "C01", "what": "设计灌溉面积 32000 写成 3200，填中型但面积属小型"})
    # 3 井灌样点 J2 小麦面积 115 写成 15：面积对不上
    cr = t["作物面积"][1]
    row = next(r for r in cr if r[0] == "D09" and r[2] == "小麦")
    row[3] = 15
    planted.append({"id": "D09", "rule": "A02", "what": "小麦实灌面积 115 写成 15，作物面积合计比实灌面积少"})
    # 4 红旗中型灌区一块小麦田灌前灌后含水量填反
    fr = t["典型田块"][1]
    row = next(r for r in fr if r[0] == "D04" and r[2] == "小麦")
    row[9], row[10] = row[10], row[9]
    planted.append({"id": "D04", "rule": "F01", "what": "小麦典型田块 %s 第 %s 次灌前、灌后含水量填反" % (row[3], row[5])})
    return t, planted


# ------------------------------------------------------------ 以电折水
UNITS = [("U1", "山前冲洪积扇浅层", 3.40, ["城关镇", "东岗乡"]),
         ("U2", "冲积平原浅层", 2.85, ["西湖镇", "南庄乡"]),
         ("U3", "冲积平原深层", 2.40, ["北塘镇", "新集乡"])]
OFFSETS = [-0.15, -0.10, -0.06, -0.02, 0.02, 0.06, 0.10, 0.14]


def build_ydzs():
    rng = random.Random(4096)
    arch = []
    n = 0
    for code, uname, mu, towns in UNITS:
        for town in towns:
            for i in range(50):
                n += 1
                area = rng.randint(60, 220)
                per_mu = min(max(rng.gauss(150, 22), 90), 215)
                if n in (12, 133, 260):
                    per_mu = 262            # 3 眼井真的超许可（230 m³/亩），用来演示超许可清单
                water = area * per_mu
                kw = next(k for k in (7.5, 11.0, 15.0, 18.5, 22.0) if water / (k * mu) <= 1800)
                kwh = round(water / mu)
                permit = round(area * 230, -1)
                arch.append(["W%03d" % n, "33%08d" % (10000000 + n * 37), town, uname, kw, kwh, area, permit, 200])
    # 24 眼样本井：每单元 8 眼，取档案里的井
    tests = []
    for ui, (code, uname, mu, towns) in enumerate(UNITS):
        unit_wells = [a for a in arch if a[3] == uname]
        picks = unit_wells[3::12][:8]
        for j, a in enumerate(picks):
            m = mu + OFFSETS[j]
            if code == "U1" and j == 7:
                m = 5.30          # 异常样本井 1：水表读数被放大
            if code == "U3" and j == 0:
                m = 1.35          # 异常样本井 2：电表还带着别的负荷
            for k in range(2 if j % 3 == 0 else 1):
                e = round(a[4] * rng.uniform(0.6, 0.9), 2)
                q = round(e * m, 2)
                tests.append([a[0], uname, a[2], a[4], rng.choice([60, 80, 120, 150]), "潜水泵", rng.choice([30, 40, 45, 60]), q, e])
    prev = [["山前冲洪积扇浅层", 3.35], ["冲积平原浅层", 2.80], ["冲积平原深层", 2.45], ["全县", 2.85]]
    return {"样本井": (heads(ydzs.TEST_COLS), [t[:4] + [t[4], t[5], t[6], t[7], t[8]] for t in tests]),
            "机井档案": (heads(ydzs.ARCHIVE_COLS), arch),
            "上年系数": (heads(ydzs.PREV_COLS), prev)}


def plant_ydzs(tables):
    t = copy.deepcopy(tables)
    arch = t["机井档案"][1]
    planted = []
    w = next(a for a in arch if a[0] == "W037")
    w[3] = ""
    planted.append({"id": "W037", "rule": "K01", "what": "档案缺水文地质单元"})
    w88 = next(a for a in arch if a[0] == "W088")
    w89 = next(a for a in arch if a[0] == "W089")
    w89[1] = w88[1]
    w89[5] = w88[5]
    planted.append({"id": w88[1], "rule": "K05", "what": "W088、W089 共用一个电表，各自填了同样的电量"})
    w150 = next(a for a in arch if a[0] == "W150")
    arch.insert(arch.index(w150) + 1, list(w150))
    planted.append({"id": "W150", "rule": "K03", "what": "同一条记录录了两遍"})
    w222 = next(a for a in arch if a[0] == "W222")
    w222[4] = 15.0
    w222[5] = 98000
    planted.append({"id": "W222", "rule": "K07", "what": "年用电量 98000 kWh（15 kW 泵要开 6533 小时）"})
    return t, planted


def main():
    ct = build_coef()
    write_csvs(os.path.join(HERE, "coef_ok"), ct)
    write_book(os.path.join(HERE, "coef_ok.xlsx"), ct)
    ce, p1 = plant_coef(ct)
    write_csvs(os.path.join(HERE, "coef_errors"), ce)
    yt = build_ydzs()
    write_csvs(os.path.join(HERE, "ydzs_ok"), yt)
    ye, p2 = plant_ydzs(yt)
    write_csvs(os.path.join(HERE, "ydzs_errors"), ye)
    write_book(os.path.join(HERE, "ydzs_errors.xlsx"), ye)
    abn = [{"well": r[0], "rule": "M05"} for r in yt["样本井"][1] if abs(r[7] / r[8] - 5.30) < 0.01 or abs(r[7] / r[8] - 1.35) < 0.01]
    seen = []
    for a in abn:
        if a not in seen:
            seen.append(a)
    with open(os.path.join(HERE, "PLANTED.json"), "w", encoding="utf-8") as f:
        json.dump({"coef_errors": p1, "ydzs_errors": p2, "ydzs_abnormal_samples": seen}, f, ensure_ascii=False, indent=1)
    print("样例已写出：coef_ok / coef_errors / ydzs_ok / ydzs_errors，埋错清单 PLANTED.json")


if __name__ == "__main__":
    main()
