"""灌溉水有效利用系数：样点灌区首尾法 + 区域加权（SL/T 699—2025）。

单位约定：面积一律用亩（1 hm² = 15 亩），水量用 万m³（田块水量用 m³），
单位面积净灌溉水量输出 m³/亩。条文编号写在每个函数的说明里。
"""
from collections import OrderedDict, defaultdict
from statistics import mean

from .tables import Finding, load_sheet

MU_PER_HM2 = 15.0

KINDS = ["大型", "中型", "小型", "纯井"]
MID_TIERS = ["一档", "二档", "三档"]          # <5 万亩、5～15 万亩、≥15 万亩（9.2.2-2）
WELL_TYPES = ["土渠", "防渗", "管灌", "喷灌", "微灌"]  # 9.2.2-4、9.3.4
TIER_LABEL = {"一档": "中型一档（<5 万亩）", "二档": "中型二档（5～15 万亩）", "三档": "中型三档（≥15 万亩）"}
WELL_LABEL = {"土渠": "土质渠道输水地面灌", "防渗": "防渗渠道输水地面灌", "管灌": "管道输水地面灌",
              "喷灌": "喷灌", "微灌": "微灌"}

DISTRICT_COLS = OrderedDict([
    ("id", (["编号", "灌区编号", "样点编号"], "s")),
    ("name", (["名称", "灌区名称", "样点名称"], "s")),
    ("kind", (["类型", "规模类型", "灌区类型"], "s")),
    ("design_area", (["设计灌溉面积_亩", "设计灌溉面积(亩)", "设计面积_亩"], "n")),
    ("eff_area", (["有效灌溉面积_亩", "有效灌溉面积(亩)"], "n")),
    ("irr_area", (["实灌面积_亩", "实际灌溉面积_亩", "实灌面积(亩)", "耕地实灌面积_亩"], "n")),
    ("source", (["水源", "水源类型"], "s")),
    ("well_type", (["灌溉类型", "纯井灌溉类型"], "s")),
    ("intake", (["引水总量_万m3", "渠首引水量_万m3", "引(提)水总量_万m3", "井口出水量_万m3"], "n")),
    ("other", (["其他水源_万m3", "其他水源水量_万m3"], "n")),
    ("nonag", (["非农分水_万m3", "非农业分水量_万m3"], "n")),
    ("spill", (["弃水_万m3", "弃水量_万m3"], "n")),
    ("kwh", (["用电量_kWh", "年用电量_kWh"], "n")),
    ("mu", (["折水系数", "以电折水系数", "折水系数_m3每kWh"], "n")),
    ("prev", (["上年系数", "上年灌溉水有效利用系数"], "n")),
])

FIELD_COLS = OrderedDict([
    ("did", (["灌区编号", "样点编号", "编号"], "s")),
    ("zone", (["片区"], "s")),
    ("crop", (["作物"], "s")),
    ("fid", (["田块编号", "典型田块编号", "田块"], "s")),
    ("farea", (["田块面积_亩", "典型田块面积_亩"], "n")),
    ("n", (["灌次", "灌水次序"], "s")),
    ("method", (["测法", "测定方法"], "s")),
    ("H", (["计划湿润层_m", "计划湿润层深度_m"], "n")),
    ("bd", (["容重", "土壤容重_g每cm3", "容重_g/cm3"], "n")),
    ("th1", (["灌前含水量_%", "灌前含水量"], "n")),
    ("th2", (["灌后含水量_%", "灌后含水量"], "n")),
    ("h1", (["灌前水深_mm"], "n")),
    ("h2", (["灌后水深_mm"], "n")),
    ("rain", (["期间有效降水_mm", "有效降水_mm", "期间降水_mm"], "n")),
    ("win", (["进水量_m3", "田块进水量_m3"], "n")),
    ("wout", (["排水量_m3", "田块排水量_m3"], "n")),
    ("k", (["折减系数k", "田间水利用折减系数", "k"], "n")),
    ("eta_s", (["喷洒水利用系数"], "n")),
    ("quota", (["灌水定额_m3每亩", "灌水定额_m3/亩"], "n")),
])

CROP_COLS = OrderedDict([
    ("did", (["灌区编号", "样点编号", "编号"], "s")),
    ("zone", (["片区"], "s")),
    ("crop", (["作物"], "s")),
    ("area", (["实灌面积_亩", "作物实灌面积_亩", "灌溉面积_亩"], "n")),
    ("quota", (["净定额_m3每亩", "调查净定额_m3每亩", "净灌溉定额_m3每亩"], "n")),
])

REGION_COLS = OrderedDict([
    ("kind", (["类型"], "s")),
    ("sub", (["分档", "分档/灌溉类型", "灌溉类型", "档次"], "s")),
    ("count", (["灌区数量", "数量"], "n")),
    ("eff_area", (["有效灌溉面积_亩"], "n")),
    ("gross", (["毛灌溉水量_万m3", "年毛灌溉水量_万m3"], "n")),
    ("prev", (["上年系数"], "n")),
])

DEFAULTS = {
    "sample_change": 0.03,   # 样点系数和上年比，绝对变幅超过它就警告
    "class_change": 0.02,    # 分类系数
    "region_change": 0.01,   # 区域系数
    "area_tol": 0.05,        # 作物面积合计比实灌面积少 5% 以上算对不上
    "multi_crop_max": 2.0,   # 复种指数上限
    "eta_low": 0.35,
    "eta_high_surface": 0.85,
    "eta_high_well": 0.95,
    "min_fields": 3,         # 5.2.3、5.2.4、5.2.5
    "weight": "gross",       # gross＝毛灌溉水量（标准口径）；area＝有效灌溉面积（仅作对比）
}


def norm_kind(s):
    s = (s or "").strip()
    for k in KINDS:
        if s.startswith(k):
            return k
    if "井" in s:
        return "纯井"
    return s


def norm_tier(s):
    s = (s or "").strip()
    for t in MID_TIERS:
        if t in s:
            return t
    if s.startswith("<5") or s.startswith("＜5") or s == "1":
        return "一档"
    if s.startswith("5") or s == "2":
        return "二档"
    if s.startswith("≥15") or s.startswith(">=15") or s == "3":
        return "三档"
    return s


def norm_well(s):
    s = (s or "").strip()
    rules = ((("防渗",), "防渗"), (("土",), "土渠"), (("微", "滴"), "微灌"), (("管",), "管灌"), (("喷",), "喷灌"))
    for keys, t in rules:
        if any(k in s for k in keys):
            return t
    return s


def tier_of_area(a):
    if a is None:
        return ""
    if a < 50000:
        return "一档"
    if a < 150000:
        return "二档"
    return "三档"


def kind_of_area(a):
    """按设计灌溉面积判规模（条文说明 5.2.3、5.2.4）：≥30 万亩大型，1～30 万亩中型，<1 万亩小型。"""
    if a is None:
        return ""
    if a >= 300000:
        return "大型"
    if a >= 10000:
        return "中型"
    return "小型"


def load(src):
    ds, u1 = load_sheet(src, ["样点灌区", "灌区"], DISTRICT_COLS)
    fs, u2 = load_sheet(src, ["典型田块", "田块"], FIELD_COLS)
    cs, u3 = load_sheet(src, ["作物面积", "种植结构"], CROP_COLS)
    rs, u4 = load_sheet(src, ["区域汇总", "区域"], REGION_COLS)
    for d in ds:
        d["kind"] = norm_kind(d["kind"])
        d["well_type"] = norm_well(d["well_type"]) if d["kind"] == "纯井" else d["well_type"]
    for r in rs:
        r["kind"] = norm_kind(r["kind"]) if r["kind"] not in ("全县", "区域", "合计") else "区域"
        if r["kind"] == "中型":
            r["sub"] = norm_tier(r["sub"])
        elif r["kind"] == "纯井":
            r["sub"] = norm_well(r["sub"])
    unknown = {"样点灌区": u1, "典型田块": u2, "作物面积": u3, "区域汇总": u4}
    return {"districts": ds, "fields": fs, "crops": cs, "region": rs,
            "unknown": {k: v for k, v in unknown.items() if v}}


# ------------------------------------------------------------ 田块
def field_event_w(f, out):
    """典型田块某次灌水的单位面积净灌溉水量 w典净i（m³/亩）。

    土壤：5.3.1  w = 10²·γ·γ水·H·(θ2−θ1) m³/hm²，再扣有效降水（5.4.5）；
    水层：5.3.2/5.3.3  w = 10·(h2−降水−h1) m³/hm²；
    进水：5.3.6-1  w' = (W进−W排)·k / A；喷灌：5.3.6-2  w' = W进·η喷洒 / A；滴灌：5.3.6-3  w' = W进 / A；
    w' 与灌水定额比较取小（5.3.6-4）。返回 None 表示数据不全或不合理（已记入 out）。
    """
    m = (f["method"] or "").strip()
    where = "田块 %s/%s/%s 第%s次（表行%d）" % (f["did"], f["crop"], f["fid"], f["n"] or "?", f["_row"])
    rain = f["rain"] or 0.0
    if m.startswith("土"):
        if None in (f["H"], f["bd"], f["th1"], f["th2"]):
            out.append(Finding("错误", "F04", where, "土壤含水量法缺计划湿润层、容重或灌前/灌后含水量"))
            return None
        if f["th2"] <= f["th1"]:
            out.append(Finding("错误", "F01", where, "灌后含水量 %.1f%% 不大于灌前 %.1f%%，可能前后填反（5.3.1）"
                               % (f["th2"], f["th1"])))
            return None
        w = 100.0 * f["bd"] * 1.0 * f["H"] * (f["th2"] - f["th1"]) - 10.0 * rain
        w /= MU_PER_HM2
    elif m.startswith("水"):
        if None in (f["h1"], f["h2"]):
            out.append(Finding("错误", "F04", where, "水层法缺灌前/灌后田面水深"))
            return None
        dh = f["h2"] - rain - f["h1"]
        if dh <= 0:
            out.append(Finding("错误", "F01", where, "灌后水深扣除降水后 %.0f mm 不大于灌前 %.0f mm（5.3.2、5.3.3）"
                               % (f["h2"] - rain, f["h1"])))
            return None
        w = 10.0 * dh / MU_PER_HM2
    elif m.startswith(("进", "喷", "滴", "微")):
        if f["win"] is None or not f["farea"]:
            out.append(Finding("错误", "F04", where, "进水量法缺进水量或田块面积"))
            return None
        if m.startswith("进"):
            k = f["k"] if f["k"] is not None else 0.90
            w = ((f["win"] - (f["wout"] or 0.0)) * k) / f["farea"]
        elif m.startswith("喷"):
            if f["eta_s"] is None:
                out.append(Finding("错误", "F04", where, "喷灌缺喷洒水利用系数（5.3.6-2）"))
                return None
            w = f["win"] * f["eta_s"] / f["farea"]
        else:
            w = f["win"] / f["farea"]
        if w <= 0:
            out.append(Finding("错误", "F01", where, "排水量不小于进水量，净水量不为正"))
            return None
        if f["quota"] is not None and w > f["quota"]:
            out.append(Finding("提示", "F03", where, "实测 %.1f m³/亩 大于灌水定额 %.1f，按 5.3.6-4 取定额"
                               % (w, f["quota"])))
            w = f["quota"]
    else:
        out.append(Finding("错误", "F04", where, "测法“%s”不认识，应为 土壤/水层/进水/喷灌/滴灌" % m))
        return None
    if w <= 0:
        out.append(Finding("错误", "F01", where, "扣除有效降水后净水量不为正"))
        return None
    return w


def field_season(fields, out):
    """5.3.7 田块全年（时段）净水量 = Σ 各次；5.4.1 同片区同作物取典型田块算术平均。

    返回 {(灌区, 片区, 作物): {"w": m³/亩, "n_fields": 数, "bad": 有错吗}}
    """
    per_field = defaultdict(lambda: {"w": 0.0, "bad": False})
    for f in fields:
        w = field_event_w(f, out)
        key = (f["did"], f["zone"], f["crop"], f["fid"])
        if w is None:
            per_field[key]["bad"] = True
        else:
            per_field[key]["w"] += w
    groups = defaultdict(list)
    for (did, zone, crop, fid), v in per_field.items():
        groups[(did, zone, crop)].append(v)
    res = {}
    for k, vs in groups.items():
        good = [v["w"] for v in vs if not v["bad"]]
        res[k] = {"w": mean(good) if good else None, "n_fields": len(vs),
                  "bad": any(v["bad"] for v in vs)}
    return res


# ------------------------------------------------------------ 样点灌区
def gross_of(d):
    """第 4 章：毛灌溉水量 = 引水总量 + 其他水源 − 非农分水 − 弃水（4.0.2～4.0.4）。

    纯井灌区没填出水量、但填了用电量和折水系数时，按以电折水 V = E·μ 折算（8.2.11）。
    """
    if d["intake"] is None and d["kwh"] is not None and d["mu"] is not None:
        return d["kwh"] * d["mu"] / 10000.0, "以电折水"
    if d["intake"] is None:
        return None, ""
    return d["intake"] + (d["other"] or 0) - (d["nonag"] or 0) - (d["spill"] or 0), "计量"


def compute(data, opts=None):
    o = dict(DEFAULTS)
    o.update(opts or {})
    out = []
    ds, crops, region = data["districts"], data["crops"], data["region"]
    seasons = field_season(data["fields"], out)
    by_did = OrderedDict()
    seen = set()
    for d in ds:
        if d["id"] in seen:
            out.append(Finding("错误", "D01", "样点 %s（表行%d）" % (d["id"], d["_row"]), "编号重复"))
            continue
        seen.add(d["id"])
        by_did[d["id"]] = d
    crops_by = defaultdict(list)
    for c in crops:
        crops_by[c["did"]].append(c)
        if c["did"] not in by_did:
            out.append(Finding("警告", "A05", "作物面积表行%d" % c["_row"], "灌区编号 %s 不在样点灌区表里" % c["did"]))
    for (did, zone, crop), v in seasons.items():
        if did not in by_did:
            out.append(Finding("警告", "F05", "典型田块 %s/%s" % (did, crop), "灌区编号不在样点灌区表里"))
        elif not any(c["zone"] == zone and c["crop"] == crop for c in crops_by[did]):
            out.append(Finding("警告", "F05", "典型田块 %s/%s/%s" % (did, zone or "-", crop),
                               "作物面积表里没有这个片区和作物，测了也算不进净水量"))

    samples = []
    for did, d in by_did.items():
        where = "样点 %s %s" % (did, d["name"])
        bad = False
        s = {"id": did, "name": d["name"], "kind": d["kind"], "source": d["source"],
             "design_area": d["design_area"], "eff_area": d["eff_area"], "irr_area": d["irr_area"],
             "well_type": d["well_type"], "prev": d["prev"], "sub": ""}
        # 规模类型
        if d["kind"] not in KINDS:
            out.append(Finding("错误", "C01", where, "类型“%s”不认识，应为 大型/中型/小型/纯井" % d["kind"]))
            bad = True
        elif d["kind"] == "纯井":
            if d["well_type"] not in WELL_TYPES:
                out.append(Finding("错误", "C02", where, "纯井灌区要填灌溉类型（土渠/防渗/管灌/喷灌/微灌，9.2.2-4）"))
                bad = True
            s["sub"] = d["well_type"]
        else:
            k2 = kind_of_area(d["design_area"])
            if not k2:
                out.append(Finding("错误", "C01", where, "缺设计灌溉面积，判不了规模和中型分档"))
                bad = True
            elif k2 != d["kind"]:
                out.append(Finding("错误", "C01", where, "填的是%s，但设计灌溉面积 %.0f 亩按条文说明 5.2.3 属于%s"
                                   % (d["kind"], d["design_area"], k2)))
                bad = True
            if d["kind"] == "中型":
                s["sub"] = tier_of_area(d["design_area"])
        # 面积
        if d["eff_area"] and d["design_area"] and d["kind"] != "纯井" and d["eff_area"] > d["design_area"] * 1.001:
            out.append(Finding("警告", "C03", where, "有效灌溉面积 %.0f 亩大于设计灌溉面积 %.0f 亩"
                               % (d["eff_area"], d["design_area"])))
        if d["irr_area"] and d["eff_area"] and d["irr_area"] > d["eff_area"] * 1.001:
            out.append(Finding("错误", "A01", where, "实灌面积 %.0f 亩大于有效灌溉面积 %.0f 亩"
                               % (d["irr_area"], d["eff_area"])))
            bad = True
        # 毛灌溉水量
        g, gsrc = gross_of(d)
        s["gross"], s["gross_src"] = g, gsrc
        if g is None or g <= 0:
            out.append(Finding("错误", "G01", where, "毛灌溉水量缺失或扣除非农分水、弃水后不为正（第 4 章）"))
            bad = True
        # 净灌溉水量 5.4.2/5.4.3/5.4.4
        net_m3, area_sum, detail = 0.0, 0.0, []
        cl = crops_by.get(did, [])
        if not cl:
            out.append(Finding("错误", "A04", where, "作物面积表里没有这个灌区"))
            bad = True
        for c in cl:
            a = c["area"] or 0.0
            is_wash = "淋洗" in (c["crop"] or "")
            if not is_wash:
                area_sum += a
            sv = seasons.get((did, c["zone"], c["crop"]))
            if is_wash:
                if c["quota"] is None:
                    out.append(Finding("错误", "A04", where, "淋洗盐碱行缺冲洗净定额（5.4.4）"))
                    bad = True
                    continue
                w, how = c["quota"], "冲洗净定额（5.4.4）"
            elif sv and sv["w"] is not None and not sv["bad"]:
                w, how = sv["w"], "典型田块实测 %d 块（5.4.1）" % sv["n_fields"]
                if sv["n_fields"] < o["min_fields"]:
                    out.append(Finding("警告", "F02", where, "%s%s 只有 %d 个典型田块，条文要求每种作物至少 %d 个（5.2.3～5.2.5）"
                                       % (c["zone"] + "片区" if c["zone"] else "", c["crop"], sv["n_fields"], o["min_fields"])))
            elif sv and sv["bad"]:
                bad = True
                continue
            elif c["quota"] is not None:
                w, how = c["quota"], "调查分析净定额（5.2.2）"
                out.append(Finding("提示", "A06", where, "%s 没有典型田块，按调查净定额 %.1f m³/亩 计" % (c["crop"], w)))
            else:
                out.append(Finding("错误", "A04", where, "%s 既没有典型田块实测，也没有调查净定额，算不出净水量" % c["crop"]))
                bad = True
                continue
            net_m3 += w * a
            detail.append({"zone": c["zone"], "crop": c["crop"], "area": a, "w": w, "how": how, "net": w * a / 10000.0})
        s["crop_area"], s["detail"] = area_sum, detail
        if d["irr_area"] and cl:
            if area_sum < d["irr_area"] * (1 - o["area_tol"]):
                out.append(Finding("错误", "A02", where, "作物实灌面积合计 %.0f 亩比实灌面积 %.0f 亩少 %.0f%%，面积对不上（漏填作物？）"
                                   % (area_sum, d["irr_area"], 100 * (1 - area_sum / d["irr_area"]))))
                bad = True
            elif area_sum > d["irr_area"] * o["multi_crop_max"]:
                out.append(Finding("错误", "A03", where, "作物实灌面积合计 %.0f 亩是实灌面积的 %.2f 倍，超过复种上限 %.1f"
                                   % (area_sum, area_sum / d["irr_area"], o["multi_crop_max"])))
                bad = True
        s["net"] = net_m3 / 10000.0
        s["eta"] = None
        if g and g > 0 and not bad:
            eta = s["net"] / g
            s["eta"] = eta
            hi = o["eta_high_well"] if d["kind"] == "纯井" else o["eta_high_surface"]
            if eta > 1:
                out.append(Finding("错误", "G03", where, "净灌溉水量 %.2f 万m³ 大于毛灌溉水量 %.2f 万m³（系数 %.3f），常见原因是毛水量少录或单位错"
                                   % (s["net"], g, eta)))
                bad = True
            elif eta > hi:
                out.append(Finding("警告", "G04", where, "系数 %.3f 偏高（>%.2f），核对毛水量是否少录" % (eta, hi)))
            elif eta < o["eta_low"]:
                out.append(Finding("警告", "G04", where, "系数 %.3f 偏低（<%.2f），核对是否多计了非灌溉水量" % (eta, o["eta_low"])))
            if not bad and d["prev"] is not None and abs(eta - d["prev"]) > o["sample_change"]:
                out.append(Finding("警告", "Y01", where, "系数 %.4f 比上年 %.4f 变了 %+.4f，超过 ±%.2f，要写清原因（节水改造、种植结构、来水）"
                                   % (eta, d["prev"], eta - d["prev"], o["sample_change"])))
        elif g and g > 0 and bad:
            s["eta_raw"] = s["net"] / g if g else None
            if s["net"] > g:
                out.append(Finding("错误", "G03", where, "净灌溉水量 %.2f 万m³ 大于毛灌溉水量 %.2f 万m³" % (s["net"], g)))
        s["bad"] = bad
        samples.append(s)

    res = aggregate(samples, region, o, out)
    res["samples"] = samples
    res["findings"] = out
    res["opts"] = o
    return res


# ------------------------------------------------------------ 区域
def _rw(r, o):
    return r["gross"] if o["weight"] == "gross" else r["eff_area"]


def aggregate(samples, region, o, out):
    ok = [s for s in samples if not s["bad"] and s["eta"] is not None]
    wkey = "gross" if o["weight"] == "gross" else "eff_area"
    reg = defaultdict(dict)     # kind -> sub -> row
    prev_region = None
    for r in region:
        if r["kind"] == "区域":
            prev_region = r["prev"]
            continue
        reg[r["kind"]][r["sub"] or ""] = r
    classes = OrderedDict()

    def wsum(kind):
        rows = reg.get(kind, {})
        vals = [_rw(r, o) for r in rows.values() if _rw(r, o) is not None]
        return sum(vals) if vals else None

    # 大型 9.3.1：样点毛水量加权
    big = [s for s in ok if s["kind"] == "大型"]
    if big:
        W = sum(s[wkey] or 0 for s in big)
        eta = sum(s["eta"] * (s[wkey] or 0) for s in big) / W if W else None
        classes["大型"] = {"eta": eta, "n": len(big), "how": "样点按%s加权（9.3.1）" % ("毛灌溉水量" if wkey == "gross" else "有效灌溉面积"),
                         "subs": []}
    # 中型 9.3.2：各档算术平均，再按各档区域毛水量加权
    mids = [s for s in ok if s["kind"] == "中型"]
    if mids:
        subs, num, den = [], 0.0, 0.0
        for t in MID_TIERS:
            ss = [s for s in mids if s["sub"] == t]
            row = reg.get("中型", {}).get(t)
            W = _rw(row, o) if row else None
            e = mean(s["eta"] for s in ss) if ss else None
            subs.append({"sub": t, "label": TIER_LABEL[t], "n": len(ss), "eta": e, "W": W})
            if e is not None and W is None:
                out.append(Finding("错误", "R01", "区域汇总 中型%s" % t, "有样点但区域汇总没填该档%s，没法加权（9.1.3、9.3.2）"
                                   % ("毛灌溉水量" if wkey == "gross" else "有效灌溉面积")))
            elif e is None and W:
                out.append(Finding("警告", "R03", "区域汇总 中型%s" % t, "区域有该档灌区但没有（合格的）样点，该档不参与加权，结果会偏"))
            elif e is not None:
                num += e * W
                den += W
        classes["中型"] = {"eta": num / den if den else None, "n": len(mids), "subs": subs,
                         "how": "各档算术平均，再按各档区域%s加权（9.3.2）" % ("毛灌溉水量" if wkey == "gross" else "有效灌溉面积")}
    small = [s for s in ok if s["kind"] == "小型"]
    if small:
        classes["小型"] = {"eta": mean(s["eta"] for s in small), "n": len(small), "subs": [], "how": "样点算术平均（9.3.3）"}
    wells = [s for s in ok if s["kind"] == "纯井"]
    if wells:
        subs, num, den = [], 0.0, 0.0
        for t in WELL_TYPES:
            ss = [s for s in wells if s["sub"] == t]
            row = reg.get("纯井", {}).get(t)
            W = _rw(row, o) if row else None
            e = mean(s["eta"] for s in ss) if ss else None
            subs.append({"sub": t, "label": WELL_LABEL[t], "n": len(ss), "eta": e, "W": W})
            if e is not None and W is None:
                out.append(Finding("错误", "R01", "区域汇总 纯井%s" % t, "有样点但区域汇总没填该灌溉类型水量，没法加权（9.3.4）"))
            elif e is None and W:
                out.append(Finding("警告", "R03", "区域汇总 纯井%s" % t, "区域有该类型纯井灌区但没有（合格的）样点，不参与加权"))
            elif e is not None:
                num += e * W
                den += W
        classes["纯井"] = {"eta": num / den if den else None, "n": len(wells), "subs": subs,
                         "how": "各灌溉类型算术平均，再按区域%s加权（9.3.4）" % ("毛灌溉水量" if wkey == "gross" else "有效灌溉面积")}

    # 9.3.5 区域
    num = den = 0.0
    weights = OrderedDict()
    for k in KINDS:
        W = wsum(k)
        c = classes.get(k)
        weights[k] = W
        if c is not None:
            c["W"] = W
        if c and c["eta"] is not None and W:
            num += c["eta"] * W
            den += W
        elif c and c["eta"] is not None and not W:
            out.append(Finding("错误", "R01", "区域汇总 %s" % k, "有样点但区域汇总没有%s的水量，没法加权（9.3.5）" % k))
        elif W and not c:
            out.append(Finding("警告", "R03", "区域汇总 %s" % k, "区域有%s灌区（%.2f）但没有合格样点，不参与区域加权" % (k, W)))
        # 样点毛水量不能超过同类区域总量（9.1.3）
        if wkey == "gross" and W:
            sg = sum(s["gross"] or 0 for s in samples if s["kind"] == k and s["gross"])
            if sg > W * 1.0001:
                out.append(Finding("错误", "R02", "区域汇总 %s" % k, "样点毛水量合计 %.2f 万m³ 大于区域%s灌区毛水量总和 %.2f 万m³"
                                   % (sg, k, W)))
        for t, r in reg.get(k, {}).items():
            if r.get("prev") is not None and c:
                e = c["eta"] if not t else next((x["eta"] for x in c["subs"] if x["sub"] == t), None)
                if e is not None and abs(e - r["prev"]) > o["class_change"]:
                    out.append(Finding("警告", "Y03", "%s%s" % (k, t), "系数 %.4f 比上年 %.4f 变了 %+.4f，超过 ±%.2f"
                                       % (e, r["prev"], e - r["prev"], o["class_change"])))
    eta_region = num / den if den else None
    if eta_region is not None and prev_region is not None and abs(eta_region - prev_region) > o["region_change"]:
        out.append(Finding("警告", "Y02", "区域", "区域系数 %.4f 比上年 %.4f 变了 %+.4f，超过 ±%.2f；省里复核最常追问这一条"
                           % (eta_region, prev_region, eta_region - prev_region, o["region_change"])))
    sample_rules(samples, reg, out)
    region_rows = [(r["kind"], r["sub"] or "", r["count"], r["eff_area"], r["gross"]) for r in region if r["kind"] != "区域"]
    return {"classes": classes, "eta_region": eta_region, "prev_region": prev_region, "weights": weights,
            "region_rows": region_rows}


def sample_rules(samples, reg, out):
    """9.2.2 样点数量和代表性。县级样点多由省级方案分配，只给提示。"""
    def cnt(kind, sub=None):
        return [s for s in samples if s["kind"] == kind and (sub is None or s["sub"] == sub)]
    big_n = sum((r["count"] or 0) for r in reg.get("大型", {}).values())
    if big_n and len(cnt("大型")) < big_n:
        out.append(Finding("提示", "S01", "大型", "区域有 %d 个大型灌区，样点只有 %d 个；9.2.2-1 要求大型灌区全部纳入"
                           % (big_n, len(cnt("大型")))))
    for t in MID_TIERS:
        r = reg.get("中型", {}).get(t)
        ss = cnt("中型", t)
        if not r or not r.get("count"):
            continue
        if len(ss) < 0.05 * r["count"]:
            out.append(Finding("提示", "S01", "中型%s" % t, "样点 %d 个，少于该档灌区数 %d 的 5%%（9.2.2-2）" % (len(ss), r["count"])))
        if r.get("eff_area") and sum(s["eff_area"] or 0 for s in ss) < 0.10 * r["eff_area"]:
            out.append(Finding("提示", "S01", "中型%s" % t, "样点有效灌溉面积不足该档的 10%（9.2.2-2）"))
        srcs = {("提水" if "提" in (s["source"] or "") else "自流") for s in ss}
        if r["count"] >= 2 and ss and len(srcs) < 2:
            out.append(Finding("提示", "S02", "中型%s" % t, "样点只有一种水源类型，9.2.2-2 要求提水和自流引水都有"))
    rs = reg.get("小型", {})
    n_small = sum((r["count"] or 0) for r in rs.values())
    ss = cnt("小型")
    if n_small:
        need = n_small if n_small < 10 else min(100, max(10, int(-(-n_small * 0.005 // 1))))
        if len(ss) < need:
            out.append(Finding("提示", "S01", "小型", "区域小型灌区 %d 个，按 9.2.2-3 至少要 %d 个样点，现有 %d 个；县级以省级方案分配为准"
                               % (n_small, need, len(ss))))
    for t in WELL_TYPES:
        ss = cnt("纯井", t)
        if ss and len(ss) < 3:
            out.append(Finding("提示", "S01", "纯井%s" % t, "只有 %d 个样点，9.2.2-4 要求同一土壤、同一作物至少 3 个" % len(ss)))
