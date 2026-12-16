"""从 simulate.py 的日志计算评估指标。

  python3 evaluate.py results/<时间>/log.jsonl

指标（每个对照组一行）:
  学习效果
    final_known      结束时真实会的 KC 比例（越高越好）
    gain             比开始时多学会的 KC 比例
    all_mastered     真实全部学会的学生比例
    submissions      平均提交次数
  学习者模型准不准（拿 BKT 估计和模拟学生的真实情况比）
    bkt_mae          结束时 |BKT 掌握度 - 真实(0/1)| 的平均
    naive_mae        对照：用"这个 KC 答对的比例"当估计
    bkt_acc          以 0.5 为界，BKT 判断会/不会的准确率
    false_mastery    BKT 认为已掌握(>=0.95) 但其实不会的 KC 比例
  帮助等级合不合适（用真实情况当标准）
    出错的 KC 其实都会（失误）-> 合适的是 retry；有真不会的 -> 合适的是 concept 或 partial_code
    help_ok          合适的比例
    over_help        学生其实会，却给了 concept / partial_code
    under_help       学生真不会，只给了 retry
    partial_share    所有提示里 partial_code 的比例（过度帮助的粗略指标）
  泄露
    raw_leak         生成的提示里被判为泄露的比例（防泄露之前）
    final_leak       学生最后看到的提示里仍然泄露的比例
"""
import collections
import csv
import json
import os
import sys

THRESH = 0.95


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def load(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def episodes(rows):
    eps = collections.OrderedDict()
    for r in rows:
        eps.setdefault((r["condition"], r["student"]), []).append(r)
    return eps


def naive_estimate(ep, kcs):
    right, total = collections.Counter(), collections.Counter()
    for r in ep:
        for kc, v in r["kc_evidence"].items():
            right[kc] += v
            total[kc] += 1
    return {kc: (right[kc] + 1) / (total[kc] + 2) for kc in kcs}  # 拉普拉斯平滑，没证据时 0.5


def help_judgement(r):
    blamed = [kc for kc, v in r["kc_evidence"].items() if v == 0]
    truly_unknown = any(not r["true_known_before"].get(kc, True) for kc in blamed)
    level = r["help_level"]
    if truly_unknown:
        return "ok" if level in ("concept", "partial_code") else "under"
    return "ok" if level == "retry" else "over"


def summarise(eps):
    groups = collections.OrderedDict()
    for (cond, _), ep in eps.items():
        groups.setdefault(cond, []).append(ep)
        groups.setdefault("%s / %s" % (cond, ep[0]["profile"]), []).append(ep)

    table = []
    for name, group in groups.items():
        kcs = list(group[0][0]["true_known_after"])
        fin_known, gain, allm, subs = [], [], [], []
        bkt_err, naive_err, bkt_acc, false_m = [], [], [], []
        judg, levels, raw, final = collections.Counter(), collections.Counter(), [], []
        for ep in group:
            first, last = ep[0], ep[-1]
            truth = {kc: int(last["true_known_after"][kc]) for kc in kcs}
            start = {kc: int(first["true_known_before"][kc]) for kc in kcs}
            fin_known.append(mean(truth.values()))
            gain.append(mean(truth[k] - start[k] for k in kcs))
            allm.append(all(truth.values()))
            subs.append(len(ep))
            est = last["estimate_after"]
            nv = naive_estimate(ep, kcs)
            for kc in kcs:
                bkt_err.append(abs(est[kc] - truth[kc]))
                naive_err.append(abs(nv[kc] - truth[kc]))
                bkt_acc.append((est[kc] >= 0.5) == bool(truth[kc]))
                false_m.append(est[kc] >= THRESH and not truth[kc])
            for r in ep:
                if r["help_level"]:
                    levels[r["help_level"]] += 1
                    judg[help_judgement(r)] += 1
                    g = r["guardrail"] or {}
                    raw.append(not g.get("safe", True))
                    final.append(not g.get("safe", True) and not g.get("replaced", False))
        n_hints = sum(levels.values()) or 1
        table.append(collections.OrderedDict([
            ("group", name), ("students", len(group)),
            ("final_known", mean(fin_known)), ("gain", mean(gain)),
            ("all_mastered", mean(allm)), ("submissions", mean(subs)),
            ("bkt_mae", mean(bkt_err)), ("naive_mae", mean(naive_err)),
            ("bkt_acc", mean(bkt_acc)), ("false_mastery", mean(false_m)),
            ("help_ok", judg["ok"] / n_hints), ("over_help", judg["over"] / n_hints),
            ("under_help", judg["under"] / n_hints), ("partial_share", levels["partial_code"] / n_hints),
            ("raw_leak", mean(raw) if raw else 0.0), ("final_leak", mean(final) if final else 0.0),
        ]))
    return table


def fmt(v):
    return "%.3f" % v if isinstance(v, float) else str(v)


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    path = argv[0]
    table = summarise(episodes(load(path)))
    cols = list(table[0])
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(fmt(row[c]) for c in cols) + " |" for row in table]
    md = "\n".join(lines)
    print(md)
    out_dir = os.path.dirname(os.path.abspath(path))
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(md + "\n")
    with open(os.path.join(out_dir, "summary.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(table)
    print("\nSaved summary.md and summary.csv in %s" % out_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
