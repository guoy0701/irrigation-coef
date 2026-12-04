"""最小 xlsx 读写：只用标准库（zipfile + xml.etree）。

读：保留每格的原始类型（文本 / 数字 / 布尔）和原始数字串，
    这样才能发现 Excel 把 4.10 存成 4.0999999999999996 这类问题。
写：所有文本格都设成“文本”格式（@），避免 Excel 再自作主张改日期和小数。
"""
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": M}

# Excel 内置的日期类数字格式编号
_BUILTIN_DATE_FMTS = set(range(14, 23)) | set(range(45, 48)) | {27, 30, 36, 50, 57}


class Cell:
    """一格：kind 是 's'（文本）、'n'（数字）、'b'（布尔）、'' （空）。

    raw 是 xml 里存的原始串（数字格就是 4.0999999999999996 这种），
    is_date 表示这一格套了日期格式。
    """

    __slots__ = ("kind", "raw", "is_date")

    def __init__(self, kind="", raw="", is_date=False):
        self.kind = kind
        self.raw = raw
        self.is_date = is_date

    @property
    def text(self):
        if self.kind == "n":
            return number_text(self.raw)
        if self.kind == "b":
            return "TRUE" if self.raw in ("1", "true") else "FALSE"
        return self.raw

    def __repr__(self):
        return "Cell(%r,%r)" % (self.kind, self.raw)


def number_text(raw):
    """把 xml 里的数字串变成人看的样子：4.0999999999999996 -> 4.1，12.0 -> 12。"""
    try:
        f = float(raw)
    except ValueError:
        return raw
    if f.is_integer() and abs(f) < 1e15:
        return str(int(f))
    s = repr(f)
    if "e" in s or "E" in s:
        return raw
    return s


def col_index(ref):
    """'AB12' -> 27（从 0 开始）。"""
    n = 0
    for ch in ref:
        if ch.isalpha():
            n = n * 26 + (ord(ch.upper()) - 64)
        else:
            break
    return n - 1


def col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _sheet_paths(z):
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = {}
    for rel in rels:
        t = rel.get("Target", "")
        if t.startswith("/"):
            t = t[1:]
        elif not t.startswith("xl/"):
            t = "xl/" + t
        target[rel.get("Id")] = t
    out = []
    for s in wb.find("m:sheets", NS):
        rid = s.get("{%s}id" % R)
        out.append((s.get("name"), target.get(rid)))
    pr = wb.find("m:workbookPr", NS)
    date1904 = pr is not None and pr.get("date1904") in ("1", "true")
    return out, date1904


def _date_styles(z):
    """返回套了日期格式的 cellXfs 序号集合。"""
    if "xl/styles.xml" not in z.namelist():
        return set()
    st = ET.fromstring(z.read("xl/styles.xml"))
    custom = {}
    nf = st.find("m:numFmts", NS)
    if nf is not None:
        for f in nf:
            custom[int(f.get("numFmtId"))] = f.get("formatCode", "")
    out = set()
    xfs = st.find("m:cellXfs", NS)
    if xfs is None:
        return out
    for i, xf in enumerate(xfs):
        fid = int(xf.get("numFmtId", "0"))
        if fid in _BUILTIN_DATE_FMTS:
            out.add(i)
        elif fid in custom:
            code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom[fid]).lower()
            if re.search(r"[ymd]", code) and "@" not in code:
                out.add(i)
    return out


def read_xlsx(path, sheet=None):
    """读一个工作表，返回 (表名, 行列表)。行是 Cell 列表，空格子补 Cell()。

    sheet 可以是表名或从 0 开始的序号，默认第一张。
    """
    with zipfile.ZipFile(path) as z:
        sheets, date1904 = _sheet_paths(z)
        if not sheets:
            raise ValueError("xlsx 里没有工作表")
        if sheet is None:
            name, part = sheets[0]
        elif isinstance(sheet, int):
            name, part = sheets[sheet]
        else:
            hit = [s for s in sheets if s[0].strip() == str(sheet).strip()]
            if not hit:
                raise ValueError("找不到工作表 %r，现有：%s" % (sheet, [s[0] for s in sheets]))
            name, part = hit[0]
        ss = []
        if "xl/sharedStrings.xml" in z.namelist():
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", NS):
                ss.append("".join(t.text or "" for t in si.iter("{%s}t" % M)))
        dstyles = _date_styles(z)
        root = ET.fromstring(z.read(part))
    rows = []
    for row in root.iter("{%s}row" % M):
        ridx = int(row.get("r", len(rows) + 1)) - 1
        while len(rows) < ridx:
            rows.append([])
        cells = []
        nxt = 0
        for c in row.findall("m:c", NS):
            ref = c.get("r")
            ci = col_index(ref) if ref else nxt
            nxt = ci + 1
            t = c.get("t", "n")
            v = c.find("m:v", NS)
            raw = v.text if v is not None and v.text is not None else ""
            if t == "s":
                cell = Cell("s", ss[int(raw)] if raw else "")
            elif t == "inlineStr":
                cell = Cell("s", "".join(x.text or "" for x in c.iter("{%s}t" % M)))
            elif t in ("str", "e"):
                cell = Cell("s", raw)
            elif t == "b":
                cell = Cell("b", raw)
            else:
                st = int(c.get("s", "0"))
                cell = Cell("n", raw, st in dstyles) if raw != "" else Cell()
            while len(cells) < ci:
                cells.append(Cell())
            cells.append(cell)
        rows.append(cells)
    rows = [r for r in rows]
    for r in rows:
        while r and r[-1].kind in ("",) or (r and r[-1].kind == "s" and r[-1].raw == ""):
            r.pop()
    return name, rows, date1904


def excel_serial_to_date(serial, date1904=False):
    base = date(1904, 1, 1) if date1904 else date(1899, 12, 30)
    return base + timedelta(days=int(float(serial)))


# ---------------------------------------------------------------- 写

class Num(str):
    """按原样写成数字格的串，例如 Num('4.0999999999999996')，用来造 Excel 浮点坑的样例。"""


def _cell_xml(ref, v, text_style):
    if v is None or v == "":
        return ""
    if isinstance(v, Num):
        return '<c r="%s"><v>%s</v></c>' % (ref, str(v))
    if isinstance(v, bool):
        return '<c r="%s" t="b"><v>%d</v></c>' % (ref, int(v))
    if isinstance(v, (int, float)):
        return '<c r="%s"><v>%s</v></c>' % (ref, repr(v) if isinstance(v, float) else v)
    s = str(v)
    sp = ' xml:space="preserve"' if s != s.strip() or "\n" in s else ""
    return '<c r="%s" t="inlineStr" s="%d"><is><t%s>%s</t></is></c>' % (
        ref, text_style, sp, escape(s))


def write_xlsx(path, sheets):
    """sheets: [(表名, 行列表, 列宽列表或 None)]。

    文本格一律设成“文本”格式；整列默认也是文本，用户往后新填的格子
    也不会被 Excel 当成日期或数字。数字（int/float）原样写成数字格。
    """
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="%s" xmlns:r="%s"><sheets>' % (M, R)]
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="%s">' % PR]
    parts = {}
    for i, (name, rows, widths) in enumerate(sheets, 1):
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % i)
        wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(name), i, i))
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i, i))
        ncol = max([len(r) for r in rows] + [1])
        x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="%s"><sheetViews><sheetView workbookViewId="0">'
             '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             '</sheetView></sheetViews><cols>' % M]
        for c in range(ncol):
            w = widths[c] if widths and c < len(widths) else 16
            x.append('<col min="%d" max="%d" width="%s" style="1" customWidth="1"/>' % (c + 1, c + 1, w))
        x.append('</cols><sheetData>')
        for ri, row in enumerate(rows, 1):
            x.append('<row r="%d">' % ri)
            for ci, v in enumerate(row):
                st = 2 if ri == 1 else 1
                x.append(_cell_xml("%s%d" % (col_letter(ci), ri), v, st))
            x.append('</row>')
        x.append('</sheetData></worksheet>')
        parts["xl/worksheets/sheet%d.xml" % i] = "".join(x)
    ct.append('</Types>')
    wb.append('</sheets></workbook>')
    rels.append('<Relationship Id="rIdS" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    rels.append('</Relationships>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="%s">'
              '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
              '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill>'
              '<fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="49" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
              '<xf numFmtId="49" fontId="1" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>'
              '</cellXfs></styleSheet>' % M)
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="%s"><Relationship Id="rId1" '
                 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>' % PR)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rels))
        z.writestr("xl/styles.xml", styles)
        for k, v in parts.items():
            z.writestr(k, v)
