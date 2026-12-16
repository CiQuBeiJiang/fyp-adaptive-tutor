"""选下一道题。

规则: 在还没通过的题里，
  1. 只考虑至少有一个"未掌握"知识点（掌握度 < mastery_threshold）的题
  2. 优先选未掌握知识点最少的题（一次只引入一个新难点）
  3. 一样多时，选这些未掌握知识点平均掌握度最低的
  4. 再一样时，按题目 json 里的 "order"（没有就按文件夹名）
所有知识点都掌握了，或者题都做完了，就返回 None。
"""
import grader


def next_exercise(student, threshold):
    candidates = []
    for name in grader.list_exercises():
        if name in student["passed"]:
            continue
        spec = grader.load_exercise(name)
        weak = [kc for kc in spec["kcs"] if student["mastery"].get(kc, 0) < threshold]
        if not weak:
            continue
        avg = sum(student["mastery"].get(kc, 0) for kc in weak) / len(weak)
        candidates.append((len(weak), avg, spec.get("order", 999), name))
    if not candidates:
        return None
    return min(candidates)[3]


def next_in_order(student):
    """对照组：不看掌握度，按 order / 文件夹名的固定顺序做下一道没过的题。"""
    names = grader.list_exercises()
    names.sort(key=lambda n: (grader.load_exercise(n).get("order", 999), n))
    for name in names:
        if name not in student["passed"]:
            return name
    return None
