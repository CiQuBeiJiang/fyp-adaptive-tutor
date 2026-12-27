"""判一份提交。

  python3 grade.py --list                    列出所有题目
  python3 grade.py sum_to 我的答案.py         判题，打印中文摘要
  python3 grade.py sum_to 我的答案.py --json  打印完整 JSON（之后喂给 BKT 用）
"""
import json
import sys

import grader

STATUS_CN = {
    "all_passed": "全部通过",
    "partial": "部分通过",
    "all_failed": "全部失败",
    "syntax_error": "语法错误",
    "load_error": "运行文件时就出错",
    "missing_function": "找不到要求的函数",
    "timeout": "超时",
    "crashed": "进程崩溃",
}
OUTCOME_CN = {
    "passed": "通过",
    "wrong_answer": "答案错误",
    "returned_none": "返回 None（缺少 return？）",
    "runtime_error": "运行时错误",
    "timeout": "超时（死循环？）",
}


def print_summary(r):
    print("题目: %s   提交: %s" % (r["exercise"], r["submission"]))
    print("结果: %s（%d/%d 通过）" % (STATUS_CN.get(r["status"], r["status"]), r["passed"], r["total"]))
    if "error" in r:
        e = r["error"]
        print("  %s 第 %s 行: %s" % (e["type"], e["line"], e["message"]))
    for t in r["tests"]:
        line = "  测试 %d %s: %s" % (t["index"] + 1, t["args"], OUTCOME_CN[t["outcome"]])
        if t["outcome"] in ("wrong_answer", "returned_none"):
            line += "  期望 %s，得到 %s" % (t["expected"], t["got"])
        if t["outcome"] == "runtime_error":
            e = t["error"]
            line += "  %s（第 %s 行）: %s" % (e["type"], e["line"], e["message"])
        print(line)
    ev = ", ".join("%s %s=%s" % (k, grader.KC_NAMES.get(k, ""), "对" if v else "错")
                   for k, v in r["kc_evidence"].items())
    if grader.is_other_error(r):
        ev = "（无）非知识点错误：思路对，只是文字拼错或标点抄错"
    print("知识点证据: " + (ev or "（无）"))


def main(argv):
    if "--list" in argv:
        for name in grader.list_exercises():
            spec = grader.load_exercise(name)
            print("%-15s %s  %s" % (name, spec.get("title", ""), " ".join(spec["kcs"])))
        return 0
    args = [a for a in argv if not a.startswith("--")]
    if len(args) != 2:
        print(__doc__)
        return 1
    result = grader.grade(args[0], args[1])
    if "--json" in argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_summary(result)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
