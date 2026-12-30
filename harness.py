"""在子进程里运行学生代码（由 grader.py 调用，一般不用直接运行）。

用法: python -I harness.py <学生代码.py> <spec.json>
最后一行输出 @@GRADER_RESULT@@ 加 JSON 结果。
"""
import copy
import io
import json
import math
import signal
import sys
import time
import traceback
from contextlib import redirect_stdout

MARK = "@@GRADER_RESULT@@"
STUDENT_FILE = "student.py"
VARIANT_TIMEOUT = 0.1  # 试修改版时每个测试的时限（秒）
MAX_PRINT = 2000  # 最多保留学生 print 的字符数


class Timeout(BaseException):
    """继承 BaseException，学生的 `except Exception` 抓不到它。"""


def _on_alarm(signum, frame):
    raise Timeout()


class CappedWriter(io.StringIO):
    """只保留前 MAX_PRINT 个字符，防止死循环 print 撑爆内存。"""

    def write(self, s):
        room = MAX_PRINT - self.tell()
        if room > 0:
            super().write(s[:room])
        return len(s)


def run_with_limit(seconds, func, *args):
    signal.signal(signal.SIGALRM, _on_alarm)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return func(*args)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)


def error_info(exc):
    """异常类型、信息，以及学生代码里出错的行号。"""
    line = None
    for frame in traceback.extract_tb(exc.__traceback__):
        if frame.filename == STUDENT_FILE:
            line = frame.lineno
    return {"type": type(exc).__name__, "message": str(exc)[:300], "line": line}


def same(got, expected):
    if isinstance(expected, bool) or isinstance(got, bool):
        return type(got) is type(expected) and got == expected
    if isinstance(expected, float) or isinstance(got, float):
        try:
            return math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9)
        except TypeError:
            return False
    return got == expected


def emit(result):
    sys.__stdout__.write("\n" + MARK + json.dumps(result, ensure_ascii=False) + "\n")
    sys.__stdout__.flush()


def passed_tests(src, spec):
    """一个修改版能过哪些测试（下标）。超时就不再往下试。"""
    ns, ok = {"__name__": "student"}, []
    try:
        with redirect_stdout(CappedWriter()):
            run_with_limit(VARIANT_TIMEOUT, exec, compile(src, STUDENT_FILE, "exec"), ns)
            for i, test in enumerate(spec["tests"]):
                try:
                    got = run_with_limit(VARIANT_TIMEOUT, ns[spec["function"]], *copy.deepcopy(test.get("args", [])))
                    if same(got, test["expected"]):
                        ok.append(i)
                except (Exception, SystemExit):
                    pass
    except (Timeout, Exception, SystemExit):
        pass
    return ok


def try_variants(spec):
    """依次试 spec["variants"] 里的修改版（见 repair.py），返回每个能过哪些测试。"""
    stop = time.monotonic() + spec["budget_seconds"]
    passed = []
    for src in spec["variants"]:
        if time.monotonic() > stop:
            break
        passed.append(passed_tests(src, spec))
    emit({"stage": "variants", "passed": passed})


def main():
    sub_path, spec_path = sys.argv[1], sys.argv[2]
    with open(sub_path, encoding="utf-8") as f:
        src = f.read()
    with open(spec_path, encoding="utf-8") as f:
        spec = json.load(f)
    limit = float(spec.get("timeout_seconds", 1))

    if "variants" in spec:
        try_variants(spec)
        return

    # 1. 能不能解析？
    try:
        code = compile(src, STUDENT_FILE, "exec")
    except SyntaxError as e:  # 也包括 IndentationError
        emit({"stage": "syntax_error",
              "error": {"type": type(e).__name__, "message": e.msg, "line": e.lineno}})
        return

    # 2. 运行整个文件（定义函数；顶层代码也会执行）
    ns = {"__name__": "student"}
    out = CappedWriter()
    try:
        with redirect_stdout(out):
            run_with_limit(limit, exec, code, ns)
    except (Timeout, MemoryError):
        emit({"stage": "load_timeout"})
        return
    except BaseException as e:
        emit({"stage": "load_error", "error": error_info(e)})
        return

    fn = ns.get(spec["function"])
    if not callable(fn):
        emit({"stage": "missing_function"})
        return

    # 3. 逐个跑测试
    results = []
    for i, test in enumerate(spec["tests"]):
        args = copy.deepcopy(test.get("args", []))
        expected = test["expected"]
        out = CappedWriter()
        r = {"index": i, "args": repr(test.get("args", [])), "expected": repr(expected)}
        try:
            with redirect_stdout(out):
                got = run_with_limit(limit, fn, *args)
            r["got"] = repr(got)[:300]
            if same(got, expected):
                r["outcome"] = "passed"
            elif got is None and expected is not None:
                r["outcome"] = "returned_none"
                r["printed_expected"] = str(expected) in out.getvalue()
            else:
                r["outcome"] = "wrong_answer"
        except Timeout:
            r["outcome"] = "timeout"
        except MemoryError:
            # 内存用光，多半是死循环里不停 append：和超时同一类
            r["outcome"] = "timeout"
            r["reason"] = "memory_limit"
        except BaseException as e:
            r["outcome"] = "runtime_error"
            r["error"] = error_info(e)
        if out.getvalue():
            r["printed"] = out.getvalue()[:200]
        results.append(r)

    emit({"stage": "tested", "tests": results})


if __name__ == "__main__":
    main()
