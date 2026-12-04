"""把计算结果排成“成果报告初稿骨架”：同一套文档块，分别写成 Markdown 和 Word。

文档块：("h", 级别, 文字) / ("p", 文字) / ("table", 表头, 行, 表题)
骨架里【待填】的地方要由编制人补写；数字部分由工具生成。
"""
import csv
import json
import os

from .docx import write_docx
from .tables import fmt, sort_findings

DISCLAIMER = ("本稿由开源工具 irrigation-coef 按输入数据自动生成，只是辅助计算和报告骨架；"
              "测算成果以委托方审定和省级复核为准，方法以《全国灌溉水有效利用系数测算分析技术指导细则》"
              "（2024 修订版）和 SL/T 699—2025 原文为准。")


def blocks_to_md(blocks):
    out = []
    for b in blocks:
        if b[0] == "h":
            out.append("#" * b[1] + " " + b[2] + "\n")
        elif b[0] == "p":
            out.append(b[1] + "\n")
        elif b[0] == "table":
            _, head, rows, cap = b
            out.append("**%s**\n" % cap)
            out.append("| " + " | ".join(head) + " |")
            out.append("|" + "---|" * len(head))
            for r in rows:
                out.append("| " + " | ".join(("" if v is None else str(v)).replace("|", "/") for v in r) + " |")
            out.append("")
    return "\n".join(out) + "\n"


def write_all(outdir, stem, blocks, summary, csvs=None):
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, stem + ".md"), "w", encoding="utf-8") as f:
        f.write(blocks_to_md(blocks))
    write_docx(os.path.join(outdir, stem + ".docx"), blocks)
    with open(os.path.join(outdir, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    for name, (head, rows) in (csvs or {}).items():
        with open(os.path.join(outdir, name), "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(head)
            w.writerows(rows)


def findings_table(fs, cap):
    rows = [f.as_row() for f in sort_findings(fs)]
    return ("table", ["级别", "规则", "位置", "说明"], rows or [["—", "—", "—", "没有发现问题"]], cap)


def count_levels(fs):
    c = {"错误": 0, "警告": 0, "提示": 0}
    for f in fs:
        c[f.level] = c.get(f.level, 0) + 1
    return c


# ------------------------------------------------------------ 灌溉系数报告
def coef_blocks(res, title="", year=""):
    o = res["opts"]
    wname = "毛灌溉水量" if o["weight"] == "gross" else "有效灌溉面积（非标准口径，仅作对比）"
    c = count_levels(res["findings"])
    B = [("h", 1, title or "%s农田灌溉水有效利用系数测算分析成果报告（初稿）" % (year + "年度" if year else "")),
         ("p", DISCLAIMER),
         ("p", "数据检查：错误 %d 条、警告 %d 条、提示 %d 条。有错误的样点灌区已剔除，不参与分类和区域汇总，改正后重算。"
          % (c["错误"], c["警告"], c["提示"]))]
    B += [("h", 2, "1 概述"),
          ("p", "1.1 测算目的：【待填：考核要求、上级通知文号】"),
          ("p", "1.2 测算依据：《全国灌溉水有效利用系数测算分析技术指导细则》（中国灌溉排水发展中心，2024 年 12 月修订）；"
                "SL/T 699—2025《灌溉水有效利用系数测定技术导则》；【待填：省级实施方案】。"),
          ("p", "1.3 测算范围与年度：【待填】；测算时段采用日历年（SL/T 699—2025 第 3.0.5 条）。"),
          ("h", 2, "2 区域灌溉基本情况"),
          ("p", "【待填：自然地理、水资源、灌区分布、节水工程建设情况】"),
          ("table", ["类型", "分档/灌溉类型", "灌区数量", "有效灌溉面积（亩）", "毛灌溉水量（万m³）"],
           region_rows(res), "表 2-1 区域各类灌区基本情况（区域汇总表输入）")]
    srows = []
    for s in res["samples"]:
        srows.append([s["id"], s["name"], s["kind"], s["sub"] or "", s["source"] or "", fmt(s["design_area"], 0),
                      fmt(s["eff_area"], 0), fmt(s["irr_area"], 0), "剔除" if s["bad"] else "参与"])
    B += [("h", 2, "3 样点灌区选择"),
          ("p", "样点灌区按 SL/T 699—2025 第 9.2 节选取：大型灌区全部纳入；中型按设计灌溉面积分三档；"
                "小型、纯井灌区按代表性选取，纯井灌区以单井控制面积为一个样点。【待填：本区域样点分配和代表性说明】"),
          ("table", ["编号", "名称", "类型", "分档/灌溉类型", "水源", "设计面积（亩）", "有效面积（亩）", "实灌面积（亩）", "汇总"],
           srows, "表 3-1 样点灌区一览")]
    B += [("h", 2, "4 测算方法"),
          ("p", "样点灌区采用首尾测算法：η = W净 / W毛（SL/T 699—2025 公式 3.0.2）。"),
          ("p", "毛灌溉水量 W毛 = 渠（管）首引（提）水量 + 其他水源 − 非农业分水 − 弃水（第 4.0.2～4.0.4 条）；"
                "井灌区在机井出水口测量，暂无计量的按以电折水折算（第 4.0.7、8.2.11 条）。"),
          ("p", "净灌溉水量 W净 = Σ 片区 Σ 作物 w净 × A（公式 5.4.2、5.4.3），w净 为同片区同作物典型田块单位面积净灌溉水量的算术平均（公式 5.4.1），"
                "典型田块按土壤含水量法（公式 5.3.1）、田面水深法（公式 5.3.2）或进水量法（公式 5.3.6-1～5.3.6-3，与灌水定额比较取小）测定，"
                "灌溉期间有降水时扣除有效降水（第 5.3.3、5.4.5 条）；有淋洗盐碱要求时加冲洗净定额 × 面积（公式 5.4.4）。"),
          ("p", "区域系数：大型按样点毛灌溉水量加权（公式 9.3.1）；中型各档算术平均后按各档区域毛灌溉水量加权（公式 9.3.2）；"
                "小型算术平均（公式 9.3.3）；纯井灌区各灌溉类型算术平均后按区域毛灌溉水量加权（公式 9.3.4）；"
                "区域 = 各类系数按区域各类毛灌溉水量加权（公式 9.3.5，权重为区域同类灌区毛水量总和，第 9.1.3 条）。"
                "本稿权重口径：%s。" % wname)]
    rows = []
    for s in res["samples"]:
        ch = (s["eta"] - s["prev"]) if (s["eta"] is not None and s["prev"] is not None) else None
        rows.append([s["id"], s["name"], s["kind"], fmt(s["gross"], 2), s.get("gross_src", ""), fmt(s["net"], 2),
                     fmt(s["eta"]) if not s["bad"] else "剔除", fmt(s["prev"]), fmt(ch) if ch is not None else "—"])
    B += [("h", 2, "5 样点灌区测算成果"),
          ("table", ["编号", "名称", "类型", "毛灌溉水量（万m³）", "毛水量来源", "净灌溉水量（万m³）", "系数", "上年", "变幅"],
           rows, "表 5-1 样点灌区灌溉水有效利用系数")]
    drows = []
    for s in res["samples"]:
        for d in s["detail"]:
            drows.append([s["id"], d["zone"] or "—", d["crop"], fmt(d["area"], 0), fmt(d["w"], 1), fmt(d["net"], 2), d["how"]])
    B.append(("table", ["编号", "片区", "作物", "实灌面积（亩）", "净水量（m³/亩）", "净灌溉水量（万m³）", "取值方式"],
              drows, "表 5-2 样点灌区分作物净灌溉水量"))
    crow = []
    for k, cl in res["classes"].items():
        crow.append([k, "", cl["n"], fmt(cl["eta"]), fmt(cl.get("W"), 2), cl["how"]])
        for sb in cl["subs"]:
            if sb["n"] or sb["W"]:
                crow.append(["", sb["label"], sb["n"], fmt(sb["eta"]), fmt(sb["W"], 2), ""])
    crow.append(["区域", "", sum(cl["n"] for cl in res["classes"].values()), fmt(res["eta_region"]),
                 fmt(sum(v for v in res["weights"].values() if v), 2), "公式 9.3.5"])
    B += [("h", 2, "6 区域灌溉水有效利用系数"),
          ("table", ["类型", "分档/灌溉类型", "合格样点数", "系数", "权重（%s）" % ("万m³" if o["weight"] == "gross" else "亩"), "算法"],
           crow, "表 6-1 分类及区域灌溉水有效利用系数"),
          ("p", "经测算，%s区域农田灌溉水有效利用系数为 %s%s。"
           % (year + "年度" if year else "", fmt(res["eta_region"]),
              ("，上年 %s，变幅 %+.4f" % (fmt(res["prev_region"]), res["eta_region"] - res["prev_region"]))
              if (res["eta_region"] is not None and res["prev_region"] is not None) else ""))]
    B += [("h", 2, "7 合理性分析"),
          ("p", "工具自动做了以下检查：净大于毛、系数偏高偏低、规模类型与设计灌溉面积不符、面积对不上（实灌 > 有效、作物面积合计与实灌面积不符）、"
                "典型田块灌后不增、典型田块数不足、样点毛水量超过区域同类总量、与上年对比变幅过大（样点 ±%.2f、分类 ±%.2f、区域 ±%.2f）。"
           % (o["sample_change"], o["class_change"], o["region_change"])),
          ("p", "【待填：系数变化原因分析——节水改造投资和面积、种植结构、来水丰枯、管理措施；与相邻区域、与上级下达目标对比】"),
          findings_table(res["findings"], "表 7-1 数据检查清单"),
          ("h", 2, "8 结论与建议"),
          ("p", "【待填】"),
          ("p", "附件：样点灌区基础数据表、典型田块观测记录、计量设施照片和率定记录【待附】。")]
    return B


def region_rows(res):
    return [[r[0], r[1], fmt(r[2], 0), fmt(r[3], 0), fmt(r[4], 2)] for r in res.get("region_rows", [])] or [["—", "", "", "", ""]]


def coef_summary(res):
    return {"eta_region": res["eta_region"], "prev_region": res["prev_region"],
            "classes": {k: {"eta": v["eta"], "n": v["n"], "W": v.get("W"),
                            "subs": [{"sub": s["sub"], "eta": s["eta"], "n": s["n"], "W": s["W"]} for s in v["subs"]]}
                        for k, v in res["classes"].items()},
            "samples": [{"id": s["id"], "kind": s["kind"], "sub": s["sub"], "gross": s["gross"], "net": s["net"],
                         "eta": s["eta"], "bad": s["bad"]} for s in res["samples"]],
            "levels": count_levels(res["findings"]),
            "findings": [f.as_row() for f in sort_findings(res["findings"])],
            "weight": res["opts"]["weight"]}


# ------------------------------------------------------------ 以电折水报告
def ydzs_blocks(res, title="", year=""):
    o = res["opts"]
    c = count_levels(res["findings"])
    B = [("h", 1, title or "%s农业灌溉机井以电折水系数测算及取水量折算报告（初稿）" % (year + "年度" if year else "")),
         ("p", "本稿由开源工具 irrigation-coef 的 ydzs 子命令按输入数据自动生成，只是辅助计算和报告骨架；"
               "系数和水量以水行政主管部门审定为准。"),
         ("p", "数据检查：错误 %d 条、警告 %d 条、提示 %d 条。" % (c["错误"], c["警告"], c["提示"])),
         ("h", 2, "1 概述"),
         ("p", "依据：水利部 国家电网《关于加快推进农业灌溉机井“以电折水”取水计量和管理工作的通知》（水资管〔2024〕176号）；"
               "【待填：省级技术要求、地方标准】。测算年度：【待填】。"),
         ("h", 2, "2 样本井抽水试验与单井系数"),
         ("p", "单井系数 μ = 试验水量 Q ÷ 同步耗电量 E（m³/kWh），多次试验按 ΣQ/ΣE 合并。"
               "异常剔除：%s。" % {"range": "区间法 μ<%.2g 或 μ>%.2g" % (o["mu_min"], o["mu_max"]),
                                  "iqr": "IQR 法（同单元四分位距 %.1f 倍之外）" % o["iqr_k"],
                                  "both": "区间法 μ<%.2g 或 μ>%.2g，以及同单元 IQR 法（%.1f 倍四分位距之外），任一命中即剔除"
                                          % (o["mu_min"], o["mu_max"], o["iqr_k"])}[o["method"]])]
    wrows = [[w["well"], w["unit"], w["town"] or "", fmt(w["pump_kw"], 1), fmt(w["depth"], 0), fmt(w["q"], 1), fmt(w["e"], 1),
              fmt(w["mu"], 3), w.get("drop") or "参与"] for w in res["wells"]]
    B.append(("table", ["井号", "水文地质单元", "乡镇", "泵功率（kW）", "井深（m）", "水量（m³）", "电量（kWh）", "μ（m³/kWh）", "处理"],
              wrows, "表 2-1 样本井单井以电折水系数"))
    urows = [[u["unit"], u["n"], u["kept"], fmt(u["mu"], 3), fmt(u["sd"], 3), fmt(u["cv"] * 100 if u["cv"] is not None else None, 1),
              fmt(u["min"], 3), fmt(u["max"], 3), fmt(u.get("prev"), 3)] for u in res["units"].values()]
    urows.append(["全县（合格样本井平均）", sum(u["n"] for u in res["units"].values()), sum(u["kept"] for u in res["units"].values()),
                  fmt(res["county_mu"], 3), "", "", "", "", fmt(res["county_prev"], 3)])
    B += [("h", 2, "3 区域以电折水系数"),
          ("table", ["单元", "样本井", "合格", "系数 μ", "标准差", "变异系数（%）", "最小", "最大", "上年"], urows,
           "表 3-1 各水文地质单元以电折水系数"),
          ("p", "全县按档案用电量加权的综合系数 %s m³/kWh（= 折算总水量 ÷ 总用电量）。无法直接测定的机井，取同水文地质单元、泵型相似机井的区域系数"
                "（参照 DB13/T 6274—2026 第 4.1.2 条，偏差 ≤10%%）。" % fmt(res["weighted_mu"], 3)),
          ("h", 2, "4 水-电关联档案校核"),
          ("p", "档案 %d 条。校核项：缺单元、单元无系数、重复记录、一井多表、一表多井（同电量重复填报）、电量为 0 或空、"
                "电量异常大（年用电量 ÷ 泵功率 > %.0f 小时）、单元合格样本井不足 %d 眼。" % (res["n_archive"], o["max_hours"], o["min_samples"])),
          findings_table(res["findings"], "表 4-1 校核与检查清单")]
    trows = [[t["town"], t["wells"], fmt(t["kwh"], 0), fmt(t["v"] / 10000.0, 2), fmt(t["area"], 0),
              fmt(t["v"] / t["area"] if t["area"] else None, 1)] for t in res["towns"].values()]
    trows.append(["合计", sum(t["wells"] for t in res["towns"].values()), fmt(res["tot_e"], 0), fmt(res["tot_v"] / 10000.0, 2),
                  fmt(sum(t["area"] for t in res["towns"].values()), 0), ""])
    B += [("h", 2, "5 取水量折算"),
          ("p", "单井年取水量 V = 年用电量 E × 所在单元系数 μ（m³）。一表多井重复填报的电量只计一次。"),
          ("table", ["乡镇", "机井数", "用电量（kWh）", "取水量（万m³）", "灌溉面积（亩）", "亩均（m³/亩）"], trows, "表 5-1 分乡镇取水量汇总"),
          ("table", ["井号", "乡镇", "折算水量（m³）", "许可水量（m³）", "超出（m³）"],
           [[f["well"], f["town"], fmt(f["v"], 0), fmt(f["permit"], 0), fmt(f["v"] - f["permit"], 0)] for f in res["over_permit"]]
           or [["—", "", "", "", "无"]], "表 5-2 超许可水量机井清单"),
          ("table", ["井号", "乡镇", "亩均（m³/亩）", "定额（m³/亩）", "超出比例"],
           [[f["well"], f["town"], fmt(f["per_mu"], 1), fmt(f["quota"], 0), "%.0f%%" % ((f["per_mu"] / f["quota"] - 1) * 100)]
            for f in res["over_quota"]] or [["—", "", "", "", "无"]], "表 5-3 超定额机井清单"),
          ("h", 2, "6 合理性分析与建议"),
          ("p", "【待填：系数与上年、相邻县对比；地下水位变化；换泵和灌溉方式改变对系数的影响；需复测的样本井和需整改的档案】")]
    return B


def ydzs_summary(res):
    return {"county_mu": res["county_mu"], "weighted_mu": res["weighted_mu"],
            "units": {k: {kk: v[kk] for kk in ("n", "kept", "mu", "sd", "cv", "prev")} for k, v in res["units"].items()},
            "dropped": [w["well"] for w in res["wells"] if w.get("drop")],
            "tot_kwh": res["tot_e"], "tot_m3": res["tot_v"],
            "over_permit": len(res["over_permit"]), "over_quota": len(res["over_quota"]),
            "levels": count_levels(res["findings"]),
            "findings": [f.as_row() for f in sort_findings(res["findings"])]}


def ydzs_csvs(res):
    return {
        "单井折算.csv": (["井号", "电表户号", "乡镇", "水文地质单元", "用电量_kWh", "系数", "系数来源", "取水量_m3", "灌溉面积_亩", "亩均_m3", "备注"],
                     [[f["well"], f["meter"], f["town"], f["unit"], round(f["kwh"], 1), round(f["mu"], 4) if f["mu"] else "",
                       f["mu_src"], round(f["v"], 1) if f["v"] is not None else "", f["area"] or "",
                       round(f["per_mu"], 1) if f["per_mu"] else "", f["flag"]] for f in res["folded"]]),
        "乡镇汇总.csv": (["乡镇", "机井数", "用电量_kWh", "取水量_万m3", "灌溉面积_亩"],
                     [[t["town"], t["wells"], round(t["kwh"], 1), round(t["v"] / 10000.0, 4), t["area"]] for t in res["towns"].values()]),
        "超许可清单.csv": (["井号", "乡镇", "取水量_m3", "许可水量_m3"],
                      [[f["well"], f["town"], round(f["v"], 1), f["permit"]] for f in res["over_permit"]]),
        "超定额清单.csv": (["井号", "乡镇", "亩均_m3", "定额_m3每亩"],
                      [[f["well"], f["town"], round(f["per_mu"], 1), f["quota"]] for f in res["over_quota"]]),
    }
