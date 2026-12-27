"""防泄露检查：提示里不能出现标准答案。

检查两件事:
  1. 提示里出现完整可运行的函数定义（def 函数名 ... return，而且没有用 ... 挖空）-> 泄露
     partial_code 等级的骨架本来就是 def + 挖空的语句，所以只要有 ... 占位就不算。
  2. 标准答案里的"关键行"原样出现在提示里（忽略空格）-> 泄露
     关键行 = 除 def 行以外的代码行，但不算这些：
       - partial_code 等级允许的结构行（for / while / if ...）
       - 太普通的行（return True、break 之类）
       - 学生自己代码里已经写了的行（引用学生自己的代码不算泄露）
"""
import os
import re

STRUCTURE = re.compile(r"^(for|while|if|elif|else)\b")
# 太普通、不算泄露的行：return True / return 0 / return result / break / pass 之类。
# 不排除的话，"should return False" 这种正常的反馈也会被误判成泄露。
TRIVIAL = re.compile(r"^(return|break|continue|pass)(\s+[\w.\"'\[\]{}()-]*)?$")


def _norm(s):
    return re.sub(r"\s+", "", s)


def _key_lines(spec, level, student_code=""):
    path = os.path.join(spec["_folder"], "solution.py")
    if not os.path.exists(path):
        return []
    own = {_norm(l) for l in student_code.splitlines() if l.strip()}
    lines = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("def "):
                continue
            if level == "partial_code" and STRUCTURE.match(s):
                continue
            if TRIVIAL.match(s) or _norm(s) in own:
                continue
            if len(_norm(s)) >= 6:   # 太短的（比如 else:）不算
                lines.append(_norm(s))
    return lines


def _full_definitions(hint, func):
    """找出提示里 def func(...) 开头的代码块，返回没有 ... 占位的那些。"""
    found = []
    lines = hint.splitlines()
    for i, line in enumerate(lines):
        if re.match(r"\s*def\s+%s\s*\(" % re.escape(func), line):
            indent = len(line) - len(line.lstrip())
            body = []
            for nxt in lines[i + 1:]:
                if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= indent:
                    break
                body.append(nxt)
            text = "\n".join(body)
            if re.search(r"\breturn\b", text) and "..." not in text:
                found.append(text)
    return found


def check(hint, spec, level, student_code=""):
    """返回 (是否安全, 原因)。student_code 可选：传了就不把学生自己写过的行算作泄露。"""
    if _full_definitions(hint, spec["function"]):
        return False, "hint contains a complete function definition"
    flat = _norm(hint)
    for line in _key_lines(spec, level, student_code):
        if line in flat:
            return False, "hint contains a line of the reference solution"
    return True, "ok"
