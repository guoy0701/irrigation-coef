"""读输入：一个 xlsx（多张工作表）或一个装 CSV 的文件夹（每张表一个 同名.csv）。

表头按中文列名识别，允许几种常见写法（见各模块的 COLUMNS 别名表）。
数字列空着返回 None；带千分位逗号、全角数字、前后空格都能读。
"""
import csv
import io
import os
import re

from .xlsxio import read_xlsx


class Finding:
    """一条检查结果。level：错误 / 警告 / 提示。"""

    __slots__ = ("level", "rule", "where", "msg")

    def __init__(self, level, rule, where, msg):
        self.level, self.rule, self.where, self.msg = level, rule, where, msg

    def as_row(self):
        return [self.level, self.rule, self.where, self.msg]

    def __repr__(self):
        return "Finding(%s,%s,%s,%s)" % (self.level, self.rule, self.where, self.msg)


LEVEL_ORDER = {"错误": 0, "警告": 1, "提示": 2}


def sort_findings(fs):
    return sorted(fs, key=lambda f: (LEVEL_ORDER.get(f.level, 9), f.rule, f.where))


def _decode(raw):
    for enc in ("utf-8-sig", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _csv_rows(path):
    with open(path, "rb") as f:
        return list(csv.reader(io.StringIO(_decode(f.read()))))


def _xlsx_rows(path, sheet):
    _, rows, _ = read_xlsx(path, sheet)
    return [[c.text for c in r] for r in rows]


def sheet_names(src):
    if os.path.isdir(src):
        return [os.path.splitext(n)[0] for n in sorted(os.listdir(src)) if n.lower().endswith(".csv")]
    import zipfile
    from .xlsxio import _sheet_paths
    with zipfile.ZipFile(src) as z:
        return [s[0] for s in _sheet_paths(z)[0]]


def load_sheet(src, names, columns, required=True):
    """按候选表名 names 读一张表，按 columns 别名表把表头映射到英文键。

    返回 (记录列表, 未识别表头)。每条记录带 _row（原表行号，从 2 起）。
    """
    have = sheet_names(src)
    hit = next((n for n in names if n in have), None)
    if hit is None:
        if required:
            raise ValueError("缺少工作表：%s（现有：%s）" % (" 或 ".join(names), "、".join(have) or "无"))
        return [], []
    if os.path.isdir(src):
        rows = _csv_rows(os.path.join(src, hit + ".csv"))
    else:
        rows = _xlsx_rows(src, hit)
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return [], []
    alias = {}
    for key, (names_, kind) in columns.items():
        for n in names_:
            alias[norm_head(n)] = (key, kind)
    heads = [alias.get(norm_head(h)) for h in rows[0]]
    unknown = [h for h, a in zip(rows[0], heads) if a is None and str(h).strip()]
    out = []
    for i, r in enumerate(rows[1:], 2):
        rec = {"_row": i}
        for a, v in zip(heads, r):
            if a is None:
                continue
            key, kind = a
            rec[key] = to_num(v) if kind == "n" else str(v).strip()
        for key, (_, kind) in columns.items():
            rec.setdefault(key, None if kind == "n" else "")
        out.append(rec)
    return out, unknown


def norm_head(h):
    h = str(h).strip().replace("（", "(").replace("）", ")").replace("³", "3")
    h = re.sub(r"\s+", "", h)
    return h.lower()


_FW = str.maketrans("０１２３４５６７８９．－＋", "0123456789.-+")


def to_num(v):
    if v is None:
        return None
    s = str(v).strip().translate(_FW).replace(",", "").replace("，", "")
    if s in ("", "-", "/", "—", "无"):
        return None
    if s.endswith("%"):
        s = s[:-1]
    try:
        return float(s)
    except ValueError:
        return None


def r4(x):
    return None if x is None else round(x + 0.0, 4)


def fmt(x, nd=4):
    if x is None:
        return "—"
    if isinstance(x, float):
        return ("%." + str(nd) + "f") % x
    return str(x)
