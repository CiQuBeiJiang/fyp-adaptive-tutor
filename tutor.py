"""自适应辅导系统主流程（命令行版）。

一次提交的流程:
  学生代码 -> 判题器 -> 知识点证据 -> BKT 更新掌握度 -> 规则选帮助等级
  -> 生成提示 -> 防泄露检查 -> 选下一题 -> 保存学生状态

  python3 tutor.py next   alice                 看下一道题
  python3 tutor.py submit alice sum_to ans.py   提交代码（加 --json 看完整记录）
  python3 tutor.py status alice                 看掌握度
  python3 tutor.py reset  alice                 清空这个学生
"""
import datetime
import json
import os
import sys

import bkt
import grader
import guardrail
import hints
import policy
import selector
import store

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, "config.json"), encoding="utf-8") as _f:
    CFG = json.load(_f)
KC_IDS = list(grader.KC_NAMES)


def load_student(student_id):
    return store.load(student_id, KC_IDS, CFG["bkt"]["p_init"])


def next_exercise(student, use_learner_model=True):
    if student.get("current") and student["current"] not in student["passed"]:
        return student["current"]          # 当前题没过就继续做
    if use_learner_model:
        nxt = selector.next_exercise(student, CFG["mastery_threshold"])
    else:
        nxt = selector.next_in_order(student)
    student["current"] = nxt
    return nxt


DEFAULT_OPTIONS = {
    "use_learner_model": True,   # False: 帮助等级只看错了几次，选题按固定顺序（对照组）
    "use_guardrail": True,       # False: 不做防泄露替换（对照组；仍然记录有没有泄露）
}


def process(student, spec, code, result, generator, options=None):
    """一次提交的核心流程（不读写文件，模拟学生也用它）。会修改 student，返回本次记录。"""
    opts = dict(DEFAULT_OPTIONS, **(options or {}))
    exercise_id = spec["id"]

    # 2. BKT 更新（对照组也照样记录 BKT，只是不用它做决定）
    before = dict(student["mastery"])
    passed = result["status"] == "all_passed"
    evidence = dict(result["kc_evidence"])
    if passed and CFG.get("kc7_credit_on_pass", True) and "KC7" in student["mastery"]:
        # 全部测试通过 = 函数确实 return 了正确的值，算 KC7 的一次正确证据。
        # 以前没有这一步，KC7 只会收到错的证据，估计值永远上不去（2026-12-30 改；false 可还原旧行为）。
        evidence.setdefault("KC7", 1)
    student["mastery"] = bkt.update_all(before, evidence, CFG["bkt"])
    student["attempts"][exercise_id] = student["attempts"].get(exercise_id, 0) + 1
    if passed and exercise_id not in student["passed"]:
        student["passed"].append(exercise_id)
    failed_attempts = sum(1 for h in student["history"]
                          if h["exercise"] == exercise_id and h["status"] != "all_passed") + (0 if passed else 1)

    # 3. 选帮助等级
    if opts["use_learner_model"]:
        level = policy.choose_level(result, student["mastery"], failed_attempts, CFG["help_policy"])
    else:
        level = policy.choose_level_attempts_only(result, failed_attempts)

    # 4. 生成提示  5. 防泄露
    hint, guard = None, None
    if level:
        hint = generator.generate(level, spec, result, code)
        safe, reason = guardrail.check(hint, spec, level, code)
        guard = {"safe": safe, "reason": reason, "backend": generator.name, "replaced": False}
        if not safe and opts["use_guardrail"]:
            template = hints.TemplateHints(CFG.get("hint_prompt", hints.DEFAULT_PROMPT))
            hint = template.generate(level, spec, result, code)
            if not guardrail.check(hint, spec, level, code)[0]:
                hint = template.generate("retry", spec, result, code)
            guard["replaced"] = True

    # 6. 选下一题
    student["current"] = None if passed else exercise_id
    nxt = next_exercise(student, opts["use_learner_model"])

    record = {
        "time": datetime.datetime.now().isoformat(timespec="seconds"),
        "exercise": exercise_id,
        "attempt": student["attempts"][exercise_id],
        "status": result["status"],
        "error_types": result["error_types"],
        "passed_tests": "%d/%d" % (result["passed"], result["total"]),
        "diagnosis": (result["diagnosis"] or {}).get("by"),  # 不存具体改法，那会透露答案
        "kc_evidence": evidence,
        "mastery_before": {k: round(before[k], 3) for k in evidence},
        "mastery_after": {k: round(student["mastery"][k], 3) for k in evidence},
        "tests": [{"args": t["args"], "expected": t["expected"], "got": t.get("got"),
                   "outcome": t["outcome"], "error": t.get("error")} for t in result["tests"]],
        "error": result.get("error"),
        "help_level": level,
        "hint": hint,
        "guardrail": guard,
        "next_exercise": nxt,
    }
    student["history"].append(record)
    return record


def submit(student_id, exercise_id, code_path, generator=None, options=None):
    """命令行用：读学生状态 -> 判题 -> process -> 保存。"""
    generator = generator or hints.get_generator(CFG)
    student = load_student(student_id)
    spec = grader.load_exercise(exercise_id)
    with open(code_path, encoding="utf-8") as f:
        code = f.read()
    result = grader.grade(exercise_id, code_path)   # 1. 判题
    record = process(student, spec, code, result, generator, options)
    store.save(student)
    return record


# ---------- 命令行显示 ----------

def show_exercise(name):
    if name is None:
        print("All knowledge components mastered (or no exercises left). Well done!")
        return
    spec = grader.load_exercise(name)
    print("Next exercise: %s  [%s]" % (name, " ".join(spec["kcs"])))
    print("  " + spec["description"])


def show_record(r):
    print("Result: %s (%s tests passed)" % (r["status"], r["passed_tests"]))
    for kc in r["kc_evidence"]:
        print("  %s %-14s mastery %.2f -> %.2f" % (kc, grader.KC_NAMES[kc],
                                                    r["mastery_before"][kc], r["mastery_after"][kc]))
    if r["diagnosis"] == "other":
        print("  Not a knowledge problem (spelling or punctuation in the output text): mastery unchanged")
    if r["hint"]:
        flag = "" if r["guardrail"]["safe"] else "  (guardrail replaced an unsafe hint)"
        print("Hint [%s]%s:\n  %s" % (r["help_level"], flag, r["hint"].replace("\n", "\n  ")))
    show_exercise(r["next_exercise"])


def show_status(student):
    print("Student: %s   passed: %s" % (student["id"], ", ".join(student["passed"]) or "-"))
    for kc, p in student["mastery"].items():
        bar = "#" * int(p * 20)
        mark = "  mastered" if p >= CFG["mastery_threshold"] else ""
        print("  %s %-14s %.2f %-20s%s" % (kc, grader.KC_NAMES[kc], p, bar, mark))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    cmd, sid = argv[0], argv[1]
    if cmd == "next":
        s = load_student(sid)
        show_exercise(next_exercise(s))
        store.save(s)
    elif cmd == "submit" and len(argv) >= 4:
        r = submit(sid, argv[2], argv[3])
        print(json.dumps(r, ensure_ascii=False, indent=2) if "--json" in argv else "", end="")
        if "--json" not in argv:
            show_record(r)
    elif cmd == "status":
        show_status(load_student(sid))
    elif cmd == "reset":
        store.reset(sid)
        print("Reset %s" % sid)
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
