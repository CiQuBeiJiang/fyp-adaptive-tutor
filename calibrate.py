"""用 ProgFeed 的真实作答序列校准模拟学生的参数（simulate.py 里的 SIM）。

  python3 datasets/progfeed_to_jsonl.py progfeed/all_submissions_consolidated.csv datasets/progfeed.jsonl
  python3 calibrate.py datasets/progfeed.jsonl          -> datasets/sim_calibrated.json + 打印对比

看的统计量（每个"学生 × 函数"是一段作答，到第一次全对为止）:
  h1   第 1 次就全对的比例
  h2   第 1 次错了的人里，第 2 次全对的比例
  h3   前 2 次都错的人里，第 3 次全对的比例
  h4+  前 3 次都错以后，每次全对的比例（合并算）
  sd   学生之间"第一次就对"比例的标准差（学生水平差异有多大；只算做过 >= 8 个函数的学生）

模拟时完全照 simulate.SimStudent 的假设：每个 KC 一开始会不会、会了以 1-slip 交对、不会以 guess 蒙对、
错了以后每个不会的 KC 以 learn 的概率学会。题目用 ProgFeed 学生真实做题的顺序和 Q-matrix 里的 KC（另加 KC7）。
真实学生没做对就放弃的，模拟学生在同样次数后也停。

两步拟合（网格搜索，最小化和真实统计量的平方误差）:
  1. 学生水平（三种水平各占 1/3，会的概率 m-d / m / m+d）、slip、guess、一个共同的 learn
  2. 固定第 1 步，只在随机分组的 lab05/lab06 上分别拟合三种反馈下的 learn:
       no_feedback（只看到分数）、tc（给一个失败的测试用例 ≈ 本系统的 retry）、nl（文字解释 ≈ concept）
     retry 取 max(tc, no_feedback)：tc 没有比不给反馈更好，不让 retry 比"什么都不给"还差。
     partial_code 在 ProgFeed 里没有对应，沿用原来的假设：比 concept 高 40%（0.25 -> 0.35 的比例）。
"""
import collections
import itertools
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = ["h1", "h2", "h3", "h4+", "sd"]
LEARN_GRID = [0.0, 0.02, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def fit_arm(real, p1, arm, seed=2, reps=5):
    keep = lambda ex, a: ex.split("/")[0] in ("lab05", "lab06") and a == arm
    t = stats(real, keep)
    best = None
    for L in LEARN_GRID:
        p = dict(p1, learn={arm: L, "_": p1["learn"]})
        s = stats(simulate(real, p, seed=seed, reps=reps), keep)
        l = loss(s, t, ["h2", "h3", "h4+"])
        if best is None or l < best[0]:
            best = (l, L, s)
    return best[1], t, best[2]


def load_pairs(path):
    """-> 每个学生一串 [(函数, kcs, 反馈组, [对/错, ...], 最后对了吗)]，按第一次提交的时间排。"""
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    rows.sort(key=lambda r: (r["student_id"], r["order"], r["exercise_id"]))
    seqs = collections.OrderedDict()
    for r in rows:
        s = seqs.setdefault(r["student_id"], collections.OrderedDict())
        ex = s.setdefault(r["exercise_id"], {"kcs": r["kcs"], "arm": r.get("arm", "?"), "att": []})
        if True in ex["att"]:
            continue    # 已经对过了，后面的改动不算
        ex["att"].append(r["tests_passed"] == r["tests_total"])
    return {sid: [(ex, v["kcs"], v["arm"], v["att"]) for ex, v in s.items()] for sid, s in seqs.items()}


def stats(students, keep=lambda ex, arm: True):
    reach, ok = [0] * 4, [0] * 4
    first = []
    for seq in students.values():
        f = []
        for ex, kcs, arm, att in seq:
            if not keep(ex, arm):
                continue
            f.append(att[0])
            for i, a in enumerate(att):
                k = min(i, 3)
                reach[k] += 1
                ok[k] += a
        if len(f) >= 8:
            first.append(sum(f) / len(f))
    mean = sum(first) / len(first) if first else 0
    sd = (sum((x - mean) ** 2 for x in first) / len(first)) ** 0.5 if first else 0
    h = [ok[i] / reach[i] if reach[i] else 0 for i in range(4)]
    return {"h1": h[0], "h2": h[1], "h3": h[2], "h4+": h[3], "sd": sd, "n": reach[0]}


def simulate(real, p, seed=0, reps=3):
    """照真实学生的做题顺序模拟，返回和 load_pairs 一样结构的数据。"""
    rng = random.Random(seed)
    out = {}
    levels = [p["m"] - p["d"], p["m"], p["m"] + p["d"]]
    for r in range(reps):
        for sid, seq in real.items():
            prior = min(max(levels[rng.randrange(3)], 0.0), 1.0)
            known = {}
            sim_seq = []
            for ex, kcs, arm, att in seq:
                need = list(kcs) + ["KC7"]
                for kc in need:
                    if kc not in known:
                        known[kc] = rng.random() < prior
                learn = p["learn"].get(arm, p["learn"]["_"]) if isinstance(p["learn"], dict) else p["learn"]
                cap = len(att) if True not in att else 30
                sim_att = []
                while len(sim_att) < cap:
                    unknown = [kc for kc in need if not known[kc]]
                    ok = rng.random() < (1 - p["slip"] if not unknown else p["guess"])
                    sim_att.append(ok)
                    for kc in unknown:     # simulate.py 里通过后也会以 learn[None] 学会，这里用同一个 learn
                        if rng.random() < learn:
                            known[kc] = True
                    if ok:
                        break
                sim_seq.append((ex, kcs, arm, sim_att))
            out["%s#%d" % (sid, r)] = sim_seq
    return out


def loss(a, b, keys=TARGETS):
    return sum((a[k] - b[k]) ** 2 for k in keys)


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    real = load_pairs(argv[0])
    target = stats(real)
    print("ProgFeed (all): " + "  ".join("%s %.3f" % (k, target[k]) for k in TARGETS) + "  pairs %d" % target["n"])

    # 原来的 SIM（novice .15 / intermediate .5 / advanced .85, slip .1, guess .1, retry 的 learn .05）
    old = {"m": 0.5, "d": 0.35, "slip": 0.1, "guess": 0.1, "learn": 0.05}
    old_stats = stats(simulate(real, old))
    print("old SIM       : " + "  ".join("%s %.3f" % (k, old_stats[k]) for k in TARGETS))

    # 第 1 步
    grid = itertools.product([0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9], [0.0, 0.1, 0.2, 0.3],
                             [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6], [0.05, 0.1, 0.15, 0.2], [0.02, 0.05, 0.1, 0.2, 0.3, 0.4, 0.5])
    best = None
    for m, d, guess, slip, learn in grid:
        if m + d > 1 or m - d < 0:
            continue
        p = {"m": m, "d": d, "slip": slip, "guess": guess, "learn": learn}
        l = loss(stats(simulate(real, p, reps=1)), target)
        if best is None or l < best[0]:
            best = (l, p)
    p1 = best[1]
    fit1 = stats(simulate(real, p1, seed=1, reps=5))
    print("step 1 fit    : " + "  ".join("%s %.3f" % (k, fit1[k]) for k in TARGETS) + "   params %s" % p1)

    # 第 2 步：随机分组的 lab05/06，三种反馈分开拟合 learn
    arm_learn, arm_rows = {}, {}
    for arm in ["no_feedback", "tc", "nl"]:
        L, t, sim_s = fit_arm(real, p1, arm)
        arm_learn[arm] = L
        arm_rows[arm] = (t, sim_s)
        print("lab05/06 %-11s real h1 %.3f h2 %.3f h3 %.3f h4+ %.3f (pairs %d, failed first %d) | learn %.2f -> sim h2 %.3f h3 %.3f h4+ %.3f"
              % (arm, t["h1"], t["h2"], t["h3"], t["h4+"], t["n"], round(t["n"] * (1 - t["h1"])), L,
                 sim_s["h2"], sim_s["h3"], sim_s["h4+"]))

    # 自助法（按学生重抽 40 次，第 1 步参数固定）看第 2 步的 learn 有多不确定
    rng = random.Random(7)
    ids = list(real)
    boots = {arm: [] for arm in arm_learn}
    for b in range(40):
        sample = {"%s@%d" % (sid, i): real[sid] for i, sid in enumerate(rng.choice(ids) for _ in ids)}
        for arm in boots:
            boots[arm].append(fit_arm(sample, p1, arm, seed=b, reps=2)[0])
    ci = {}
    for arm, v in boots.items():
        v.sort()
        ci[arm] = (v[1], v[-2])   # 约 95% 区间（40 次里去掉两头各 1 个）
        print("  bootstrap %-11s learn 95%% range %.2f - %.2f" % (arm, ci[arm][0], ci[arm][1]))

    concept = max(arm_learn["nl"], arm_learn["tc"])
    sim = {
        "profiles": {"novice": round(p1["m"] - p1["d"], 3), "intermediate": p1["m"], "advanced": round(p1["m"] + p1["d"], 3)},
        "slip": p1["slip"], "guess": p1["guess"],
        "learn": {"retry": max(arm_learn["tc"], arm_learn["no_feedback"]), "concept": arm_learn["nl"],
                  "partial_code": round(min(1.0, concept * 1.4), 3), "None": arm_learn["no_feedback"]},
    }
    out = {"source": os.path.basename(argv[0]), "sim": sim,
           "step1": {"params": p1, "real": target, "fit": fit1, "old_sim": old_stats},
           "step2": {arm: {"learn": arm_learn[arm], "bootstrap_95": ci[arm],
                           "real": arm_rows[arm][0], "fit": arm_rows[arm][1]}
                     for arm in arm_learn},
           "note": "retry <- max(tc, no_feedback) (tc was not better than no feedback), concept <- nl, None <- no_feedback; partial_code = 1.4 x max(tc, nl) is an assumption"}
    path = os.path.join(HERE, "datasets", "sim_calibrated.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print("\nCalibrated SIM: %s\nSaved to %s" % (json.dumps(sim), path))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
