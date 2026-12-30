"""多种子模拟 + 参数敏感性分析（不调用 API，只用模板 / 假 LLM 提示）。

  python3 experiments.py baseline            当前设置，4 个种子
  python3 experiments.py kc7                 KC7 修正前后对比
  python3 experiments.py calibrated          用 calibrate.py 得到的模拟参数（datasets/sim_calibrated.json）
  python3 experiments.py sensitivity         BKT 参数、帮助规则阈值、模拟学生参数，一次改一个
  python3 experiments.py all                 上面全部
  选项: --seeds 1 2 3 4  --students 30（每种水平）  --out results/experiments

每个设置跑 full 和 no_learner_model 两组（no_guardrail 只影响泄露，和这里的问题无关），
结果写成 <out>/<名字>.json 和一份汇总 <out>/<名字>.md。数字是几个种子的平均和最小–最大。
"""
import argparse
import contextlib
import copy
import json
import os
import random
import time

import evaluate
import grader
import hints
import simulate
import tutor

METRICS = ["all_mastered", "final_known", "submissions", "hit_limit", "bkt_mae", "bkt_mae_no_kc7",
           "false_mastery", "help_ok", "under_help", "over_help", "partial_share"]
CONDS = ["full", "no_learner_model"]


@contextlib.contextmanager
def overrides(sim=None, cfg=None):
    """临时改 simulate.SIM 和 tutor.CFG（嵌套的 dict 按键合并）。"""
    old_sim, old_cfg = copy.deepcopy(simulate.SIM), copy.deepcopy(tutor.CFG)

    def merge(dst, src):
        for k, v in (src or {}).items():
            if isinstance(v, dict) and isinstance(dst.get(k), dict):
                merge(dst[k], v)
            else:
                dst[k] = v
    merge(simulate.SIM, sim)
    merge(tutor.CFG, cfg)
    try:
        yield
    finally:
        simulate.SIM.clear(); simulate.SIM.update(old_sim)
        tutor.CFG.clear(); tutor.CFG.update(old_cfg)


def template():
    try:
        return hints.TemplateHints(tutor.CFG.get("hint_prompt", getattr(hints, "DEFAULT_PROMPT", "v1")))
    except TypeError:   # 旧代码（git worktree 里跑旧判题器时）没有提示词版本
        return hints.TemplateHints()


def run_once(bank, seed, students, conditions=CONDS, backend="template"):
    rows = []
    for condition in conditions:
        for profile in simulate.SIM["profiles"]:
            for i in range(students):
                sid = "%s_%02d" % (profile, i)
                s = "%d-%s" % (seed, sid)
                sim = simulate.SimStudent(sid, profile, random.Random(s))
                gen = (simulate.MockLLMHints(random.Random(s + "-hints")) if backend == "mock_llm"
                       else template())
                rows.extend(simulate.run_episode(sim, condition, bank, gen))
    eps = evaluate.episodes(rows)
    table = {r["group"]: r for r in evaluate.summarise(eps)}
    for cond in conditions:
        group = [ep for (c, _), ep in eps.items() if c == cond]
        table[cond]["hit_limit"] = evaluate.mean(len(ep) >= simulate.SIM["max_steps"] for ep in group)
        err = []
        for ep in group:
            last = ep[-1]
            for kc, v in last["true_known_after"].items():
                if kc != "KC7":
                    err.append(abs(last["estimate_after"][kc] - int(v)))
        table[cond]["bkt_mae_no_kc7"] = evaluate.mean(err)
        kc7 = [ep[-1]["estimate_after"]["KC7"] for ep in group]
        table[cond]["kc7_estimate_max"] = max(kc7)
        # 没全部学会的学生：是撞到提交上限，还是系统提前停了（以为都会了）？剩下哪些 KC 不会？
        fail = [ep for ep in group if not all(ep[-1]["true_known_after"].values())]
        table[cond]["not_mastered_hit_limit"] = sum(len(ep) >= simulate.SIM["max_steps"] for ep in fail) / len(group)
        table[cond]["not_mastered_stopped"] = sum(len(ep) < simulate.SIM["max_steps"] for ep in fail) / len(group)
        left = {}
        for ep in fail:
            for kc, v in ep[-1]["true_known_after"].items():
                if not v:
                    left[kc] = left.get(kc, 0) + 1
        table[cond]["unknown_left"] = left
        subs = [r for ep in group for r in ep if r["status"] != "all_passed"]
        table[cond]["blame_hits_unknown"] = evaluate.mean(
            any(v == 0 and not r["true_known_before"].get(kc, True) for kc, v in r["kc_evidence"].items())
            for r in subs if r["why"] == "misconception")
        table[cond]["blamed_per_failure"] = evaluate.mean(
            sum(v == 0 for v in r["kc_evidence"].values()) for r in subs)
    extra = ["kc7_estimate_max", "not_mastered_hit_limit", "not_mastered_stopped", "blame_hits_unknown",
             "blamed_per_failure"]
    return {c: dict({m: table[c][m] for m in METRICS + extra}, unknown_left=table[c]["unknown_left"])
            for c in conditions}


def run_setting(bank, seeds, students, sim=None, cfg=None):
    with overrides(sim, cfg):
        per_seed = [run_once(bank, s, students) for s in seeds]
    out = {}
    for c in CONDS:
        out[c] = {}
        for m in per_seed[0][c]:
            if m == "unknown_left":
                tot = {}
                for r in per_seed:
                    for kc, n in r[c][m].items():
                        tot[kc] = tot.get(kc, 0) + n
                out[c][m] = dict(sorted(tot.items()))
                continue
            vals = [r[c][m] for r in per_seed]
            out[c][m] = {"mean": sum(vals) / len(vals), "min": min(vals), "max": max(vals)}
    out["gap_all_mastered"] = out["full"]["all_mastered"]["mean"] - out["no_learner_model"]["all_mastered"]["mean"]
    return out


def table_md(results, metrics=("all_mastered", "hit_limit", "bkt_mae", "bkt_mae_no_kc7", "help_ok", "under_help")):
    head = "| 设置 | " + " | ".join("%s full / nlm" % m for m in metrics) + " | 差距 all_mastered |"
    lines = [head, "|" + "---|" * (len(metrics) + 2)]
    for name, r in results.items():
        cells = ["%.3f / %.3f" % (r["full"][m]["mean"], r["no_learner_model"][m]["mean"]) for m in metrics]
        lines.append("| %s | %s | %+.3f |" % (name, " | ".join(cells), r["gap_all_mastered"]))
    return "\n".join(lines)


def load_calibrated():
    path = os.path.join(grader.HERE, "datasets", "sim_calibrated.json")
    with open(path, encoding="utf-8") as f:
        sim = json.load(f)["sim"]
    sim["learn"] = {(None if k == "None" else k): v for k, v in sim["learn"].items()}
    return sim


def settings(name):
    """每个实验 = {设置名: (SIM 覆盖, CFG 覆盖)}。"""
    old_kc7 = {"kc7_credit_on_pass": False}
    if name == "kc7":
        return {"KC7 修正前（旧）": (None, old_kc7), "KC7 修正后": (None, None)}
    if name == "baseline":
        return {"当前设置": (None, None)}
    if name == "grader":
        # 只换判题规则相关的部分不容易在同一份代码里做，这里跑"当前代码 + 旧的 KC7 行为"，
        # 旧判题器那一半用 git worktree 里的旧代码跑同一个命令（见 docs/results_2026-12-31.md）
        return {"当前判题器（KC7 旧行为）": (None, old_kc7)}
    if name == "calibrated":
        cal = load_calibrated()
        return {"原模拟参数": (None, None), "ProgFeed 校准后": (cal, None),
                # 校准后的学生蒙对率是 0.4，比 BKT 假设的 0.2 高，系统会把蒙对当成学会、提前停：
                "校准后 + BKT guess=0.4": (cal, {"bkt": {"p_guess": 0.4}}),
                "校准后 + 掌握阈值 0.98": (cal, {"mastery_threshold": 0.98}),
                "校准后 + BKT 用 ProgFeed 拟合值": (cal, {"bkt": {"p_init": 0.7, "p_learn": 0.3, "p_slip": 0.05,
                                                              "p_guess": 0.3}})}
    if name == "sensitivity":
        s = {"默认": (None, None)}
        for k, vals in [("p_init", [0.1, 0.5, 0.7]), ("p_learn", [0.05, 0.3]),
                        ("p_slip", [0.05, 0.2]), ("p_guess", [0.1, 0.3])]:
            for v in vals:
                s["BKT %s=%s" % (k, v)] = (None, {"bkt": {k: v}})
        s["BKT ProgFeed 拟合值 (.7/.3/.05/.3)"] = (None, {"bkt": {"p_init": 0.7, "p_learn": 0.3,
                                                                  "p_slip": 0.05, "p_guess": 0.3}})
        for v in [0.85, 0.9, 0.98]:
            s["掌握阈值=%s" % v] = (None, {"mastery_threshold": v})
        s["帮助规则 高=0.5 低=0.3"] = (None, {"help_policy": {"high_mastery": 0.5, "low_mastery": 0.3}})
        s["帮助规则 高=0.7 低=0.1"] = (None, {"help_policy": {"high_mastery": 0.7, "low_mastery": 0.1}})
        s["模拟 slip=guess=0.05"] = ({"slip": 0.05, "guess": 0.05}, None)
        s["模拟 slip=guess=0.2"] = ({"slip": 0.2, "guess": 0.2}, None)
        s["模拟 学习率减半"] = ({"learn": {"retry": 0.025, "concept": 0.125, "partial_code": 0.175, None: 0.025}}, None)
        s["模拟 各等级学习率相同(0.2)"] = ({"learn": {"retry": 0.2, "concept": 0.2, "partial_code": 0.2, None: 0.2}}, None)
        s["模拟 不抄骨架(copy=0)"] = ({"copy": 0.0}, None)
        s["模拟 上限 80 次提交"] = ({"max_steps": 80}, None)
        return s
    raise SystemExit("unknown experiment %s" % name)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("experiment", choices=["baseline", "kc7", "calibrated", "sensitivity", "grader", "all"])
    ap.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3, 4])
    ap.add_argument("--students", type=int, default=30)
    ap.add_argument("--out", default=os.path.join(grader.HERE, "results", "experiments"))
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    print("Grading the exercise bank once...")
    bank = simulate.build_bank()
    names = ["kc7", "calibrated", "sensitivity"] if args.experiment == "all" else [args.experiment]
    for name in names:
        results = {}
        for label, (sim, cfg) in settings(name).items():
            t = time.time()
            results[label] = run_setting(bank, args.seeds, args.students, sim, cfg)
            print("  %-36s full %.3f  nlm %.3f  (%.0fs)" % (label, results[label]["full"]["all_mastered"]["mean"],
                  results[label]["no_learner_model"]["all_mastered"]["mean"], time.time() - t))
        meta = {"seeds": args.seeds, "students_per_profile": args.students, "results": results}
        with open(os.path.join(args.out, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
        with open(os.path.join(args.out, name + ".md"), "w", encoding="utf-8") as f:
            f.write("种子 %s，每种水平 %d 人（共 %d 人），nlm = no_learner_model\n\n%s\n"
                    % (args.seeds, args.students, 3 * args.students, table_md(results)))
        print(table_md(results))


if __name__ == "__main__":
    main()
