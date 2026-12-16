"""真实数据接口：把一批真实（或任何来源的）学生提交按时间顺序重放一遍，
看 BKT 能不能预测学生下一次交对没有。以后拿到公开数据集（比如 FalconCode）就用这个。

输入: JSONL 文件，每行一个提交:
  {"student_id": "s1", "exercise_id": "sum_to", "code": "def sum_to(n): ...", "order": 3}
  - exercise_id 必须是 exercises/ 下已有的题（真实数据集要先把题目和测试转成这个格式）
  - order 可选（时间戳或序号），用来排序；没有就按文件里的顺序

另一种格式（给已经有测试结果、但题目没转成本系统格式的数据集用，比如 ProgFeed）:
  {"student_id": "s1", "exercise_id": "p17", "kcs": ["KC3", "KC5"], "tests_passed": 3, "tests_total": 5, "order": ...}
  - 不跑代码，直接用数据集里的测试结果；全过 -> 本题所有 KC 记对，否则记错
  - kcs 需要自己给每道题标（Q-matrix），这一步数据集里没有

  python3 replay.py 数据.jsonl
  python3 replay.py results/<时间>/submissions.jsonl     # 用模拟数据先试一下

指标: 每次提交前，用 BKT 算"这次全对"的概率 = 本题每个 KC 的 P(会)·(1-slip) + P(不会)·guess 相乘，
      和真实结果比: AUC、RMSE、准确率。对照: 用"目前为止所有提交的通过率"当预测。
"""
import collections
import json
import os
import sys
import tempfile

import bkt
import grader
import tutor


def predict(mastery, kcs, params):
    p = 1.0
    for kc in kcs:
        m = mastery.get(kc, params["p_init"])
        p *= m * (1 - params["p_slip"]) + (1 - m) * params["p_guess"]
    return p


def auc(scores, labels):
    pos = [s for s, y in zip(scores, labels) if y]
    neg = [s for s, y in zip(scores, labels) if not y]
    if not pos or not neg:
        return float("nan")
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def metrics(scores, labels):
    n = len(labels)
    return {
        "auc": auc(scores, labels),
        "rmse": (sum((s - y) ** 2 for s, y in zip(scores, labels)) / n) ** 0.5,
        "accuracy": sum((s >= 0.5) == bool(y) for s, y in zip(scores, labels)) / n,
    }


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    with open(argv[0], encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    for i, r in enumerate(rows):
        r.setdefault("order", i)
    rows.sort(key=lambda r: (r["student_id"], r["order"]))

    params = tutor.CFG["bkt"]
    known = set(grader.list_exercises())
    mastery = collections.defaultdict(lambda: {kc: params["p_init"] for kc in grader.KC_NAMES})
    cache, bkt_scores, base_scores, labels = {}, [], [], []
    passes = total = skipped = 0
    with tempfile.TemporaryDirectory() as tmp:
        for i, r in enumerate(rows):
            if "tests_passed" in r and "kcs" in r:     # 数据集自带测试结果
                kcs = r["kcs"]
                ok = r["tests_passed"] == r["tests_total"]
                result = {"status": "all_passed" if ok else "partial",
                          "kc_evidence": {kc: int(ok) for kc in kcs}}
            elif r["exercise_id"] in known:          # 用本系统的判题器重新跑
                kcs = grader.load_exercise(r["exercise_id"])["kcs"]
                key = (r["exercise_id"], r["code"])
                if key not in cache:   # 一样的代码只判一次
                    path = os.path.join(tmp, "sub_%d.py" % i)
                    with open(path, "w", encoding="utf-8") as f:
                        f.write(r["code"])
                    cache[key] = grader.grade(r["exercise_id"], path)
                result = cache[key]
            else:
                skipped += 1
                continue
            m = mastery[r["student_id"]]
            bkt_scores.append(predict(m, kcs, params))
            base_scores.append(passes / total if total else 0.5)
            y = int(result["status"] == "all_passed")
            labels.append(y)
            passes, total = passes + y, total + 1
            mastery[r["student_id"]] = bkt.update_all(m, result["kc_evidence"], params)
    if not labels:
        print("No usable submissions (skipped %d with unknown exercise_id)." % skipped)
        return 1
    print("Submissions: %d  (skipped %d with unknown exercise_id)   students: %d   pass rate: %.3f"
          % (len(labels), skipped, len(mastery), passes / total))
    for name, scores in (("BKT", bkt_scores), ("baseline (running pass rate)", base_scores)):
        m = metrics(scores, labels)
        print("  %-30s AUC %.3f   RMSE %.3f   accuracy %.3f" % (name, m["auc"], m["rmse"], m["accuracy"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
