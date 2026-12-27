"""人工诊断（labels30.csv）和判题器 kc_evidence 的对比，指标见 README“标完以后怎么算”。

  python3 labelling/compare.py 30 结果.csv     # 第一批 30 份：sample30.json + labels30.csv
  python3 labelling/compare.py 30b 结果.csv    # 第二批 30 份：sample30b.json + labels30b.csv

results30.csv 是改判题规则之前（2026-12-27）的结果，不要覆盖。
"""
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sample import EXDIR, grade_code  # noqa: E402

KCS = ["KC%d" % i for i in range(1, 8)]


def kappa(a, b):
    """两列标签的 Cohen's kappa；两边都只有一种取值时没有定义，返回 None。"""
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pe = sum((a.count(v) / n) * (b.count(v) / n) for v in set(a) | set(b))
    return None if pe == 1 else (po - pe) / (1 - pe)


def metrics(rows, key):
    n = len(rows)
    hit = sum(r["main"] in r[key] for r in rows)
    strict = sum(r[key] == {r["main"]} for r in rows)
    return {"n": n, "hit": hit, "strict": strict, "size": sum(len(r[key]) for r in rows) / n}


def pooled(rows, key):
    """每份 × 每个 KC 一格，合起来算一个 kappa。"""
    h = [k in r["human"] for r in rows for k in KCS]
    g = [k in r[key] for r in rows for k in KCS]
    return kappa(h, g)


def ci(rows, stat, reps=2000, seed=1):
    """按份重抽样的 95% 区间。"""
    rng = random.Random(seed)
    vals = [stat([rng.choice(rows) for _ in rows]) for _ in range(reps)]
    vals = sorted(v for v in vals if v is not None)
    return vals[int(0.025 * len(vals))], vals[int(0.975 * len(vals)) - 1]


def show(title, rows):
    print("\n## %s（%d 份）" % (title, len(rows)))
    for name, key in (("判题器", "grader"), ("对照：怪本题全部 KC", "blame_all")):
        m = metrics(rows, key)
        lo, hi = ci(rows, lambda rs: metrics(rs, key)["hit"] / len(rs))
        plo, phi = ci(rows, lambda rs: pooled(rs, key))
        print("%s: 命中 %d/%d = %.0f%% [%.0f%%, %.0f%%]；严格 %d/%d = %.0f%%；平均怪 %.2f 个；合并 kappa %.2f [%.2f, %.2f]"
              % (name, m["hit"], m["n"], 100 * m["hit"] / m["n"], 100 * lo, 100 * hi,
                 m["strict"], m["n"], 100 * m["strict"] / m["n"], m["size"],
                 pooled(rows, key), plo, phi))


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 1
    batch, out = argv
    with open(os.path.join(HERE, "sample%s.json" % batch), encoding="utf-8") as f:
        items = {c["id"]: c for c in json.load(f)["items"]}
    with open(os.path.join(HERE, "labels%s.csv" % batch), encoding="utf-8-sig") as f:
        labels = list(csv.DictReader(f))
    rows = []
    for lab in labels:
        it = items[lab["id"]]
        res = grade_code(it["exercise"], it["code"])
        with open(os.path.join(EXDIR, it["exercise"], "exercise.json"), encoding="utf-8") as f:
            ex_kcs = set(json.load(f)["kcs"])
        rows.append({"id": lab["id"], "exercise": it["exercise"], "main": lab["main"],
                     "human": ({lab["main"]} | set(lab["others"].split())) & set(KCS),
                     "grader": {k for k, v in res["kc_evidence"].items() if v == 0},
                     "errors": res["error_types"], "blame_all": ex_kcs, "words": lab["xavier_words"]})
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "exercise", "human_main", "human_all", "grader", "hit", "error_types", "xavier_words"])
        for r in rows:
            w.writerow([r["id"], r["exercise"], r["main"], " ".join(sorted(r["human"])),
                        " ".join(sorted(r["grader"])), int(r["main"] in r["grader"]) if r["human"] else "",
                        " ".join(r["errors"]), r["words"]])
    kc_rows = [r for r in rows if r["main"] in KCS]
    print("不算在内：%s" % ", ".join("%s %s" % (r["id"], r["main"]) for r in rows if r not in kc_rows))
    show("全部", kc_rows)
    show("去掉只有一个候选知识点的题", [r for r in kc_rows if len(r["blame_all"]) > 1])
    print("\n每个知识点（人工标了 / 判题器怪了 / 两边都有 / kappa）")
    for k in KCS:
        h, g = [k in r["human"] for r in kc_rows], [k in r["grader"] for r in kc_rows]
        kp = kappa(h, g)
        print("%s  %2d / %2d / %2d  %s" % (k, sum(h), sum(g), sum(x and y for x, y in zip(h, g)),
                                         "-" if kp is None else "%.2f" % kp))
    print("\n没命中的：")
    for r in kc_rows:
        if r["main"] not in r["grader"]:
            print(r["id"], r["exercise"], "人工", r["main"], "判题器", sorted(r["grader"]), r["errors"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
