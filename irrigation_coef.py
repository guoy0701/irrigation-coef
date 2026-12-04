#!/usr/bin/env python3
"""irrigation-coef 命令行。

  python irrigation_coef.py template -o 模板目录
  python irrigation_coef.py calc 输入.xlsx|输入目录 -o 输出目录 [--year 2026] [--weight gross|area]
  python irrigation_coef.py ydzs 输入.xlsx|输入目录 -o 输出目录 [--method both] [--mu-min 2 --mu-max 4]

退出码：0 没有错误；1 数据里有“错误”级问题；2 输入读不了。
"""
import argparse
import os
import sys

from irrcoef import coef, report, ydzs
from irrcoef.tables import sort_findings
from irrcoef.xlsxio import write_xlsx


def _heads(cols):
    return [v[0][0] for v in cols.values()]


def cmd_template(a):
    os.makedirs(a.out, exist_ok=True)
    p1 = os.path.join(a.out, "灌溉系数-输入模板.xlsx")
    write_xlsx(p1, [
        ("样点灌区", [_heads(coef.DISTRICT_COLS)], None),
        ("典型田块", [_heads(coef.FIELD_COLS)], None),
        ("作物面积", [_heads(coef.CROP_COLS)], None),
        ("区域汇总", [_heads(coef.REGION_COLS)], None),
    ])
    p2 = os.path.join(a.out, "以电折水-输入模板.xlsx")
    write_xlsx(p2, [
        ("样本井", [_heads(ydzs.TEST_COLS)], None),
        ("机井档案", [_heads(ydzs.ARCHIVE_COLS)], None),
        ("上年系数", [_heads(ydzs.PREV_COLS)], None),
    ])
    print("已写出：\n  %s\n  %s\n各列含义见 README.md 的“输入表”一节。" % (p1, p2))
    return 0


def _print_findings(fs, limit=40):
    fs = sort_findings(fs)
    for f in fs[:limit]:
        print("  [%s] %s %s：%s" % (f.level, f.rule, f.where, f.msg))
    if len(fs) > limit:
        print("  …… 共 %d 条，全部见报告“检查清单”" % len(fs))


def cmd_calc(a):
    try:
        data = coef.load(a.input)
    except (ValueError, OSError) as e:
        print("读不了输入：%s" % e, file=sys.stderr)
        return 2
    for sh, u in data["unknown"].items():
        print("提示：%s 表有不认识的列，已忽略：%s" % (sh, "、".join(u)))
    opts = {"weight": a.weight, "sample_change": a.sample_change, "class_change": a.class_change,
            "region_change": a.region_change}
    res = coef.compute(data, opts)
    blocks = report.coef_blocks(res, a.title, a.year)
    srows = [[s["id"], s["name"], s["kind"], s["sub"], s["gross"], s["net"], s["eta"], "剔除" if s["bad"] else ""] for s in res["samples"]]
    report.write_all(a.out, "成果报告初稿", blocks, report.coef_summary(res),
                     {"样点系数.csv": (["编号", "名称", "类型", "分档/灌溉类型", "毛灌溉水量_万m3", "净灌溉水量_万m3", "系数", "备注"], srows),
                      "检查清单.csv": (["级别", "规则", "位置", "说明"], [f.as_row() for f in sort_findings(res["findings"])])})
    lv = report.count_levels(res["findings"])
    print("区域灌溉水有效利用系数：%s（权重：%s）" % ("%.4f" % res["eta_region"] if res["eta_region"] is not None else "算不出",
                                       "毛灌溉水量" if a.weight == "gross" else "有效灌溉面积"))
    for k, c in res["classes"].items():
        print("  %s：%s（%d 个合格样点）" % (k, "%.4f" % c["eta"] if c["eta"] is not None else "—", c["n"]))
    print("检查：错误 %d、警告 %d、提示 %d" % (lv["错误"], lv["警告"], lv["提示"]))
    _print_findings([f for f in res["findings"] if f.level != "提示"])
    print("报告：%s" % os.path.join(a.out, "成果报告初稿.md / .docx"))
    return 1 if lv["错误"] else 0


def cmd_ydzs(a):
    try:
        data = ydzs.load(a.input)
    except (ValueError, OSError) as e:
        print("读不了输入：%s" % e, file=sys.stderr)
        return 2
    for sh, u in data["unknown"].items():
        print("提示：%s 表有不认识的列，已忽略：%s" % (sh, "、".join(u)))
    opts = {"method": a.method, "mu_min": a.mu_min, "mu_max": a.mu_max, "iqr_k": a.iqr_k, "min_samples": a.min_samples,
            "sample_ratio": a.sample_ratio, "cv_warn": a.cv_warn, "change": a.change, "max_hours": a.max_hours}
    res = ydzs.compute(data, opts)
    report.write_all(a.out, "以电折水报告初稿", report.ydzs_blocks(res, a.title, a.year), report.ydzs_summary(res),
                     dict(report.ydzs_csvs(res), **{"检查清单.csv": (["级别", "规则", "位置", "说明"],
                                                                 [f.as_row() for f in sort_findings(res["findings"])])}))
    lv = report.count_levels(res["findings"])
    for u in res["units"].values():
        print("单元 %s：μ=%s m³/kWh（样本 %d 眼，合格 %d 眼，变异系数 %s）" % (
            u["unit"], "%.3f" % u["mu"] if u["mu"] else "—", u["n"], u["kept"], "%.1f%%" % (u["cv"] * 100) if u["cv"] is not None else "—"))
    print("全县：样本均值 %.3f，用电量加权 %.3f；折算取水量 %.2f 万m³（%d 条档案）"
          % (res["county_mu"] or 0, res["weighted_mu"] or 0, res["tot_v"] / 10000.0, res["n_archive"]))
    print("超许可 %d 眼，超定额 %d 眼" % (len(res["over_permit"]), len(res["over_quota"])))
    print("检查：错误 %d、警告 %d、提示 %d" % (lv["错误"], lv["警告"], lv["提示"]))
    _print_findings([f for f in res["findings"] if f.level != "提示"])
    print("报告：%s" % os.path.join(a.out, "以电折水报告初稿.md / .docx"))
    return 1 if lv["错误"] else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="irrigation_coef", description="灌溉水有效利用系数 / 以电折水系数 辅助计算（成果以委托方和省级复核为准）")
    sp = ap.add_subparsers(dest="cmd", required=True)
    t = sp.add_parser("template", help="写出空白输入模板")
    t.add_argument("-o", "--out", default="templates")
    t.set_defaults(fn=cmd_template)
    c = sp.add_parser("calc", help="样点灌区系数、分类平均、区域系数、合理性检查、报告骨架")
    c.add_argument("input")
    c.add_argument("-o", "--out", default="out_coef")
    c.add_argument("--year", default="")
    c.add_argument("--title", default="")
    c.add_argument("--weight", choices=["gross", "area"], default="gross",
                   help="区域加权口径：gross＝毛灌溉水量（SL/T 699—2025 9.3 节，默认）；area＝有效灌溉面积（仅作对比）")
    c.add_argument("--sample-change", type=float, default=coef.DEFAULTS["sample_change"])
    c.add_argument("--class-change", type=float, default=coef.DEFAULTS["class_change"])
    c.add_argument("--region-change", type=float, default=coef.DEFAULTS["region_change"])
    c.set_defaults(fn=cmd_calc)
    y = sp.add_parser("ydzs", help="以电折水：样本井系数、异常剔除、区域系数、档案校核、水量折算")
    y.add_argument("input")
    y.add_argument("-o", "--out", default="out_ydzs")
    y.add_argument("--year", default="")
    y.add_argument("--title", default="")
    y.add_argument("--method", choices=["range", "iqr", "both"], default=ydzs.DEFAULTS["method"])
    y.add_argument("--mu-min", type=float, default=ydzs.DEFAULTS["mu_min"])
    y.add_argument("--mu-max", type=float, default=ydzs.DEFAULTS["mu_max"])
    y.add_argument("--iqr-k", type=float, default=ydzs.DEFAULTS["iqr_k"])
    y.add_argument("--min-samples", type=int, default=ydzs.DEFAULTS["min_samples"])
    y.add_argument("--sample-ratio", type=float, default=ydzs.DEFAULTS["sample_ratio"])
    y.add_argument("--cv-warn", type=float, default=ydzs.DEFAULTS["cv_warn"])
    y.add_argument("--change", type=float, default=ydzs.DEFAULTS["change"])
    y.add_argument("--max-hours", type=float, default=ydzs.DEFAULTS["max_hours"])
    y.set_defaults(fn=cmd_ydzs)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
