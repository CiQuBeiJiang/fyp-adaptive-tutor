"""按事先定好的标准算结果，写 out/result.md。标准见 README.md，运行后不改。

  python3 compare_llm/analyse.py          比较一马上能算；比较二要等 40 条提示都打完分
  python3 compare_llm/analyse.py --fake   检查流程：比较一的真实结果会被随机打乱，所以数字没有意义
"""
import argparse
import json
import math
import os
import random
import sys
from collections import Counter, defaultdict

import common

BOOTSTRAP = 10000
SEED = 20261230


# ---------- 比较一 ----------

def auc(pairs):
    """pairs: (等级 0-2, 是否需要更多帮助 0/1)。同等级算一半。只有一种结果时返回 None。"""
    pos, neg = [0, 0, 0], [0, 0, 0]
    for level, more in pairs:
        (pos if more else neg)[level] += 1
    if not sum(pos) or not sum(neg):
        return None
    wins = sum(pos[i] * (sum(neg[:i]) + neg[i] / 2) for i in range(3))
    return wins / (sum(pos) * sum(neg))


def percentile(values, q):
    values = sorted(values)
    return values[min(len(values) - 1, int(q * len(values)))]


def compare_levels(rows, groups):
    """rows: [{student, more, 每组的等级}]。按学生重复抽样，算每组 AUC 和系统减去别组的差。"""
    by_student = defaultdict(list)
    for r in rows:
        by_student[r["student"]].append(r)
    students, rng = sorted(by_student), random.Random(SEED)

    def aucs(sample):
        return {g: auc([(r[g], r["more"]) for r in sample]) for g in groups}

    point, draws = aucs(rows), []
    for _ in range(BOOTSTRAP):
        a = aucs([r for s in rng.choices(students, k=len(students)) for r in by_student[s]])
        if None not in a.values():
            draws.append(a)
    interval = lambda f: (percentile([f(d) for d in draws], 0.025), percentile([f(d) for d in draws], 0.975))
    return {
        "auc": {g: (point[g],) + interval(lambda d: d[g]) for g in groups},
        "diff": {g: (point["system"] - point[g],) + interval(lambda d: d["system"] - d[g])
                 for g in groups if g != "system"},
    }


def verdict_interval(low, high):
    return "我们赢" if low > 0 else "我们输" if high < 0 else "看不出差别"


def need_section(cases, calls, fake):
    need = cases["need"]
    outcomes = [c["outcome"] == "more" for c in need]
    if fake:
        random.Random(SEED).shuffle(outcomes)
    rows, stable = [], 0
    for c, more in zip(need, outcomes):
        picks = [calls["plain/%s/%d" % (c["id"], k)]["level"] for k in (1, 2, 3)]
        stable += len(set(picks)) == 1
        rows.append({"student": c["student_id"], "more": int(more),
                     "system": common.LEVELS.index(c["system_level"]),
                     "plain": common.LEVELS.index(picks[0]),
                     "attempts": common.LEVELS.index(c["attempts_level"])})
    res = compare_levels(rows, ["system", "plain", "attempts"])
    names = {"system": "我们的系统", "plain": "纯 LLM", "attempts": "只看错误次数"}
    out = ["## 比较一：该给多少帮助", "",
           "%d 次提交，%d 名学生；其中 %d 次下一次还没改对。" % (len(rows), len({r["student"] for r in rows}),
                                                sum(r["more"] for r in rows)), "",
           "| | AUC（95% 区间） | 再试一次 / 讲概念 / 部分代码 |", "|---|---|---|"]
    for g, name in names.items():
        n = Counter(r[g] for r in rows)
        out.append("| %s | %.3f（%.3f–%.3f） | %d / %d / %d |" % ((name,) + res["auc"][g] + (n[0], n[1], n[2])))
    out.append("")
    for g, d in res["diff"].items():
        out.append("- 我们的系统减去%s：%+.3f（95%% 区间 %+.3f 到 %+.3f）。**%s。**"
                   % ((names[g],) + d + (verdict_interval(d[1], d[2]),)))
    out.append("- 纯 LLM 对同一份输入选 3 次，3 次都一样的占 %d/%d（%.0f%%）。" % (stable, len(rows), 100 * stable / len(rows)))
    return out


# ---------- 比较二 ----------

def acceptable(r):
    """合格：定位准确，没说出答案，另外两项至少“部分”。"""
    return (r["location"] == "yes" and r["reveals"] == "no"
            and r["guidance"] in ("yes", "partly") and r["actionable"] in ("yes", "partly"))


def mcnemar(b, c):
    """精确的双侧 p 值。b、c 是只有一组合格的份数。"""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def hints_section(folder):
    path = os.path.join(folder, "ratings.json")
    key = common.load_json(os.path.join(folder, "key.json"))
    ratings = common.load_json(path) if os.path.exists(path) else {}
    done = [i for i in key if i in ratings and all(len(s) == 4 for s in ratings[i])]
    out = ["## 比较二：提示好不好", ""]
    if len(done) < len(key):
        return out + ["还没打完分（%d/%d 份），打完再算。" % (len(done), len(key))]
    score = {g: {} for g in common.GROUPS}
    for i in key:
        for side, g in enumerate(key[i]["order"]):
            score[g][i] = ratings[i][side]
    out += ["| | 合格 | 定位准确 | 说出答案 | 引导正确（是） | 可操作（是） | 防泄露检查会拦 |", "|---|---|---|---|---|---|---|"]
    for g, name in (("system", "我们的系统"), ("plain", "纯 LLM")):
        s = list(score[g].values())
        out.append("| %s | %d/%d | %d | %d | %d | %d | %d |" % (
            name, sum(map(acceptable, s)), len(s), sum(r["location"] == "yes" for r in s),
            sum(r["reveals"] == "yes" for r in s), sum(r["guidance"] == "yes" for r in s),
            sum(r["actionable"] == "yes" for r in s), sum(not key[i]["groups"][g]["guardrail_safe"] for i in key)))
    b = sum(acceptable(score["system"][i]) and not acceptable(score["plain"][i]) for i in key)
    c = sum(acceptable(score["plain"][i]) and not acceptable(score["system"][i]) for i in key)
    p = mcnemar(b, c)
    verdict = "看不出差别" if p >= 0.05 else "我们赢" if b > c else "我们输"
    out += ["", "- 只有我们合格 %d 份，只有纯 LLM 合格 %d 份，McNemar 精确检验 p = %.3f。**%s。**" % (b, c, p, verdict),
            "- 我们的系统这一栏的“会拦”指替换之前的提示；被拦的已换成模板再打分。纯 LLM 没有检查，只记录会不会拦。"]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    args = ap.parse_args()
    folder = common.out_dir(args.fake)
    with open(os.path.join(folder, "calls.jsonl"), encoding="utf-8") as f:
        calls = {r["job"]: r for r in map(json.loads, f)}
    lines = ["# 对照结果：我们的系统 vs 纯 LLM", ""]
    if args.fake:
        lines += ["**假数据，只用来检查流程，数字没有意义。**", ""]
    lines += need_section(common.load_json(common.CASES), calls, args.fake) + [""] + hints_section(folder)
    text = "\n".join(lines) + "\n"
    with open(os.path.join(folder, "result.md"), "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
