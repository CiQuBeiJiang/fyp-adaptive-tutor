"""防泄露检查：提示里不能出现标准答案。

检查两件事:
  1. 提示里出现完整函数定义（def 函数名 ... return）-> 泄露
  2. 标准答案里的"关键行"原样出现在提示里（忽略空格）-> 泄露
     关键行 = 除 def 行以外的代码行；partial_code 等级允许出现 for/while/if 这些结构行
"""
import os
import re

STRUCTURE = re.compile(r"^(for|while|if|elif|else)\b")
# 太普通、不算泄露的行：return True / return 0 / return result / break / pass 之类。
# 不排除的话，"should return False" 这种正常的反馈也会被误判成泄露。
TRIVIAL = re.compile(r"^(return|break|continue|pass)(\s+[\w.\"'\[\]{}()-]*)?$")


def _norm(s):
    return re.sub(r"\s+", "", s)


def _key_lines(spec, level):
    path = os.path.join(spec["_folder"], "solution.py")
    if not os.path.exists(path):
        return []
    lines = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or s.startswith("def "):
                continue
            if level == "partial_code" and STRUCTURE.match(s):
                continue
            if TRIVIAL.match(s):
                continue
            if len(_norm(s)) >= 6:   # 太短的（比如 else:）不算
                lines.append(_norm(s))
    return lines


def check(hint, spec, level):
    """返回 (是否安全, 原因)。"""
    full_def = r"def\s+%s\s*\(.*?\n\s+return\b" % re.escape(spec["function"])
    if re.search(full_def, hint, re.DOTALL):
        return False, "hint contains a full function definition"
    flat = _norm(hint)
    for line in _key_lines(spec, level):
        if line in flat:
            return False, "hint contains a line of the reference solution"
    return True, "ok"
