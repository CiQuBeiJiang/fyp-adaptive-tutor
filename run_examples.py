"""把每道题的 solution.py 和 buggy/ 里的错误示例都判一遍，检查判题器是否正常。

  python3 run_examples.py

错误示例第一行可以写 "# 预期: wrong_answer"，这里会核对实际结果里有没有这个错误类型。
标准答案应当 all_passed。
"""
import glob
import os
import sys

import grader


def expected_of(path):
    with open(path, encoding="utf-8") as f:
        first = f.readline()
    if "预期:" in first:
        return first.split("预期:")[1].split()[0]
    return None


def main():
    rows, bad = [], 0
    for name in grader.list_exercises():
        folder = os.path.join(grader.EXERCISES_DIR, name)
        files = [os.path.join(folder, "solution.py")]
        files += sorted(glob.glob(os.path.join(folder, "buggy", "*.py")))
        for path in files:
            if not os.path.exists(path):
                continue
            r = grader.grade(name, path)
            want = "all_passed" if path.endswith("solution.py") else expected_of(path)
            got = r["error_types"] or ["all_passed"]
            ok = want is None or want in got
            bad += not ok
            ev = " ".join("%s=%d" % kv for kv in r["kc_evidence"].items())
            rows.append((("OK " if ok else "XX "), name, os.path.basename(path),
                         "%s %d/%d" % (r["status"], r["passed"], r["total"]),
                         ",".join(got), ev))
    widths = [max(len(row[i]) for row in rows) for i in range(6)]
    for row in rows:
        print("  ".join(c.ljust(w) for c, w in zip(row, widths)))
    print("\n共 %d 份提交，%d 份与预期不符" % (len(rows), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
