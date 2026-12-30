"""把 sample.json 做成人工标注用的 Excel 表格（需要 pip3 install openpyxl）。

  python3 labelling/build_sheet.py <输出文件夹>
  python3 labelling/build_sheet.py <输出文件夹> --extra 30    # 找错表_30份.xlsx；30b -> 找错表_第二批30份.xlsx

生成两份：人工标注表.xlsx（试标 10 + 正式 90）和 复标表_20份.xlsx（隔一周再标，不要提前看）。
表格里不含系统的判断，也不列题目的候选知识点，避免带偏标注的人。
"""
import json
import os
import random
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from grader import KC_NAMES  # noqa: E402

LABELS = ["%s %s" % kv for kv in KC_NAMES.items()] + ["文字抄写错", "拿不准"]
GUIDE = [
    ("KC1", "变量没赋初值、名字写错、赋错值；算式写错（÷ 和 //、平方漏写、公式不对）"),
    ("KC2", "if / elif / else 的条件、比较符号（> 和 >=）、and / or、分支顺序或漏掉分支"),
    ("KC3", "for 循环的范围、次数、嵌套，循环里该做的事放错位置"),
    ("KC4", "while 的继续条件、忘了更新变量、停不下来或停早了"),
    ("KC5", "列表的下标、增删改（append / insert / pop / remove）、取错元素"),
    ("KC6", "字符串的拼接、f-string、长度、字符串方法"),
    ("KC7", "参数、return：没有 return、用 print 代替 return、参数个数不对"),
    ("文字抄写错", "代码思路和语法都对，只是把要求的英文单词或标点抄错了"),
    ("拿不准", "看不懂，或者想了两分钟还定不下来。写一句备注，别硬猜"),
]
STEPS = [
    "1. 先做“试标 10 份”。看题目要求、代码和没通过的测试，想：最少改哪里，这份代码就能对？",
    "2. 要改的地方属于哪个知识点，就在“主要知识点”那一格的下拉菜单里选它。只选一个。",
    "3. 如果还有别的知识点也错了，写在“其他知识点”，例如 KC2, KC5。没有就留空。",
    "4. 遇到两个知识点都说得通的，在“规则记录”里写下你的决定，后面同样的情况都照它标。",
    "5. 试标完、规则定好以后，再标“正式 90 份”。标的过程中不要改已经定好的规则。",
    "6. 标的时候不要用系统跑这些代码，也不要问 AI 这份该选什么，不然就不是独立的人工判断了。",
    "7. 正式标完，隔一周再打开“复标表_20份.xlsx”重标，不要对照第一次的结果。",
]
RULES = ["return 写在循环里面，第一圈就返回了",
         "变量只在循环里赋值，循环一次都没跑时就报错",
         "返回的字符串只少了句号、空格或引号，算 KC6 还是“文字抄写错”",
         "整份代码好几处都错，看不出主要是哪一处"]

BLUE = PatternFill("solid", fgColor="1F4E79")
INPUT = PatternFill("solid", fgColor="FFF9E5")
LINE = Border(*[Side(style="thin", color="BFBFBF")] * 4)
TOP = Alignment(wrap_text=True, vertical="top")
TEXT = Font(name="Arial", size=11)
CODE = Font(name="Menlo", size=10)
COLS = [("编号", 7), ("题目要求", 36), ("学生代码", 74), ("没通过的测试", 52),
        ("主要知识点", 20), ("其他知识点", 16), ("备注", 30)]


def tuplify(args):
    return [[[tuple(x) for x in student] for student in args[0]]]


def show_test(t, spec, code):
    raw = spec["tests"][t["index"]]
    args = tuplify(raw["args"]) if spec["tuples"] else raw["args"]
    lines = ["%s(%s)" % (spec["student_function"], ", ".join(map(repr, args))),
             "  应该得到：%r" % (raw["expected"],)]
    if t["outcome"] == "timeout":
        lines.append("  实际：一直没停下来")
    elif t["outcome"] == "runtime_error":
        e = t["error"]
        lines.append("  实际：报错 %s: %s" % (e["type"], e["message"]))
        src = code.split("\n")
        if e["line"] and e["line"] <= len(src):
            lines.append("  出错的那行：%s" % src[e["line"] - 1].strip())
    elif t["got"].startswith("{'returned': "):
        lines.append("  实际（返回值和改完的列表）：%s"
                     % t["got"].replace("'returned'", "返回").replace("'list_after'", "列表"))
    else:
        lines.append("  实际：%s" % t["got"])
        if t["outcome"] == "returned_none" and t.get("printed"):
            lines.append("  屏幕上打印了：%s" % t["printed"].strip()[:80])
    return "\n".join(lines)


def n_lines(text, chars):
    """估算自动换行后的行数，中文算两格。"""
    total = 0
    for line in text.split("\n"):
        w = sum(2 if ord(ch) > 0x2E80 else 1 for ch in line)
        total += max(1, -(-w // chars))
    return total


def put(ws, r, c, value, font=TEXT, fill=None):
    cell = ws.cell(r, c)
    cell.value = value
    if isinstance(value, str) and value.startswith("=") and not value.startswith("=COUNT"):
        cell.data_type = "s"
    cell.font, cell.alignment, cell.border = font, TOP, LINE
    if fill:
        cell.fill = fill
    return cell


def header(ws, r, names):
    for c, name in enumerate(names, 1):
        cell = put(ws, r, c, name, Font(name="Arial", size=11, bold=True, color="FFFFFF"), BLUE)
        cell.alignment = Alignment(vertical="center", horizontal="center")
    ws.row_dimensions[r].height = 24


def label_sheet(ws, items, specs, cols=COLS):
    header(ws, 1, [c for c, _ in cols])
    for i, (_, width) in enumerate(cols):
        ws.column_dimensions["ABCDEFG"[i]].width = width
    for r, it in enumerate(items, 2):
        spec = specs[it["exercise"]]
        code = it["code"].expandtabs(4).strip("\n")
        ask = spec["title"] + "\n" + spec["zh"]
        failed = it["failed_tests"]
        tests = "%d 个测试，%d 个没通过%s\n" % (
            it["tests_total"], len(failed), "，下面是前 2 个" if len(failed) > 2 else "")
        tests += "\n".join(show_test(t, spec, code) for t in failed[:2])
        put(ws, r, 1, it["id"], Font(name="Arial", size=11, bold=True))
        put(ws, r, 2, ask)
        put(ws, r, 3, code, CODE)
        put(ws, r, 4, tests, Font(name="Arial", size=10))
        for c in range(5, len(cols) + 1):
            put(ws, r, c, None, TEXT, INPUT)
        h = max(n_lines(code, 80) * 13.5, n_lines(ask, 34) * 15.5, n_lines(tests, 50) * 14) + 10
        ws.row_dimensions[r].height = min(409, h)  # 409 是 Excel 的行高上限（抽样时已限制代码不超过 30 行）
    last = len(items) + 1
    ws.freeze_panes = "B2"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"
    if cols is not COLS:  # 只写一句话的表，没有下拉菜单
        return last
    dv = DataValidation(type="list", formula1='"%s"' % ",".join(LABELS), allow_blank=True,
                        showErrorMessage=True, errorTitle="请从菜单里选",
                        error="这一格只能选菜单里的一项；其他想法写在备注里。")
    ws.add_data_validation(dv)
    dv.add("E2:E%d" % last)
    return last


def guide_sheet(ws, progress):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 100
    r = 1
    ws.cell(r, 1, "错误代码人工标注").font = Font(name="Arial", size=16, bold=True)
    ws.row_dimensions[r].height = 26
    r = 3
    for name, formula in progress:
        put(ws, r, 1, name)
        put(ws, r, 2, formula).alignment = Alignment(horizontal="left")
        r += 1
    r += 1
    ws.cell(r, 1, "怎么标").font = Font(name="Arial", size=12, bold=True)
    for s in STEPS:
        r += 1
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
        ws.cell(r, 1, s).font = TEXT
        ws.cell(r, 1).alignment = TOP
        ws.row_dimensions[r].height = 18 * n_lines(s, 115)
    r += 2
    ws.cell(r, 1, "每个选项指什么").font = Font(name="Arial", size=12, bold=True)
    for k, text in GUIDE:
        r += 1
        put(ws, r, 1, k, Font(name="Arial", size=11, bold=True))
        put(ws, r, 2, text)
        ws.row_dimensions[r].height = 18 * n_lines(text, 100)
    r += 2
    ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=2)
    ws.cell(r, 1, "代码来自 ProgFeed 数据集（Heickal & Lan 2026，CC BY 4.0），学生身份已去除。"
                  "语法错误的代码已经提前去掉。").font = Font(name="Arial", size=10, color="7F7F7F")


def rules_sheet(ws):
    header(ws, 1, ["拿不准的情况", "我的决定（选哪个知识点，为什么）", "出现在哪些编号"])
    for col, w in zip("ABC", (50, 60, 26)):
        ws.column_dimensions[col].width = w
    for r in range(2, 17):
        put(ws, r, 1, RULES[r - 2] if r - 2 < len(RULES) else None)
        put(ws, r, 2, None, TEXT, INPUT)
        put(ws, r, 3, None, TEXT, INPUT)
        ws.row_dimensions[r].height = 32
    ws.freeze_panes = "A2"


def count(sheet, last):
    return "=COUNTA('%s'!E2:E%d)&\" / %d\"" % (sheet, last, last - 1)


def load_specs(items):
    specs = {}
    for name in {it["exercise"] for it in items}:
        with open(os.path.join(HERE, "exercises", name, "exercise.json"), encoding="utf-8") as f:
            specs[name] = json.load(f)
    return specs


def build30(out, batch):
    """只有一列要填，用自己的话写哪里错。归类规则见 MAPPING.md。"""
    with open(os.path.join(HERE, "sample%s.json" % batch), encoding="utf-8") as f:
        items = json.load(f)["items"]
    wb = Workbook()
    ws = wb.active
    ws.title = "30 份"
    label_sheet(ws, items, load_specs(items), COLS[:4] + [("哪里错了？（写一句话）", 48)])
    wb.save(os.path.join(out, "找错表_30份.xlsx" if batch == "30" else "找错表_第二批30份.xlsx"))
    print("%d 份 -> %s" % (len(items), out))
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] == "--extra" and argv[2] in ("30", "30b"):
        os.makedirs(argv[0], exist_ok=True)
        return build30(argv[0], argv[2])
    if len(argv) != 1:
        print(__doc__)
        return 1
    os.makedirs(argv[0], exist_ok=True)
    with open(os.path.join(HERE, "sample.json"), encoding="utf-8") as f:
        data = json.load(f)
    items = data["items"]
    specs = load_specs(items)
    pilot = [it for it in items if it["set"] == "pilot"]
    main_set = [it for it in items if it["set"] == "main"]
    retest = [it for it in items if it["retest"]]
    random.Random(data["seed"]).shuffle(retest)

    wb = Workbook()
    guide, a, b, rules = wb.active, *[wb.create_sheet(n) for n in ("试标 10 份", "正式 90 份", "规则记录")]
    guide.title = "说明"
    la, lb = label_sheet(a, pilot, specs), label_sheet(b, main_set, specs)
    guide_sheet(guide, [("试标进度", count(a.title, la)), ("正式进度", count(b.title, lb))])
    rules_sheet(rules)
    wb.save(os.path.join(argv[0], "人工标注表.xlsx"))

    wb = Workbook()
    ws = wb.active
    ws.title = "复标 20 份"
    label_sheet(ws, retest, specs)
    wb.save(os.path.join(argv[0], "复标表_20份.xlsx"))
    print("试标 %d，正式 %d，复标 %d -> %s" % (len(pilot), len(main_set), len(retest), argv[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
