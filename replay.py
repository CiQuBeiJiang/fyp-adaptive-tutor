"""真实数据接口：把一批学生提交按时间顺序重放一遍，看 BKT 能不能预测学生下一次交对没有。

输入: JSONL 文件，每行一个提交，两种格式都行:
  A. 带代码（用本系统的判题器重新跑，题目必须在 exercises/ 里）:
     {"student_id": "s1", "exercise_id": "sum_to", "code": "def sum_to(n): ...", "order": 3}
  B. 自带测试结果 + 知识点（给 ProgFeed 这类数据集用，不跑代码）:
     {"student_id": "s1", "exercise_id": "lab05/is_prime", "kcs": ["KC3"], "tests_passed": 3, "tests_total": 5, "order": "..."}
     全过 -> 本题所有 KC 记对，否则记错。kcs 要自己给每道题标（Q-matrix）。
  order 可选（时间戳或序号），用来排序；没有就按文件里的顺序。

  python3 replay.py 数据.jsonl            用 config.json 里的 BKT 参数
  python3 replay.py 数据.jsonl --fit      按学生 80/20 分训练/测试，在训练集上网格搜索 BKT 参数，
                                         在测试集上报告结果；最好的参数存到 <数据>.bkt_fit.json

预测: 每次提交前，P(这次全对) = 本题每个 KC 的 [P(会)(1-slip) + P(不会)guess] 相乘。
对照:
  global_rate    到目前为止所有学生的通过率
  student_rate   这个学生到目前为止的通过率（没做过就 0.5）
  exercise_rate  这道题在训练集里的通过率（只有 --fit 时有）
指标: AUC（区分对错的能力，0.5 = 瞎猜）、RMSE、准确率（以 0.5 为界）。
"""
import collections
import itertools
import json
import os
import random
import sys
import tempfile

import bkt
import grader
import tutor

GRID = {
    "p_init": [0.1, 0.3, 0.5, 0.7, 0.9],
    "p_learn": [0.02, 0.05, 0.1, 0.2, 0.3],
    "p_slip": [0.05, 0.1, 0.2, 0.3],
    "p_guess": [0.1, 0.2, 0.3, 0.4, 0.5],
}


# ---------- 读数据，转成 (学生, 题, KC, 对错) 的序列 ----------

def load_events(path):
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    for i, r in enumerate(rows):
        r.setdefault("order", i)
    rows.sort(key=lambda r: (r["student_id"], str(r["order"])))
    known = set(grader.list_exercises())
    cache, events, skipped = {}, collections.OrderedDict(), 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, r in enumerate(rows):
            if "tests_passed" in r and "kcs" in r:
                kcs = r["kcs"]
                correct = r["tests_passed"] == r["tests_total"]
                evidence = {kc: int(correct) for kc in kcs}
            elif r["exercise_id"] in known and "code" in r:
                kcs = grader.load_exercise(r["exercise_id"])["kcs"]
                key = (r["exercise_id"], r["code"])
                if key not in cache:   # 一样的代码只判一次
                    path = os.path.join(tmp, "sub_%d.py" % i)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(r["code"])
                    cache[key] = grader.grade(r["exercise_id"], path)
                correct = cache[key]["status"] == "all_passed"
                evidence = cache[key]["kc_evidence"]
            else:
                skipped += 1
                continue
            events.setdefault(r["student_id"], []).append(
                {"exercise": r["exercise_id"], "kcs": kcs, "correct": int(correct), "evidence": evidence})
    return events, skipped


# ---------- 预测 ----------

def predict_p(mastery, kcs, params):
    p = 1.0
    for kc in kcs:
        m = mastery.get(kc, params["p_init"])
        p *= m * (1 - params["p_slip"]) + (1 - m) * params["p_guess"]
    return p


def run_bkt(events, students, params):
    scores, labels = [], []
    for s in students:
        mastery = {}
        for e in events[s]:
            scores.append(predict_p(mastery, e["kcs"], params))
            labels.append(e["correct"])
            for kc, obs in e["evidence"].items():
                mastery[kc] = bkt.update(mastery.get(kc, params["p_init"]), bool(obs), params)
    return scores, labels


def run_baselines(events, students, exercise_rate=None):
    out = {"global_rate": [], "student_rate": []}
    if exercise_rate is not None:
        out["exercise_rate"] = []
    g_pass = g_total = 0
    for s in students:
        s_pass = s_total = 0
        for e in events[s]:
            out["global_rate"].append(g_pass / g_total if g_total else 0.5)
            out["student_rate"].append((s_pass + 1) / (s_total + 2))
            if exercise_rate is not None:
                out["exercise_rate"].append(exercise_rate.get(e["exercise"], 0.5))
            g_pass, g_total = g_pass + e["correct"], g_total + 1
            s_pass, s_total = s_pass + e["correct"], s_total + 1
    return out


# ---------- 指标 ----------

def auc(scores, labels):
    pairs = sorted(zip(scores, labels))
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if not n_pos or not n_neg:
        return float("nan")
    rank_sum, i = 0.0, 0
    while i < len(pairs):              # 处理并列分数
        j = i
        while j < len(pairs) and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (i + j + 1) / 2
        rank_sum += avg_rank * sum(y for _, y in pairs[i:j])
        i = j
    return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


def metrics(scores, labels):
    n = len(labels)
    return {
        "auc": auc(scores, labels),
        "rmse": (sum((s - y) ** 2 for s, y in zip(scores, labels)) / n) ** 0.5,
        "accuracy": sum((s >= 0.5) == bool(y) for s, y in zip(scores, labels)) / n,
    }


def report(title, rows):
    print(title)
    for name, m in rows:
        print("  %-14s AUC %.3f   RMSE %.3f   accuracy %.3f" % (name, m["auc"], m["rmse"], m["accuracy"]))


def fit(events, students):
    best = None
    for values in itertools.product(*GRID.values()):
        params = dict(zip(GRID, values))
        scores, labels = run_bkt(events, students, params)
        rmse = metrics(scores, labels)["rmse"]
        if best is None or rmse < best[0]:
            best = (rmse, params)
    return best[1]


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        return 1
    events, skipped = load_events(args[0])
    students = list(events)
    n_events = sum(len(v) for v in events.values())
    if not n_events:
        print("No usable submissions (skipped %d)." % skipped)
        return 1
    pass_rate = sum(e["correct"] for v in events.values() for e in v) / n_events
    print("Submissions: %d  (skipped %d)   students: %d   pass rate: %.3f\n"
          % (n_events, skipped, len(students), pass_rate))

    if "--fit" not in argv:
        params = tutor.CFG["bkt"]
        scores, labels = run_bkt(events, students, params)
        rows = [("BKT (config)", metrics(scores, labels))]
        rows += [(k, metrics(v, labels)) for k, v in run_baselines(events, students).items()]
        report("All students, BKT parameters from config.json:", rows)
        return 0

    rng = random.Random(0)
    shuffled = students[:]
    rng.shuffle(shuffled)
    cut = int(len(shuffled) * 0.8)
    train, test = shuffled[:cut], shuffled[cut:]
    ex_pass = collections.defaultdict(lambda: [0, 0])
    for s in train:
        for e in events[s]:
            ex_pass[e["exercise"]][0] += e["correct"]
            ex_pass[e["exercise"]][1] += 1
    ex_rate = {k: (p + 1) / (t + 2) for k, (p, t) in ex_pass.items()}

    print("Fitting BKT on %d training students (%d parameter combinations)..." % (
        len(train), len(list(itertools.product(*GRID.values())))))
    best = fit(events, train)
    print("Best parameters (min RMSE on training set): %s\n" % best)

    default_scores, labels = run_bkt(events, test, tutor.CFG["bkt"])
    fitted_scores, _ = run_bkt(events, test, best)
    rows = [("BKT (fitted)", metrics(fitted_scores, labels)),
            ("BKT (config)", metrics(default_scores, labels))]
    rows += [(k, metrics(v, labels)) for k, v in run_baselines(events, test, ex_rate).items()]
    report("Held-out test set: %d students, %d submissions" % (len(test), len(labels)), rows)

    out = os.path.splitext(args[0])[0] + ".bkt_fit.json"
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"fitted": best, "test_metrics": dict(rows)}, f, indent=2)
    print("\nSaved to %s  (copy 'fitted' into config.json -> bkt to use it in the tutor)" % out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
