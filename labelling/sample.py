"""从 ProgFeed 抽约 100 份真实错误代码，写 labelling/sample.json（人工标注的样本清单）。

  git clone --depth 1 https://github.com/umass-ml4ed/progFeed-dataset-public progfeed
  python3 labelling/sample.py progfeed
  python3 labelling/sample.py progfeed --extra 30     # 30 份只写哪里错的，写 sample30.json
  python3 labelling/sample.py progfeed --extra 30b    # 改判题规则后检验用的 30 份，写 sample30b.json

抽样规则：
1. 只看原数据里 failed 的提交，而且用我们的判题器重跑也确实没全过
   （原数据的 failed 有时是同一文件里别的函数出错造成的，这份函数本身没问题）。
2. 只留被测的那个函数，去掉语法错误（系统对语法错误本来就不定位知识点），去掉缺了同文件其他函数/变量才报错的。
3. 只差变量名、空格、注释的代码算同一份，只留一份。
4. 超过 30 行的不要（Excel 一格放不下）。
5. 每道题按 QUOTA 随机抽；同一个学生同一道题最多 1 份，全部加起来最多 2 份。
6. 随机种子固定，重跑结果一样。
sample.json 里不写系统的判断，避免标注前看到。
"""
import ast
import csv
import json
import os
import random
import sys
import tempfile
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import grader  # noqa: E402

EXDIR = os.path.join(HERE, "exercises")
SEED = 20261224
N_PILOT = 10
N_RETEST = 20
MAX_LINES = 30
QUOTA = {"is_prime": 14, "is_zigzag": 12, "average_scores": 14, "get_names": 11, "count_strings": 9,
         "classify_by_edges": 9, "classify_by_angles": 9, "delete_task": 7, "move_task": 8,
         "combine_lists": 7}
MAX_LINES30 = 20
QUOTA30 = {"is_prime": 5, "is_zigzag": 4, "average_scores": 4, "get_names": 4, "count_strings": 3,
           "classify_by_edges": 2, "classify_by_angles": 3, "delete_task": 1, "move_task": 2,
           "combine_lists": 2}
# 第二批：count_strings 没有没用过的样本了，名额分给别的题
QUOTA30B = dict(QUOTA30, is_zigzag=5, average_scores=5, get_names=5)
del QUOTA30B["count_strings"]


class Rename(ast.NodeTransformer):
    """把名字按出现顺序换成 v0, v1...，用来判断两份代码是不是只差变量名。"""

    def __init__(self):
        self.names = {}

    def new(self, name):
        return self.names.setdefault(name, "v%d" % len(self.names))

    def visit_Name(self, node):
        if node.id not in dir(__builtins__):
            node.id = self.new(node.id)
        return node

    def visit_arg(self, node):
        node.arg = self.new(node.arg)
        node.annotation = None
        return node


def fingerprint(code):
    return ast.dump(Rename().visit(ast.parse(code)))


def only_function(code, name):
    """有的截取片段后面还带着老师给的测试语句，只留这个函数本身。"""
    for n in ast.parse(code).body:
        if isinstance(n, ast.FunctionDef) and n.name == name:
            return "\n".join(code.splitlines()[n.lineno - 1:n.end_lineno])
    return None


def top_level_names(path):
    try:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef)):
            names.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            names |= {(a.asname or a.name).split(".")[0] for a in n.names}
    for n in tree.body:
        if isinstance(n, ast.Assign):
            names |= {t.id for t in n.targets if isinstance(t, ast.Name)}
    return names


def grade_code(name, code):
    folder = os.path.join(EXDIR, name)
    with open(os.path.join(folder, "exercise.json"), encoding="utf-8") as f:
        wrapper = json.load(f)["wrapper"]
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "submission.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(code.rstrip() + "\n" + wrapper)
        return grader.grade(folder, path)


def missing_context(result, row, root):
    """NameError 的名字其实在学生原文件里有定义：是截取函数造成的，不是学生的错。"""
    missing = {t["error"]["message"].split("'")[1] for t in result["tests"]
               if t["outcome"] == "runtime_error" and t["error"]["type"] == "NameError"
               and "'" in t["error"]["message"]}
    if not missing:
        return False
    path = os.path.join(root, "all_labs", row["lab"], row["student_id"],
                        row["submission_timestamp"], row["source_file"])
    return bool(missing & top_level_names(path))


def candidates(root):
    source = {}
    for name in QUOTA:
        with open(os.path.join(EXDIR, name, "exercise.json"), encoding="utf-8") as f:
            source[json.load(f)["progfeed"]] = name
    csv.field_size_limit(10 ** 8)
    pool, stats, seen = defaultdict(list), defaultdict(Counter), set()
    with open(os.path.join(root, "all_submissions_consolidated.csv"), encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f)
                if r["status"] == "failed" and r["lab"] + "/" + r["function_name"] in source]
    for r in rows:
        name = source[r["lab"] + "/" + r["function_name"]]
        code, st = r["code_snippet"], stats[name]
        st["failed"] += 1
        try:
            ast.parse(code)
        except SyntaxError:
            st["syntax_error"] += 1
            continue
        code = only_function(code, r["function_name"])
        if code is None:
            st["no_function"] += 1
            continue
        fp = (name, fingerprint(code))
        if len(code.strip("\n").split("\n")) > MAX_LINES:
            st["too_long"] += 1
            continue
        if fp in seen:
            st["duplicate"] += 1
            continue
        seen.add(fp)
        res = grade_code(name, code)
        if res["status"] == "all_passed":
            st["passes_here"] += 1
            continue
        if missing_context(res, r, root):
            st["missing_context"] += 1
            continue
        st["usable"] += 1
        pool[name].append({
            "exercise": name, "student_id": r["student_id"], "lab": r["lab"],
            "submission_timestamp": r["submission_timestamp"], "code": code,
            "failed_tests": [t for t in res["tests"] if t["outcome"] != "passed"],
            "tests_total": res["total"], "status": res["status"]})
    return pool, stats


# 批次: (编号字母, 种子, 每题份数, 不能重复的旧样本)
BATCHES = {"30": ("N", SEED + 1, QUOTA30, ["sample.json"]),
           "30b": ("P", SEED + 2, QUOTA30B, ["sample.json", "sample30.json"])}


def extra(root, batch):
    """再抽 30 份 -> sample<批次>.json。不和旧样本重复：代码不同，
    而且同一个学生的同一道题也不再出现。每个学生最多 1 份，代码不超过 20 行。"""
    letter, seed, quota, previous = BATCHES[batch]
    old = []
    for name in previous:
        with open(os.path.join(HERE, name), encoding="utf-8") as f:
            old += json.load(f)["items"]
    old_code = {(c["exercise"], fingerprint(c["code"])) for c in old}
    old_pair = {(c["exercise"], c["student_id"]) for c in old}
    pool, _ = candidates(root)
    rng, used, items = random.Random(seed), set(), []
    for name in sorted(quota, key=lambda n: len(pool[n])):
        rng.shuffle(pool[name])
        got = 0
        for c in pool[name]:
            s = c["student_id"]
            if (got == quota[name] or s in used or (name, s) in old_pair
                    or (name, fingerprint(c["code"])) in old_code
                    or len(c["code"].splitlines()) > MAX_LINES30):
                continue
            items.append(c)
            used.add(s)
            got += 1
        if got < quota[name]:
            print("%s 只抽到 %d 份" % (name, got))
    order = {n: i for i, n in enumerate(quota)}
    items.sort(key=lambda c: order[c["exercise"]])
    for i, c in enumerate(items, 1):
        c["id"] = "%s%03d" % (letter, i)
    with open(os.path.join(HERE, "sample%s.json" % batch), "w", encoding="utf-8") as f:
        json.dump({"seed": seed, "source": "ProgFeed (Heickal & Lan 2026), CC BY 4.0",
                   "items": items}, f, ensure_ascii=False, indent=1)
    print("共 %d 份，%d 名学生" % (len(items), len(used)))
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] == "--extra" and argv[2] in BATCHES:
        return extra(argv[0], argv[2])
    if len(argv) != 1:
        print(__doc__)
        return 1
    pool, stats = candidates(argv[0])
    rng = random.Random(SEED)
    per_student, chosen = Counter(), []
    for name in sorted(QUOTA, key=lambda n: len(pool[n])):  # 候选少的题先抽
        rng.shuffle(pool[name])
        got, used = [], set()
        for c in pool[name]:
            s = c["student_id"]
            if len(got) < QUOTA[name] and s not in used and per_student[s] < 2:
                got.append(c)
                used.add(s)
                per_student[s] += 1
        chosen += got
        print("%-20s 抽到 %2d/%2d  %s" % (name, len(got), QUOTA[name], dict(stats[name])))
    rng.shuffle(chosen)
    # 试标的 10 份：每道题各 1 份
    pilot = [next(c for c in chosen if c["exercise"] == n) for n in QUOTA][:N_PILOT]
    rest = [c for c in chosen if not any(c is p for p in pilot)]
    order = {n: i for i, n in enumerate(QUOTA)}
    rest.sort(key=lambda c: order[c["exercise"]])  # 同一道题排在一起，不用来回换题
    items = pilot + rest
    for i, c in enumerate(items, 1):
        c["id"] = "S%03d" % i
        c["set"] = "pilot" if i <= len(pilot) else "main"
        c["retest"] = False
    for c in rng.sample(items[len(pilot):], N_RETEST):
        c["retest"] = True
    with open(os.path.join(HERE, "sample.json"), "w", encoding="utf-8") as f:
        json.dump({"seed": SEED, "source": "ProgFeed (Heickal & Lan 2026), CC BY 4.0",
                   "items": items}, f, ensure_ascii=False, indent=1)
    print("共 %d 份（试标 %d），%d 名学生" % (len(items), len(pilot), len(per_student)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
