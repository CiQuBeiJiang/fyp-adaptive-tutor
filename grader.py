"""判题器核心：grade(题目文件夹, 学生代码路径) -> 结构化结果 (dict)。

结果里最重要的字段:
  status       整体结果: all_passed / partial / all_failed / syntax_error /
               load_error / missing_function / timeout / crashed
  error_types  出现过的错误类型（见 README）
  tests        每个测试的结果
  kc_evidence  给 BKT 用的证据: {"KC3": 0, ...}，1=答对，0=答错；没写的 KC 不更新
"""
import ast
import json
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
EXERCISES_DIR = os.path.join(HERE, "exercises")
HARNESS = os.path.join(HERE, "harness.py")
MARK = "@@GRADER_RESULT@@"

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
            kcs.add("KC1")
        block = _innermost_block(src, err.get("line")) if not kcs else None
        if isinstance(block, ast.While):  # 报错类型看不出来时，才看出错行在哪种语句里
            kcs.add("KC4")
        elif isinstance(block, ast.For):
            kcs.add("KC3")
        elif isinstance(block, ast.If):
            kcs.add("KC2")
        return _keep(kcs, ex_kcs)
    return set(ex_kcs)


def kc_evidence(status, tests, spec, src):
    """全对: 本题所有 KC 记 1；语法错误等: 全部记 0；部分错: 只把被怪到的 KC 记 0。"""
    ex_kcs = spec["kcs"]
    if status == "all_passed":
        return {k: 1 for k in ex_kcs}
    if status in ("syntax_error", "load_error", "missing_function", "timeout", "crashed"):
        return {k: 0 for k in ex_kcs}
    blamed = set()
    for t in tests:
        if t["outcome"] != "passed":
            blamed |= blame_test(t, spec, src, tests)
    return {k: 0 for k in sorted(blamed)}


# ---------- 对外接口 ----------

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

    result = {
        "exercise": spec["id"],
        "submission": os.path.basename(submission_path),
        "status": status,
        "passed": n_pass,
        "total": len(spec["tests"]),
        "error_types": error_types,
        "exercise_kcs": spec["kcs"],
        "kc_evidence": kc_evidence(status, tests, spec, src),
        "tests": tests,
    }
    if "error" in raw:
        result["error"] = raw["error"]
    if "stderr" in raw:
        result["stderr"] = raw["stderr"]
    return result
