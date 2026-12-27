"""判题器核心：grade(题目文件夹, 学生代码路径) -> 结构化结果 (dict)。

结果里最重要的字段:
  status       整体结果: all_passed / partial / all_failed / syntax_error /
               load_error / missing_function / timeout / crashed
  error_types  出现过的错误类型（见 README）
  tests        每个测试的结果
  diagnosis    知识点是怎么判断出来的: {"by": ..., "kcs": [...], "tried": 试过的修改版数}
               by = rule（错误类型就能定）/ repair（改一处就对，见 repair.py）/ partial_repair（改一处明显变好）/
                    edge_case（只有空列表、0、1 这类输入错）/ other（非知识点错误）/ all（定不下来，怪本题全部）
  kc_evidence  给 BKT 用的证据: {"KC3": 0, ...}，1=答对，0=答错；没写的 KC 不更新
"""
import ast
import json
import os
import re
import subprocess
import sys
import tempfile

import repair

HERE = os.path.dirname(os.path.abspath(__file__))
EXERCISES_DIR = os.path.join(HERE, "exercises")
HARNESS = os.path.join(HERE, "harness.py")
MARK = "@@GRADER_RESULT@@"
REPAIR_BUDGET = 3  # 试修改版的总时限（秒）
ARG_COUNT = re.compile(r"(\w+)\(\) (takes|missing|got an unexpected keyword)")

with open(os.path.join(HERE, "kcs.json"), encoding="utf-8") as _f:
    KC_NAMES = json.load(_f)


# ---------- 题目 ----------

def list_exercises():
    """exercises/ 下每个不以 _ 开头、含 exercise.json 的文件夹就是一道题。"""
    names = []
    for name in sorted(os.listdir(EXERCISES_DIR)):
        if name.startswith(("_", ".")):
            continue
        if os.path.isfile(os.path.join(EXERCISES_DIR, name, "exercise.json")):
            names.append(name)
    return names


def load_exercise(exercise):
    """exercise 可以是题目 id（文件夹名）或文件夹路径。"""
    folder = exercise if os.path.isdir(exercise) else os.path.join(EXERCISES_DIR, exercise)
    with open(os.path.join(folder, "exercise.json"), encoding="utf-8") as f:
        spec = json.load(f)
    spec.setdefault("id", os.path.basename(os.path.normpath(folder)))
    spec.setdefault("timeout_seconds", 1)
    spec["_folder"] = folder
    return spec


# ---------- 运行 ----------

def _limit_resources(cpu_seconds):
    def apply():
        try:
            import resource
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            mem = 512 * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (mem, mem))
        except (ImportError, ValueError, OSError):
            pass  # macOS 有时不支持限制内存，忽略
    return apply


def run_submission(spec, submission_path):
    """在独立子进程里跑学生代码，返回 harness 的原始结果。"""
    n = len(spec["tests"])
    wall = spec["timeout_seconds"] * (n + 1) + 5  # 总超时（兜底）
    with tempfile.TemporaryDirectory() as tmp:
        spec_path = os.path.join(tmp, "spec.json")
        with open(spec_path, "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in spec.items() if not k.startswith("_")}, f)
        cmd = [sys.executable, "-I", HARNESS, os.path.abspath(submission_path), spec_path]
        kwargs = {}
        if os.name == "posix":
            kwargs["preexec_fn"] = _limit_resources(int(wall) + 1)
        try:
            p = subprocess.run(cmd, cwd=tmp, stdin=subprocess.DEVNULL,
                               capture_output=True, text=True, timeout=wall, **kwargs)
        except subprocess.TimeoutExpired:
            return {"stage": "timeout"}
    for line in reversed(p.stdout.splitlines()):
        if line.startswith(MARK):
            return json.loads(line[len(MARK):])
    if "MemoryError" in p.stderr:
        # 内存用光（多半是死循环里不停 append），和死循环同一类，按超时处理
        return {"stage": "timeout", "reason": "memory_limit"}
    return {"stage": "crashed", "stderr": p.stderr[-500:]}


# ---------- 错误 -> 知识点 ----------

def _innermost_block(src, line):
    """出错行所在的最内层 while / for / if。"""
    if line is None:
        return None
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    best = None
    for node in ast.walk(tree):
        if isinstance(node, (ast.While, ast.For, ast.If)):
            end = getattr(node, "end_lineno", node.lineno)
            if node.lineno <= line <= end and (best is None or node.lineno >= best.lineno):
                best = node
    return best


def _keep(kcs, exercise_kcs):
    """只保留本题考的 KC（KC7 例外，所有题都隐含函数）；一个都不剩就怪到本题所有 KC 上。"""
    kept = {k for k in kcs if k in exercise_kcs or k == "KC7"}
    return kept or set(exercise_kcs)


def blame_test(test, spec, src, all_tests=()):
    """一个失败的测试应该算到哪些 KC 上。规则来自《知识点与题目清单》第四节。"""
    ex_kcs = spec["kcs"]
    outcome = test["outcome"]
    if outcome == "returned_none":
        # 所有测试都返回 None -> 真的缺 return（KC7）；
        # 有的测试有返回值 -> 函数有 return，只是某个分支漏了，算本题的知识点
        if any(t["outcome"] != "returned_none" and t.get("got") not in (None, "None")
               for t in all_tests):
            return set(spec["tests"][test["index"]].get("kcs", ex_kcs))
        return {"KC7"}
    if outcome == "wrong_answer":
        return set(spec["tests"][test["index"]].get("kcs", ex_kcs))  # 可以在测试里单独指定
    if outcome == "timeout":                             # 多半是循环停不下来
        if "while" in src:
            return _keep({"KC4"}, ex_kcs)
        return _keep({"KC3"}, ex_kcs)
    if outcome == "runtime_error":
        err = test["error"]
        kcs = set()
        if err["type"] == "IndexError":
            kcs |= {"KC5", "KC6"}
        if err["type"] in ("NameError", "UnboundLocalError", "ZeroDivisionError"):
            return {"KC1"}  # 变量没赋值就用、除以 0：不管本题有没有列 KC1
        if err["type"] == "TypeError" and "'str' object does not support item assignment" in err["message"]:
            return {"KC6"}
        block = _innermost_block(src, err.get("line")) if not kcs else None
        if isinstance(block, ast.While):  # 报错类型看不出来时，才看出错行在哪种语句里
            kcs.add("KC4")
        elif isinstance(block, ast.For):
            kcs.add("KC3")
        elif isinstance(block, ast.If):
            kcs.add("KC2")
        return _keep(kcs, ex_kcs)
    return set(ex_kcs)


def _calls_with_wrong_arguments(test, src):
    """参数个数不对（TypeError: f() takes 1 positional argument but 2 were given），而且 f 是学生写的函数。"""
    if test["outcome"] != "runtime_error" or test["error"]["type"] != "TypeError":
        return False
    m = ARG_COUNT.match(test["error"]["message"])
    return bool(m) and re.search(r"def\s+%s\b" % re.escape(m.group(1)), src) is not None


def _uses_print_value(src):
    """把 print(...) 的返回值（None）拿来用：x = print(...)、return print(...)、append(print(...))。"""
    tree = ast.parse(src)
    alone = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"
               and id(n) not in alone for n in ast.walk(tree))


def _is_edge_case(args):
    """空列表、空字符串、只有一个元素、0 或 1 或负数。"""
    def small(x):
        if isinstance(x, (list, str)):
            return len(x) <= 1
        return isinstance(x, (int, float)) and x <= 1
    return bool(args) and all(small(a) for a in args)


def try_repairs(spec, src, tests):
    """在子进程里试所有"只改一处"的版本。返回 (完全改对的, 改好一部分的, 试过几个)，
    前两个都是 [(知识点, 说明)]。改好一部分 = 原来能过的都还能过，没过的至少多过一半，取多过最多的。"""
    options = repair.candidates(src, tests)
    if not options:
        return [], [], 0
    job = {"function": spec["function"], "tests": spec["tests"], "timeout_seconds": 1,
           "variants": [code for _, _, code in options], "budget_seconds": REPAIR_BUDGET}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "submission.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write(src)
        raw = run_submission(job, path)
    if raw["stage"] != "variants":
        return [], [], 0
    before = {t["index"] for t in tests if t["outcome"] == "passed"}
    n = len(tests)
    runs = [(set(ok), opt[:2]) for ok, opt in zip(raw["passed"], options)]
    if runs and runs[0][1][1] == "text" and len(runs[0][0]) == n:
        return [runs[0][1]], [], len(runs)  # 只改文字就对了，后面的版本是在它上面改的，不算
    full = [opt for ok, opt in runs if len(ok) == n]
    better = [(len(ok), opt) for ok, opt in runs
              if before < ok and repair.reliable(opt) and 2 * (len(ok) - len(before)) >= n - len(before)]
    top = max((k for k, _ in better), default=0)
    return full, [opt for k, opt in better if k == top], len(runs)


def diagnose(status, tests, spec, src):
    """没全过的提交错在哪些知识点。依次试：错误类型 -> 只改一处 -> 边界情况 -> 怪本题全部。"""
    ex_kcs = spec["kcs"]
    if status == "timeout":
        return {"by": "rule", "kcs": sorted(blame_test({"outcome": "timeout"}, spec, src))}
    if status in ("syntax_error", "load_error", "missing_function", "crashed"):
        return {"by": "all", "kcs": sorted(ex_kcs)}
    failed = [t for t in tests if t["outcome"] != "passed"]
    if any(_calls_with_wrong_arguments(t, src) for t in failed) or _uses_print_value(src):
        return {"by": "rule", "kcs": ["KC7"]}
    blamed = set()
    for t in failed:
        blamed |= blame_test(t, spec, src, tests)
    typo_possible = all(t["outcome"] == "wrong_answer" for t in failed)
    if len(blamed) == 1 and not typo_possible:
        return {"by": "rule", "kcs": sorted(blamed)}
    full, part, tried = try_repairs(spec, src, tests)
    edge = len(failed) < len(tests) and all(_is_edge_case(spec["tests"][t["index"]]["args"]) for t in failed)
    if not full and edge:
        return {"by": "edge_case", "kcs": ["KC2"], "tried": tried}
    if full or part:
        fixes = repair.best(full or part)
        kcs = sorted({kc for kc, _ in fixes} - {repair.OTHER})
        if kcs or full:
            return {"by": "other" if not kcs else "repair" if full else "partial_repair", "kcs": kcs,
                    "tried": tried, "edits": sorted({"%s %s" % f for f in fixes})}
    return {"by": "all" if blamed == set(ex_kcs) else "rule", "kcs": sorted(blamed), "tried": tried}


def kc_evidence(status, spec, diagnosis):
    """全对: 本题所有 KC 记 1；没全对: 只把被怪到的 KC 记 0；非知识点错误: 空的，不更新掌握度。"""
    if status == "all_passed":
        return {k: 1 for k in spec["kcs"]}
    return {k: 0 for k in diagnosis["kcs"]}


# ---------- 对外接口 ----------

def is_other_error(result):
    """非知识点错误：代码思路对，只是固定文字拼错或标点抄错。"""
    return (result.get("diagnosis") or {}).get("by") == "other"


def grade(exercise, submission_path):
    spec = load_exercise(exercise)
    with open(submission_path, encoding="utf-8") as f:
        src = f.read()
    raw = run_submission(spec, submission_path)
    stage = raw["stage"]
    tests = raw.get("tests", [])

    if stage == "tested":
        n_pass = sum(t["outcome"] == "passed" for t in tests)
        if n_pass == len(tests):
            status = "all_passed"
        elif n_pass == 0:
            status = "all_failed"
        else:
            status = "partial"
        error_types = sorted({t["outcome"] for t in tests} - {"passed"})
    else:
        status = {"load_timeout": "timeout"}.get(stage, stage)
        n_pass = 0
        error_types = [status]

    diagnosis = None if status == "all_passed" else diagnose(status, tests, spec, src)
    result = {
        "exercise": spec["id"],
        "submission": os.path.basename(submission_path),
        "status": status,
        "passed": n_pass,
        "total": len(spec["tests"]),
        "error_types": error_types,
        "exercise_kcs": spec["kcs"],
        "diagnosis": diagnosis,
        "kc_evidence": kc_evidence(status, spec, diagnosis),
        "tests": tests,
    }
    if "error" in raw:
        result["error"] = raw["error"]
    if "stderr" in raw:
        result["stderr"] = raw["stderr"]
    return result
