"""生成 labelling/exercises/<题目>/exercise.json：人工标注用到的 10 道 ProgFeed 原题。

  python3 labelling/make_exercises.py

和 exercises/ 里给学生用的题库分开放，不影响选题和模拟。题目要求和测试取自 ProgFeed 的
autograders/（Heickal & Lan 2026, CC BY 4.0）。kcs 是系统判断时用的候选知识点，在人工标注开始前就定死，
标注结束后不能为了提高一致率再改。
"""
import json
import os

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "exercises")

TASKS = ["Homework", "Buy groceries", "1234567890", "task_with_underscores", "MixedCASEtask"]


def deleted(tasks, t):
    rest = [x for x in tasks if x != t]
    return "Task successfully deleted. %d tasks remaining." % len(rest)


def moved(tasks, i, j):
    return "Task '%s' successfully moved to index %d" % (tasks[i], j)


def weighted(rows):
    w = {0: 1, 1: 0.9, 2: 0.75, 3: 0.5}
    return [round(sum(g * w.get(late, 0) for g, late in r) / len(r), 2) for r in rows]


# 有的原题除了返回值还检查别的东西（列表有没有真的改、大小写不敏感、小数误差），
# 用一小段 _check 包一层，接在学生代码后面再判。学生代码本身不改。
LIST_CHECK = '''
def _check(tasks, *args):
    before = list(tasks)
    r = {fn}(tasks, *args)
    want = _expected_list(before, *args)
    if r is None or tasks == want:
        return r
    return {{"returned": r, "list_after": tasks}}
'''
DELETE_WANT = '''
def _expected_list(before, t):
    return [x for x in before if x != t]
'''
MOVE_WANT = '''
def _expected_list(before, i, j):
    before.insert(j, before.pop(i))
    return before
'''
LOWER_CHECK = '''
def _check(a, b, c):
    r = {fn}(a, b, c)
    return r.lower() if isinstance(r, str) else r
'''
ROUND_CHECK = '''
def _check(scores):
    r = {fn}([[tuple(x) for x in student] for student in scores])
    if isinstance(r, list):
        return [round(x, 2) if isinstance(x, float) else x for x in r]
    return r
'''

names = [(["Alice"], ["Smith"]), (["Bob", "Carol"], ["Jones"]), (["John"], ["Doe", "Lee"]),
         (["Ann", "Ben"], ["Clark", "Davis"]), (["X", "Y", "Z"], ["A", "B"])]
scores = [
    [[[100, 0], [80, 0], [90, 0]]],
    [[[100, 1], [80, 1], [60, 1]]],
    [[[100, 0], [80, 1], [60, 2], [40, 3]]],
    [[[100, 0], [50, 1], [0, 2]], [[90, 0], [70, 0], [50, 1], [30, 3]]],
    [[[100, 4], [50, 4], [75, 0]]],
    [[[100, 0], [100, 0], [100, 0]], [[10, 3], [20, 3], [30, 3]]],
]

EX = {
    "is_prime": dict(
        source="lab05/is_prime", kcs=["KC4", "KC2", "KC1"], title="判断质数",
        zh="写 is_prime(n)：n 是质数返回 True，否则返回 False。原题要求用 while 循环，从 2 检查到 int(n**0.5)（两头都包含），能整除就直接返回 False；循环结束都没找到因数就返回 True。",
        # 原题还有两个 3 亿以上的大数，只考效率，这里不用
        tests=[([n], e) for n, e in [(2, True), (3, True), (4, False), (5, True), (25, False),
                                     (97, True), (100, False), (7919, True)]]),
    "is_zigzag": dict(
        source="lab05/is_zigzag", kcs=["KC3", "KC5", "KC2"], title="判断锯齿列表",
        zh="写 is_zigzag(nums)：除了第一个和最后一个，每个数都要比左右两个邻居都大、或者都小（严格），满足返回 True，否则 False。不到 3 个数的列表返回 True。原题要求用 for 循环。",
        tests=[([a], e) for a, e in [([], True), ([5], True), ([1, 2], True), ([1, 3, 2], True),
                                     ([3, 1, 4, 4, 5], False), ([1, 3, 2, 4, 3], True),
                                     ([10, 5, 10, 5, 10], True), ([1, 2, 3, 4], False),
                                     ([4, 3, 2, 1], False), ([1, 4, 2, 6, 3, 7], True)]]),
    "count_strings": dict(
        source="lab05/count_strings", kcs=["KC3", "KC5", "KC6", "KC2"], title="统计长字符串个数",
        zh="写 count_strings(words, n)：用 for 循环数一数列表里有几个字符串的长度至少是 n，返回个数。不要 print。",
        tests=[([a, n], e) for a, n, e in [([], 0, 0), ([], 5, 0), (["a"], 0, 1), (["a"], 1, 1),
                                           (["a"], 2, 0), (["ab", "c", "def", "ghij"], 2, 3),
                                           (["ab", "c", "def", "ghij"], 4, 1),
                                           (["", "a", "bb", "ccc"], 1, 3),
                                           (["xyz", "pqrs", "t", ""], 3, 2)]]),
    "average_scores": dict(
        source="lab06/average_scores", kcs=["KC3", "KC5", "KC2", "KC1"], title="带迟交扣分的平均分",
        zh="写 average_scores(data)：data 里每个小列表是一个学生的作业，每份作业是 (分数, 迟交天数)。迟交 0/1/2/3 天分别得 100%/90%/75%/50%，4 天及以上 0 分。返回一个列表，里面是每个学生扣分后的平均分。不要 print。",
        wrap=ROUND_CHECK, tuples=True, tests=[([s], weighted(s)) for s in scores]),
    "get_names": dict(
        source="lab06/get_names", kcs=["KC3", "KC5", "KC6"], title="姓名组合",
        zh="写 get_names(first_names, last_names)：用嵌套 for 循环，把每个名和每个姓拼成“名 姓”（中间一个空格），按顺序放进新列表并返回。不要 print。",
        tests=[([a, b], [x + " " + y for x in a for y in b]) for a, b in names]),
    "classify_by_edges": dict(
        source="lab03/classify_by_edges", kcs=["KC2"], title="按边长分类三角形",
        zh="写 classify_by_edges(a, b, c)，已知 a<=b<=c。先查能不能组成三角形：a+b<=c 返回 \"invalid\"；三边相等返回 \"equilateral\"；只有两边相等返回 \"isosceles\"；都不等返回 \"scalene\"。大小写不要紧。",
        wrap=LOWER_CHECK,
        tests=[(list(a), e) for a, e in [((3, 3, 3), "equilateral"), ((5, 5, 8), "isosceles"),
                                         ((6, 8, 10), "scalene"), ((2, 3, 4), "scalene"),
                                         ((1, 2, 3), "invalid"), ((10, 20, 30), "invalid"),
                                         ((100, 100, 150), "isosceles"), ((50, 60, 70), "scalene"),
                                         ((200, 200, 200), "equilateral")]]),
    "classify_by_angles": dict(
        source="lab03/classify_by_angles", kcs=["KC2", "KC1"], title="按角分类三角形",
        zh="写 classify_by_angles(a, b, c)，已知 a<=b<=c。a+b<=c 返回 \"invalid\"；否则比较 c² 和 a²+b²：相等返回 \"right\"，c² 更大返回 \"obtuse\"，c² 更小返回 \"acute\"。大小写不要紧。",
        wrap=LOWER_CHECK,
        tests=[(list(a), e) for a, e in [((3, 4, 5), "right"), ((5, 12, 13), "right"),
                                         ((3, 3, 4), "acute"), ((8, 15, 17), "right"),
                                         ((10, 10, 15), "obtuse"), ((2, 3, 4), "obtuse"),
                                         ((1, 2, 3), "invalid"), ((50, 60, 70), "acute")]]),
    "delete_task": dict(
        source="lab02/delete_task", kcs=["KC5", "KC6"], title="待办清单：删除任务",
        zh="写 delete_task(to_do_list, task)：把 task 从列表里真的删掉，然后返回字符串，格式必须一字不差（包括句号）：Task successfully deleted. N tasks remaining.（N 是删除后剩下的任务数）",
        wrap=DELETE_WANT + LIST_CHECK,
        tests=[([TASKS, t], deleted(TASKS, t)) for t in (TASKS[0], TASKS[2], TASKS[4])]),
    "move_task": dict(
        source="lab02/move_task", kcs=["KC5", "KC6"], title="待办清单：移动任务",
        zh="写 move_task(to_do_list, from_index, to_index)：把 from_index 位置的任务移到 to_index，其他任务顺序不变，然后返回字符串，格式必须一字不差（结尾没有句号）：Task 'T' successfully moved to index J（T 是任务内容，两边有单引号；J 是新位置）",
        wrap=MOVE_WANT + LIST_CHECK,
        tests=[([TASKS, i, j], moved(TASKS, i, j)) for i, j in [(0, 4), (2, 0), (1, 1), (3, 1)]]),
    "combine_lists": dict(
        source="pre-lab03/combine_lists", kcs=["KC5"], title="合并列表",
        zh="写 combine_lists(a, b)：去掉 a 最中间的元素（a 的长度一定是奇数），再把 b 的第一个元素放到最前面、b 的最后一个元素放到最后面，返回得到的列表。例如 [1,2,3] 和 [4,5,6,7] 得到 [4,1,3,7]。",
        tests=[([a, b], e) for a, b, e in [
            ([1, 2, 3], [4, 5, 6, 7], [4, 1, 3, 7]), ([1, 2, 3, 4, 5], [4, 5, 6, 7], [4, 1, 2, 4, 5, 7]),
            ([10], [1, 2, 3], [1, 3]), ([5, 6, 7], [9, 8], [9, 5, 7, 8]), ([42], [99], [99, 99])]]),
}


def main():
    for name, e in EX.items():
        spec = {
            "id": name, "title": e["title"], "zh": e["zh"], "kcs": e["kcs"],
            "function": "_check" if "wrap" in e else name, "student_function": name,
            "wrapper": e["wrap"].format(fn=name) if "wrap" in e and "{fn}" in e["wrap"] else "",
            "tuples": e.get("tuples", False), "timeout_seconds": 1,
            "tests": [{"args": a, "expected": x} for a, x in e["tests"]],
            "progfeed": e["source"], "source": "ProgFeed %s (CC BY 4.0)" % e["source"],
        }
        os.makedirs(os.path.join(OUT, name), exist_ok=True)
        with open(os.path.join(OUT, name, "exercise.json"), "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=1)
    print("wrote %d exercises" % len(EX))


if __name__ == "__main__":
    main()
