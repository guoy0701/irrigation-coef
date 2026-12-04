"""以电折水：样本井系数、区域系数、水-电关联档案校核、水量折算。

依据（见 METHOD.md 第二部分）：
- 单井系数 μ = Q / E（m³/kWh），取水量 V = E·μ（李飞等，中国生态农业学报，DOI 10.12357/cjea.20220288，公式 1）；
- 无法直接测定时用同水文地质单元、泵型相似机井的区域系数（DB13/T 6274—2026 第 4.1.2 条）；
- 水资管〔2024〕176 号要求科学测算系数、动态调整。
"""
from collections import OrderedDict, defaultdict
from statistics import mean, median, stdev

from .tables import Finding, load_sheet

TEST_COLS = OrderedDict([
    ("well", (["井号", "样本井号", "机井编号"], "s")),
    ("unit", (["水文地质单元", "单元"], "s")),
    ("town", (["乡镇"], "s")),
    ("pump_kw", (["泵功率_kW", "水泵功率_kW", "泵功率"], "n")),
    ("depth", (["井深_m", "井深"], "n")),
    ("pump_type", (["泵型"], "s")),
    ("minutes", (["试验时长_min", "测试时长_min"], "n")),
    ("q", (["试验水量_m3", "抽水量_m3", "水量_m3"], "n")),
    ("e", (["试验电量_kWh", "耗电量_kWh", "电量_kWh"], "n")),
])

ARCHIVE_COLS = OrderedDict([
    ("well", (["井号", "机井编号"], "s")),
    ("meter", (["电表户号", "户号", "电表号"], "s")),
    ("town", (["乡镇"], "s")),
    ("unit", (["水文地质单元", "单元"], "s")),
    ("pump_kw", (["泵功率_kW", "水泵功率_kW", "泵功率"], "n")),
    ("kwh", (["年用电量_kWh", "用电量_kWh"], "n")),
    ("area", (["灌溉面积_亩", "控制面积_亩"], "n")),
    ("permit", (["许可水量_m3", "取水许可水量_m3", "年许可水量_m3"], "n")),
    ("quota", (["用水定额_m3每亩", "定额_m3每亩"], "n")),
])

PREV_COLS = OrderedDict([
    ("unit", (["水文地质单元", "单元"], "s")),
    ("mu", (["系数", "上年系数", "以电折水系数"], "n")),
])

DEFAULTS = {
    "method": "both",      # range / iqr / both
    "mu_min": 2.0,         # 河南清丰做法：<2 或 >4 剔除；按当地实际改
    "mu_max": 4.0,
    "iqr_k": 1.5,
    "min_samples": 3,      # 每个单元至少几眼合格样本井
    "sample_ratio": 0.0,   # 另可要求样本井 ≥ 单元档案井数 × 比例
    "cv_warn": 0.15,
    "change": 0.10,        # 和上年系数相对变幅
    "max_hours": 2500.0,   # 年用电量 > 泵功率 × 小时数 视为异常大
    "min_minutes": 20.0,   # 动水位稳定前的流量不具代表性（论文：一般需 10～20 min）
}


def load(src):
    tests, u1 = load_sheet(src, ["样本井", "抽水试验"], TEST_COLS)
    arch, u2 = load_sheet(src, ["机井档案", "水电关联档案", "档案"], ARCHIVE_COLS)
    prev, u3 = load_sheet(src, ["上年系数"], PREV_COLS, required=False)
    unknown = {"样本井": u1, "机井档案": u2, "上年系数": u3}
    return {"tests": tests, "archive": arch, "prev": prev, "unknown": {k: v for k, v in unknown.items() if v}}


def quartiles(xs):
    """四分位数（线性插值，和 Excel QUARTILE.INC 一致）。"""
    s = sorted(xs)
    n = len(s)

    def q(p):
        h = (n - 1) * p
        lo = int(h)
        hi = min(lo + 1, n - 1)
        return s[lo] + (s[hi] - s[lo]) * (h - lo)
    return q(0.25), q(0.75)


def outliers(wells, o):
    """返回 {井号: 理由}。wells: [(井号, μ)]，同一水文地质单元内判。"""
    bad = {}
    if o["method"] in ("range", "both"):
        for w, mu in wells:
            if mu < o["mu_min"] or mu > o["mu_max"]:
                bad[w] = "超出 [%.2g, %.2g] 区间" % (o["mu_min"], o["mu_max"])
    if o["method"] in ("iqr", "both") and len(wells) >= 4:
        q1, q3 = quartiles([m for _, m in wells])
        iqr = q3 - q1
        lo, hi = q1 - o["iqr_k"] * iqr, q3 + o["iqr_k"] * iqr
        for w, mu in wells:
            if mu < lo or mu > hi:
                bad[w] = (bad[w] + "；" if w in bad else "") + "IQR 法异常（[%.3f, %.3f] 之外）" % (lo, hi)
    return bad


def compute(data, opts=None):
    o = dict(DEFAULTS)
    o.update(opts or {})
    out = []
    # 1 单井系数
    agg = OrderedDict()
    for t in data["tests"]:
        where = "样本井 %s（表行%d）" % (t["well"], t["_row"])
        if not t["well"]:
            out.append(Finding("错误", "M01", where, "缺井号"))
            continue
        if not t["q"] or not t["e"] or t["q"] <= 0 or t["e"] <= 0:
            out.append(Finding("错误", "M01", where, "试验水量或电量缺失、为 0"))
            continue
        if t["minutes"] is not None and t["minutes"] < o["min_minutes"]:
            out.append(Finding("警告", "M02", where, "试验只测了 %.0f 分钟，动水位稳定前流量不准，建议 ≥%.0f 分钟"
                               % (t["minutes"], o["min_minutes"])))
        a = agg.setdefault(t["well"], {"well": t["well"], "unit": t["unit"], "town": t["town"], "pump_kw": t["pump_kw"],
                                        "depth": t["depth"], "q": 0.0, "e": 0.0, "n": 0})
        if t["unit"] and a["unit"] and t["unit"] != a["unit"]:
            out.append(Finding("错误", "M03", where, "同一口井填了两个水文地质单元：%s / %s" % (a["unit"], t["unit"])))
        a["q"] += t["q"]
        a["e"] += t["e"]
        a["n"] += 1
    wells = list(agg.values())
    for w in wells:
        w["mu"] = w["q"] / w["e"]
        if not w["unit"]:
            out.append(Finding("错误", "M04", "样本井 %s" % w["well"], "缺水文地质单元，不知道代表哪片"))
    # 2 剔除 + 单元系数
    by_unit = OrderedDict()
    for w in wells:
        if w["unit"]:
            by_unit.setdefault(w["unit"], []).append(w)
    units = OrderedDict()
    for u, ws in by_unit.items():
        bad = outliers([(w["well"], w["mu"]) for w in ws], o)
        for w in ws:
            w["drop"] = bad.get(w["well"], "")
            if w["drop"]:
                out.append(Finding("警告", "M05", "样本井 %s（%s）" % (w["well"], u),
                                   "μ=%.3f，%s，已剔除，不参与单元系数；请复测或查电表/水表" % (w["mu"], w["drop"])))
        keep = [w["mu"] for w in ws if not w["drop"]]
        mu = mean(keep) if keep else None
        sd = stdev(keep) if len(keep) >= 2 else None
        cv = sd / mu if (sd is not None and mu) else None
        units[u] = {"unit": u, "n": len(ws), "kept": len(keep), "mu": mu, "sd": sd, "cv": cv,
                    "min": min(keep) if keep else None, "max": max(keep) if keep else None}
        if cv is not None and cv > o["cv_warn"]:
            out.append(Finding("警告", "M06", "单元 %s" % u, "变异系数 %.1f%% 大于 %.0f%%，单元内井况差异大，考虑再细分单元或按泵型分组"
                               % (cv * 100, o["cv_warn"] * 100)))
    all_keep = [w["mu"] for w in wells if w.get("unit") and not w.get("drop")]
    county_mu = mean(all_keep) if all_keep else None

    # 3 档案校核
    arch = data["archive"]
    unit_wells = defaultdict(int)
    key_seen = {}
    by_well = defaultdict(list)
    by_meter = defaultdict(list)
    rows = []
    kwh_by_unit = defaultdict(list)
    for r in arch:
        where = "档案 %s（表行%d）" % (r["well"] or "?", r["_row"])
        if not r["well"]:
            out.append(Finding("错误", "K09", where, "缺井号"))
            continue
        k = (r["well"], r["meter"])
        if k in key_seen:
            out.append(Finding("错误", "K03", where, "和表行%d 井号、电表户号完全相同，是重复记录，只算一次" % key_seen[k]))
            continue
        key_seen[k] = r["_row"]
        by_well[r["well"]].append(r)
        if r["meter"]:
            by_meter[r["meter"]].append(r)
        rows.append(r)
        if r["kwh"]:
            kwh_by_unit[r["unit"]].append(r["kwh"])
    for wl, rs in by_well.items():
        if len(rs) > 1:
            out.append(Finding("警告", "K04", "档案 %s" % wl, "一井多表：对应 %d 个电表户号（%s），电量会相加，请确认没有把别的井的表挂上来"
                               % (len(rs), "、".join(x["meter"] for x in rs))))
    for m, rs in by_meter.items():
        ws = sorted({x["well"] for x in rs})
        if len(ws) > 1:
            same = len({x["kwh"] for x in rs}) == 1 and rs[0]["kwh"]
            if same:
                out.append(Finding("错误", "K05", "电表 %s" % m, "一表多井：%s 共用一个电表，却各自填了同样的 %.0f kWh，电量被重复计算"
                                   % ("、".join(ws), rs[0]["kwh"])))
                for x in rs[1:]:
                    x["_dup_kwh"] = True
            else:
                out.append(Finding("警告", "K05", "电表 %s" % m, "一表多井：%s 共用一个电表，请确认电量已经按井分摊" % "、".join(ws)))
    for r in rows:
        where = "档案 %s（表行%d）" % (r["well"], r["_row"])
        if not r["unit"]:
            out.append(Finding("错误", "K01", where, "缺水文地质单元，暂按县均系数折算"))
        elif r["unit"] not in units or units[r["unit"]]["mu"] is None:
            out.append(Finding("错误", "K02", where, "单元“%s”没有合格样本井，暂按县均系数折算" % r["unit"]))
        if r["kwh"] is None:
            out.append(Finding("错误", "K06", where, "年用电量空着"))
        elif r["kwh"] == 0:
            out.append(Finding("警告", "K06", where, "年用电量为 0：停用井要注明，在用井要查电表是否换表、未抄"))
        elif r["pump_kw"]:
            hours = r["kwh"] / r["pump_kw"]
            if hours > o["max_hours"]:
                out.append(Finding("错误", "K07", where, "年用电量 %.0f kWh ÷ 泵功率 %.1f kW = %.0f 小时，超过 %.0f 小时，异常大"
                                   % (r["kwh"], r["pump_kw"], hours, o["max_hours"])))
                r["_huge"] = True
        else:
            vals = kwh_by_unit.get(r["unit"], [])
            if len(vals) >= 8:
                q1, q3 = quartiles(vals)
                if r["kwh"] > q3 + 3 * (q3 - q1):
                    out.append(Finding("警告", "K07", where, "年用电量 %.0f kWh 远高于同单元其他井（超过 Q3+3·IQR）" % r["kwh"]))
        if r["unit"]:
            unit_wells[r["unit"]] += 1
    for u, n in unit_wells.items():
        need = max(o["min_samples"], int(-(-n * o["sample_ratio"] // 1)))
        kept = units.get(u, {}).get("kept", 0)
        if kept < need:
            out.append(Finding("警告", "K08", "单元 %s" % u, "档案有 %d 眼井，合格样本井只有 %d 眼，少于要求的 %d 眼" % (n, kept, need)))

    # 4 折算
    folded = []
    for r in rows:
        u = units.get(r["unit"])
        if u and u["mu"] is not None:
            mu, src = u["mu"], "单元"
        else:
            mu, src = county_mu, "县均"
        e = 0.0 if r.get("_dup_kwh") else (r["kwh"] or 0.0)
        v = e * mu if mu is not None else None
        rec = {"well": r["well"], "meter": r["meter"], "town": r["town"], "unit": r["unit"], "kwh": e,
               "mu": mu, "mu_src": src, "v": v, "area": r["area"], "permit": r["permit"], "quota": r["quota"],
               "flag": "已扣重复电量" if r.get("_dup_kwh") else ("电量异常" if r.get("_huge") else "")}
        rec["per_mu"] = v / r["area"] if (v is not None and r["area"]) else None
        folded.append(rec)
    towns = OrderedDict()
    for f in folded:
        t = towns.setdefault(f["town"] or "（未填乡镇）", {"town": f["town"] or "（未填乡镇）", "wells": 0, "kwh": 0.0, "v": 0.0, "area": 0.0})
        t["wells"] += 1
        t["kwh"] += f["kwh"]
        t["v"] += f["v"] or 0.0
        t["area"] += f["area"] or 0.0
    over_permit = [f for f in folded if f["permit"] and f["v"] and f["v"] > f["permit"]]
    over_quota = [f for f in folded if f["quota"] and f["per_mu"] and f["per_mu"] > f["quota"]]
    tot_e = sum(f["kwh"] for f in folded)
    tot_v = sum(f["v"] or 0 for f in folded)
    # 5 和上年比
    prev = {p["unit"]: p["mu"] for p in data.get("prev", []) if p["mu"]}
    for u, x in units.items():
        p = prev.get(u)
        if p and x["mu"] and abs(x["mu"] - p) / p > o["change"]:
            out.append(Finding("警告", "Y11", "单元 %s" % u, "系数 %.3f 比上年 %.3f 变了 %+.1f%%，超过 ±%.0f%%：查地下水位变化、换泵、灌溉方式改变"
                               % (x["mu"], p, (x["mu"] - p) / p * 100, o["change"] * 100)))
        x["prev"] = p
    pc = prev.get("全县") or prev.get("县域")
    if pc and county_mu and abs(county_mu - pc) / pc > o["change"]:
        out.append(Finding("警告", "Y11", "全县", "县均系数 %.3f 比上年 %.3f 变了 %+.1f%%" % (county_mu, pc, (county_mu - pc) / pc * 100)))
    return {"wells": wells, "units": units, "county_mu": county_mu, "county_prev": pc,
            "weighted_mu": tot_v / tot_e if tot_e else None, "folded": folded, "towns": towns,
            "over_permit": over_permit, "over_quota": over_quota, "tot_e": tot_e, "tot_v": tot_v,
            "n_archive": len(arch), "findings": out, "opts": o, "median_mu": median(all_keep) if all_keep else None}
