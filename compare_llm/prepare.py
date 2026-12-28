"""从 ProgFeed 取出对照实验要用的提交，写 cases.json。只跑一次，之后固定不变。

  git clone --depth 1 https://github.com/umass-ml4ed/progFeed-dataset-public progfeed
  python3 compare_llm/prepare.py progfeed

比较一（need）：没有 AI 反馈的那一组学生，第一次做对之前的每次出错。
  结果 more = 下一次提交还没改对，next = 下一次就改对了；之后没有再交的去掉。
比较二（hints）：20 份没看过的错误代码，不限组别，每道题尽量 2 份，每个学生最多 1 份。
两个比较都去掉：以前看过的代码（见 seen()）、缺了同文件其他函数才报错的、
用我们的判题器重跑能全过的。

系统的判断（掌握度、帮助等级）也在这里算好并固定，因为试修改版有时限，换一台电脑可能略有不同。
运行时不打印系统的等级和结果的关系，避免提前看到答案。
"""
import ast
import csv
import json
import os
import random
import sys
from collections import Counter, defaultdict

import common

sys.path.insert(0, os.path.join(common.ROOT, "labelling"))
import bkt  # noqa: E402
import policy  # noqa: E402
import sample  # noqa: E402

SEED = 20261228
N_HINTS = 20
PER_EXERCISE = 2
CFG = common.load_json(os.path.join(common.ROOT, "config.json"))


def seen(files):
    """以前的样本。(题目, 代码指纹)"""
    keys = set()
    for name in files:
        for item in common.load_json(os.path.join(common.ROOT, "labelling", name))["items"]:
            keys.add((item["exercise"], sample.fingerprint(item["code"])))
    return keys


def fingerprint(name, code):
    try:
        return (name, sample.fingerprint(code))
    except SyntaxError:
        return (name, code)


def student_code(row):
    """只留被测的函数；有语法错误或找不到函数时原样保留。"""
    try:
        return sample.only_function(row["code_snippet"], row["function_name"]) or row["code_snippet"]
    except SyntaxError:
        return row["code_snippet"]


def read_rows(root, names):
    csv.field_size_limit(10 ** 8)
    by_student = defaultdict(list)
    with open(os.path.join(root, "all_submissions_consolidated.csv"), encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["key"] = r["lab"] + "/" + r["function_name"]
            if r["key"] in names and r["function_changed"] != "False":
                by_student[r["student_id"]].append(r)
    for rows in by_student.values():
        rows.sort(key=lambda r: r["submission_timestamp"])
    return by_student


class Grader:
    """一样的代码只判一次。"""

    def __init__(self, root):
        self.root, self.cache = root, {}

    def grade(self, name, row):
        code = student_code(row)
        if (name, code) not in self.cache:
            self.cache[name, code] = sample.grade_code(name, code)
        return self.cache[name, code]

    def usable(self, name, row):
        result = self.grade(name, row)
        return result["status"] != "all_passed" and not sample.missing_context(result, row, self.root)


def counts(row):
    mask = json.loads(row["testcase_mask"]) if row["testcase_mask"] else None
    if mask:
        return sum(mask), len(mask)
    return (1, 1) if row["status"] == "passed" else (0, 1)


def build_case(row, rows, source, qmatrix, judge):
    """把某次提交变成一个 case：两组都能看到的信息，加上系统自己的判断。"""
    name = source[row["key"]]
    before = [r for r in rows if r["submission_timestamp"] < row["submission_timestamp"]]
    mastery, history = {}, []
    for r in before:
        ex = source.get(r["key"])
        kcs = common.load_spec(ex)["kcs"] if ex else qmatrix[r["key"]]
        passed = r["status"] == "passed"
        if ex and not passed:
            result = judge.grade(ex, r)
            evidence = result["kc_evidence"]
        else:
            evidence = {kc: int(passed) for kc in kcs}
        mastery = bkt.update_all(mastery, evidence, CFG["bkt"])
        n_pass, n_total = counts(r)
        history.append({"exercise": r["function_name"], "kcs": kcs, "passed": passed,
                        "tests_passed": n_pass, "tests_total": n_total})
    result = judge.grade(name, row)
    mastery = bkt.update_all(mastery, result["kc_evidence"], CFG["bkt"])
    failed = 1 + sum(r["key"] == row["key"] and r["status"] != "passed" for r in before)
    return {
        "exercise": name, "student_id": row["student_id"], "submission_timestamp": row["submission_timestamp"],
        "code": student_code(row), "history": history, "failed_attempts": failed, "result": result,
        "mastery": {kc: round(mastery[kc], 4) for kc in result["kc_evidence"]},
        "system_level": policy.choose_level(result, mastery, failed, CFG["help_policy"]),
        "attempts_level": policy.choose_level_attempts_only(result, failed),
    }


def before_first_pass(rows):
    """每道题第一次做对之前的失败提交，连同下一次提交（没有就是 None）。"""
    by_exercise = defaultdict(list)
    for r in rows:
        by_exercise[r["key"]].append(r)
    for seq in by_exercise.values():
        for i, r in enumerate(seq):
            if r["status"] == "passed":
                break
            yield r, seq[i + 1] if i + 1 < len(seq) else None


def rateable(code):
    try:
        ast.parse(code)
    except SyntaxError:
        return False
    return len(code.strip("\n").splitlines()) <= sample.MAX_LINES


def pick_hint_cases(pool, rng):
    """每道题先抽 PER_EXERCISE 份；有的题不够，名额随机给别的题。"""
    chosen, students = [], set()

    def take(rows, limit):
        n = 0
        for r in rows:
            if n < limit and r["student_id"] not in students:
                chosen.append(r)
                students.add(r["student_id"])
                n += 1

    for name in sorted(pool):
        rng.shuffle(pool[name])
        take(pool[name], PER_EXERCISE)
    rest = [r for name in sorted(pool) for r in pool[name] if r not in chosen]
    rng.shuffle(rest)
    take(rest, N_HINTS - len(chosen))
    return chosen


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 1
    if os.path.exists(common.CASES):
        print("cases.json 已经有了，不重新生成（方案规定样本固定）。要重来请先手动删除它。")
        return 1
    root = argv[0]
    qmatrix = {k: v for k, v in common.load_json(os.path.join(common.ROOT, "datasets", "progfeed_qmatrix.json")).items()
               if not k.startswith("_")}
    source = {}
    for name in sorted(os.listdir(os.path.join(common.HERE, "exercises"))):
        source[common.load_spec(name)["progfeed"]] = name
    by_student = read_rows(root, set(qmatrix) | set(source))
    judge = Grader(root)
    old30, old_all = seen(["sample30.json"]), seen(["sample.json", "sample30.json", "sample30b.json"])

    need, pool, dropped, pool_seen = [], defaultdict(list), Counter(), set()
    for student in sorted(by_student):
        rows = by_student[student]
        for row, nxt in before_first_pass(rows):
            if row["key"] not in source:
                continue
            name, code = source[row["key"]], student_code(row)
            fp = fingerprint(name, code)
            if row["ai_feedback_type"] == "no_feedback":
                if nxt is None:
                    dropped["之后没有再交"] += 1
                elif fp in old30:
                    dropped["开发规则时看过"] += 1
                elif not judge.usable(name, row):
                    dropped["重跑能过或缺上下文"] += 1
                else:
                    case = build_case(row, rows, source, qmatrix, judge)
                    case["outcome"] = "next" if nxt["status"] == "passed" else "more"
                    need.append(case)
            if fp not in old_all and fp not in pool_seen and rateable(code) and judge.usable(name, row):
                pool_seen.add(fp)
                pool[name].append(row)

    hints = [build_case(r, by_student[r["student_id"]], source, qmatrix, judge)
             for r in pick_hint_cases(pool, random.Random(SEED))]
    for prefix, cases in (("A", need), ("B", hints)):
        for i, c in enumerate(cases, 1):
            c["id"] = "%s%03d" % (prefix, i)
    common.save_json(common.CASES, {
        "seed": SEED, "source": "ProgFeed (CC BY 4.0), https://github.com/umass-ml4ed/progFeed-dataset-public",
        "need": need, "hints": hints})
    print("比较一：%d 次提交，%d 名学生，%s" % (len(need), len({c["student_id"] for c in need}),
                                       dict(Counter(c["outcome"] for c in need))))
    print("  按题目：%s\n  去掉：%s" % (dict(Counter(c["exercise"] for c in need)), dict(dropped)))
    print("比较二：%d 份，%s" % (len(hints), dict(Counter(c["exercise"] for c in hints))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
