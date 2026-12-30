"""模拟学生 + 跑对照实验。

每个模拟学生有一个"真实掌握情况"（每个 KC 会 / 不会），系统看不到它。
学生按下面的假设答题和学习（参数在 SIM 里，写报告时要说明这些是假设）:
  - 题目需要的 KC（本题 kcs + KC7）全会: 以 1 - slip 的概率交对，否则交一份"失误"错误代码
  - 有不会的 KC: 以 guess 的概率蒙对，否则交一份能暴露这个不会的 KC 的错误代码（来自题目的 buggy/）
  - 收到提示后，每个不会的 KC 以 learn[帮助等级] 的概率学会
  - 收到 partial_code 后，有 copy 的概率下一次直接照着骨架交对，但没有真学会（模拟过度依赖）

对照组:
  full              BKT + 规则 + 防泄露
  no_learner_model  帮助等级只看错几次，选题按固定顺序
  no_guardrail      不做防泄露替换

  python3 simulate.py                          默认: 每种水平 20 个学生，三个对照组
  python3 simulate.py --students 50 --seed 1 --backend mock_llm
结果在 results/<时间>/，跑完自动调用 evaluate.py 打印汇总。
"""
import argparse
import datetime
import glob
import json
import os
import random

import grader
import guardrail
import hints
import store
import tutor

SIM = {
    "profiles": {"novice": 0.15, "intermediate": 0.5, "advanced": 0.85},  # 每个 KC 一开始就会的概率
    "slip": 0.1,
    "guess": 0.1,
    "learn": {"retry": 0.05, "concept": 0.25, "partial_code": 0.35, None: 0.05},
    "copy": 0.3,
    "max_steps": 40,
}

CONDITIONS = {
    "full": {"use_learner_model": True, "use_guardrail": True},
    "no_learner_model": {"use_learner_model": False, "use_guardrail": True},
    "no_guardrail": {"use_learner_model": True, "use_guardrail": False},
}


class MockLLMHints(hints.TemplateHints):
    """假 LLM：大部分时候给模板提示，但有 leak_prob 的概率把标准答案的一行塞进去。
    用来在没有 API 的时候测试防泄露检查和泄露率指标。不是真实 LLM 的泄露率！"""
    name = "mock_llm"

    def __init__(self, rng, leak_prob=0.2, prompt_version=None):
        super().__init__(prompt_version or tutor.CFG.get("hint_prompt", hints.DEFAULT_PROMPT))
        self.rng, self.leak_prob = rng, leak_prob

    def generate(self, level, spec, result, code):
        text = super().generate(level, spec, result, code)
        if self.rng.random() < self.leak_prob:
            with open(os.path.join(spec["_folder"], "solution.py"), encoding="utf-8") as f:
                body = [l.strip() for l in f if l.strip() and not l.strip().startswith(("def", "#"))]
            # 只"泄露"学生自己没写过、也不是 return True 这种普通的行，这样才是真正把答案透露出去
            own = {"".join(l.split()) for l in code.splitlines()}
            body = [l for l in body if "".join(l.split()) not in own and not guardrail.TRIVIAL.match(l)]
            if body:
                text += "\nTry something like: `%s`" % self.rng.choice(body)
        return text


def build_bank():
    """把每道题的标准答案和错误代码各判一次，缓存起来（模拟时不用反复开子进程）。"""
    bank = {}
    for name in grader.list_exercises():
        spec = grader.load_exercise(name)
        folder = spec["_folder"]
        entry = {"spec": spec, "solution": None, "bugs": []}
        for path in [os.path.join(folder, "solution.py")] + sorted(glob.glob(os.path.join(folder, "buggy", "*.py"))):
            with open(path, encoding="utf-8") as f:
                code = f.read()
            item = {"path": os.path.relpath(path, grader.HERE), "code": code, "result": grader.grade(name, path)}
            item["blamed"] = {k for k, v in item["result"]["kc_evidence"].items() if v == 0}
            if path.endswith("solution.py"):
                entry["solution"] = item
            else:
                entry["bugs"].append(item)
        bank[name] = entry
    return bank


class SimStudent:
    def __init__(self, sid, profile, rng):
        self.id, self.profile, self.rng = sid, profile, rng
        p = SIM["profiles"][profile]
        self.known = {kc: rng.random() < p for kc in grader.KC_NAMES}
        self.copy_next = False

    def answer(self, entry):
        need = sorted(set(entry["spec"]["kcs"]) | {"KC7"})  # 排序：集合的遍历顺序每次运行可能不同，会让随机数对不上，结果不能复现
        unknown = [kc for kc in need if not self.known[kc]]
        if self.copy_next:
            self.copy_next = False
            return entry["solution"], "copied"
        if not unknown:
            if self.rng.random() < 1 - SIM["slip"] or not entry["bugs"]:
                return entry["solution"], "knows"
            return self.rng.choice(entry["bugs"]), "slip"
        if self.rng.random() < SIM["guess"] or not entry["bugs"]:
            return entry["solution"], "guess"
        matching = [b for b in entry["bugs"] if b["blamed"] & set(unknown)]
        return self.rng.choice(matching or entry["bugs"]), "misconception"

    def receive(self, level, entry):
        need = sorted(set(entry["spec"]["kcs"]) | {"KC7"})  # 排序：集合的遍历顺序每次运行可能不同，会让随机数对不上，结果不能复现
        for kc in need:
            if not self.known[kc] and self.rng.random() < SIM["learn"][level]:
                self.known[kc] = True
        if level == "partial_code" and self.rng.random() < SIM["copy"]:
            self.copy_next = True


def run_episode(sim, condition, bank, generator):
    student = store.new_student(sim.id, list(grader.KC_NAMES), tutor.CFG["bkt"]["p_init"])
    use_lm = CONDITIONS[condition]["use_learner_model"]
    ex = tutor.next_exercise(student, use_lm)
    rows = []
    for step in range(SIM["max_steps"]):
        if ex is None:
            break
        entry = bank[ex]
        known_before = dict(sim.known)
        item, why = sim.answer(entry)
        record = tutor.process(student, entry["spec"], item["code"], item["result"], generator, CONDITIONS[condition])
        sim.receive(record["help_level"], entry)
        rows.append({
            "condition": condition, "student": sim.id, "profile": sim.profile, "step": step,
            "exercise": ex, "submission": item["path"], "why": why,
            "status": record["status"], "kc_evidence": record["kc_evidence"],
            "help_level": record["help_level"], "guardrail": record["guardrail"], "hint": record["hint"],
            "true_known_before": known_before, "true_known_after": dict(sim.known),
            "estimate_after": {k: round(v, 4) for k, v in student["mastery"].items()},
        })
        ex = record["next_exercise"]
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--students", type=int, default=20, help="每种水平多少个学生")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--backend", default="mock_llm", choices=["template", "mock_llm", "deepseek", "claude"])
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    out = args.out or os.path.join(grader.HERE, "results", datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    os.makedirs(out, exist_ok=True)
    print("Grading the exercise bank once...")
    bank = build_bank()

    log_path = os.path.join(out, "log.jsonl")
    sub_path = os.path.join(out, "submissions.jsonl")   # 和真实数据同样的格式，可以拿来测 replay.py
    with open(log_path, "w", encoding="utf-8") as log, open(sub_path, "w", encoding="utf-8") as subs:
        for condition in CONDITIONS:
            for profile in SIM["profiles"]:
                for i in range(args.students):
                    sid = "%s_%02d" % (profile, i)
                    # 同一个学生在三个对照组里用同一个随机种子，保证可比
                    seed = "%d-%s" % (args.seed, sid)
                    sim = SimStudent(sid, profile, random.Random(seed))
                    if args.backend == "mock_llm":
                        gen = MockLLMHints(random.Random(seed + "-hints"))
                    elif args.backend == "deepseek":
                        gen = hints.DeepSeekHints(tutor.CFG.get("deepseek_model", "deepseek-flash"))
                    elif args.backend == "claude":
                        gen = hints.ClaudeHints(tutor.CFG.get("claude_model", "claude-opus-5-5"))
                    else:
                        gen = hints.TemplateHints(tutor.CFG.get("hint_prompt", hints.DEFAULT_PROMPT))
                    for row in run_episode(sim, condition, bank, gen):
                        log.write(json.dumps(row, ensure_ascii=False) + "\n")
                        if condition == "full":
                            subs.write(json.dumps({"student_id": sid, "exercise_id": row["exercise"],
                                                   "code": bank[row["exercise"]]["solution"]["code"]
                                                   if row["submission"].endswith("solution.py")
                                                   else next(b["code"] for b in bank[row["exercise"]]["bugs"]
                                                             if b["path"] == row["submission"]),
                                                   "order": row["step"]}, ensure_ascii=False) + "\n")
            print("  finished condition: %s" % condition)
    with open(os.path.join(out, "config.json"), "w", encoding="utf-8") as f:
        json.dump({"args": vars(args), "sim": {k: (v if k != "learn" else {str(a): b for a, b in v.items()})
                                               for k, v in SIM.items()},
                   "tutor": tutor.CFG}, f, ensure_ascii=False, indent=2)
    print("Log written to %s\n" % log_path)

    import evaluate
    evaluate.main([log_path])


if __name__ == "__main__":
    main()
