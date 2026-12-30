"""对照实验：让两组各自决定帮助等级、写提示。

  python3 compare_llm/run.py          用 DeepSeek 正式运行（中途断了再运行一次，会接着跑）
  python3 compare_llm/run.py --fake   用假的 LLM 跑一遍流程，不联网、不花钱

DeepSeek 密钥：环境变量 DEEPSEEK_API_KEY，或 deepseek_key.txt（放在上一层文件夹，或旁边的 tutor 文件夹里）。

做的事：
  比较一：纯 LLM 对每次提交选等级，重复 3 次（第 1 次用来比较，3 次一起看稳不稳定）。系统的等级已在 cases.json 里。
  比较二：20 份代码，两组各写一条提示。系统：固定等级 -> LLM 写 -> 防泄露检查，不安全就换模板。
          纯 LLM：自己选等级、自己写，不检查（只记录检查会不会拦）。
结果：out/calls.jsonl（每次调用一行）、out/hints.json（给打分页面用）、out/key.json（来源，打完分再看）。
"""
import argparse
import json
import os
import random
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import common
import guardrail
import hints

REPEATS = 3
TRIES = 4
SEED = 20261229
WORKERS = 6
NO_LLM = ("syntax_error", "load_error", "missing_function", "timeout", "crashed")  # 系统对这几种直接用模板
TOPICS = {"KC1": "variables and expressions", "KC2": "conditions", "KC3": "for loops", "KC4": "while loops",
          "KC5": "lists", "KC6": "strings", "KC7": "functions and return"}  # 提示词是英文，知识点也用英文名
KEY_FILES = [os.path.join(common.ROOT, "deepseek_key.txt"),
             os.path.join(os.path.dirname(common.ROOT), "tutor", "deepseek_key.txt")]


# ---------- 纯 LLM 的提示词 ----------

def history_text(case):
    if not case["history"]:
        return "(no earlier submissions)"
    lines = []
    for i, h in enumerate(case["history"], 1):
        topics = ", ".join(TOPICS[k] for k in h["kcs"])
        lines.append("%d. %s [topics: %s]: %s, %d/%d tests passed"
                     % (i, h["exercise"], topics, "passed" if h["passed"] else "failed",
                        h["tests_passed"], h["tests_total"]))
    return "\n".join(lines)


def plain_prompt(case, spec):
    """和系统用的 hints.build_prompt 信息相同，但不给系统的判断（错在哪个知识点、等级），改给作答历史。"""
    result = case["result"]
    with open(os.path.join(spec["_folder"], "solution.py"), encoding="utf-8") as f:
        solution = f.read()
    failed = [t for t in result["tests"] if t["outcome"] != "passed"][:3]
    error = "\nError: %s" % result["error"] if result.get("error") else ""
    levels = "\n".join("- %s: %s" % (k, hints.LEVEL_INSTRUCTIONS[k]) for k in common.LEVELS)
    return (
        "You are a tutor for a first-year Python course. Decide how much help the student needs, "
        "then write one short hint for the student.\n\n"
        "Exercise: %s\n\nStudent code:\n```python\n%s\n```\n\n"
        "Test result: status=%s, error types=%s, failing tests=%s%s\n"
        "This is failed attempt number %d on this exercise.\n\n"
        "The student's earlier submissions, oldest first:\n%s\n\n"
        "Reference solution (for your understanding only, NEVER show it or any line of it):\n"
        "```python\n%s\n```\n\n"
        "Help levels, from least to most help:\n%s\n\n"
        "Use the student's history to judge whether this is a slip or something they have not learned yet. "
        "Give little help if the student will probably fix the code on the next try, and more help if they "
        "probably will not.\n\n"
        "Reply with one JSON object and nothing else: "
        '{"help_level": "retry" or "concept" or "partial_code", "hint": "the hint text"}'
        % (spec["description"], case["code"], result["status"], result["error_types"], failed, error,
           case["failed_attempts"], history_text(case), solution, levels))


def parse_plain(text):
    """取出 JSON；格式不对就报错，外面会重试。"""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON in reply")
    data = json.loads(m.group(0), strict=False)
    level, hint = data.get("help_level"), data.get("hint")
    if level not in common.LEVELS or not isinstance(hint, str) or not hint.strip():
        raise ValueError("bad help_level or hint")
    return {"level": level, "hint": hint.strip()}


def parse_system(text):
    if not text.strip():
        raise ValueError("empty reply")
    return {"hint": text.strip()}


# ---------- 调用 ----------

class FakeLLM:
    """假的 LLM：随机选等级，偶尔返回坏格式，用来检查流程和重试。"""

    def __init__(self):
        self.usage = {"input_tokens": 0, "output_tokens": 0}
        self.rng = random.Random(1)

    def call(self, prompt):
        if self.rng.random() < 0.1:
            return "sorry, no JSON here" if "help_level" in prompt else ""
        text = "Fake hint %d: look at the first failing test again." % self.rng.randrange(10 ** 6)
        if '"help_level"' not in prompt:
            return text
        return "```json\n%s\n```" % json.dumps({"help_level": self.rng.choice(common.LEVELS), "hint": text})


def find_key():
    if os.environ.get("DEEPSEEK_API_KEY", "").strip():
        return True
    for path in KEY_FILES:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                os.environ["DEEPSEEK_API_KEY"] = f.read().strip()
            return True
    return False


class Runner:
    """并行调用，每次成功就写一行到 calls.jsonl；已经有的不再调用。"""

    def __init__(self, llm, path, wait):
        self.llm, self.path, self.wait = llm, path, wait
        self.lock, self.done, self.errors = threading.Lock(), {}, []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    r = json.loads(line)
                    self.done[r["job"]] = r

    def one(self, job):
        name, prompt, parse = job
        for attempt in range(TRIES):
            try:
                out = dict(parse(self.llm.call(prompt)), job=name, tries=attempt + 1)
                break
            except Exception as e:  # 网络或格式问题：等一下再试
                error = "%s: %s" % (type(e).__name__, str(e)[:200])
                time.sleep(self.wait * 2 ** attempt)
        else:
            with self.lock:
                self.errors.append((name, error))
            return
        with self.lock:
            self.done[name] = out
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
            if len(self.done) % 50 == 0:
                print("  已完成 %d 次调用" % len(self.done), flush=True)

    def run(self, jobs):
        todo = [j for j in jobs if j[0] not in self.done]
        print("共 %d 次调用，还要做 %d 次" % (len(jobs), len(todo)), flush=True)
        if not todo:
            return
        self.one(todo[0])   # 先试一次：密钥或网络有问题就马上停，不用等几百次失败
        if self.errors:
            return
        with ThreadPoolExecutor(WORKERS) as pool:
            list(pool.map(self.one, todo[1:]))


def make_jobs(cases):
    jobs = []
    for c in cases["need"]:
        prompt = plain_prompt(c, common.load_spec(c["exercise"]))
        jobs += [("plain/%s/%d" % (c["id"], k), prompt, parse_plain) for k in range(1, REPEATS + 1)]
    for c in cases["hints"]:
        spec = common.load_spec(c["exercise"])
        jobs.append(("plain/%s/1" % c["id"], plain_prompt(c, spec), parse_plain))
        if c["result"]["status"] not in NO_LLM:
            jobs.append(("system/%s" % c["id"],
                         hints.build_prompt(c["system_level"], spec, c["result"], c["code"]), parse_system))
    return jobs


# ---------- 整理成要打分的提示 ----------

def system_hint(case, spec, done):
    """和 tutor.process 的第 4、5 步一样：LLM 写 -> 检查 -> 不安全就换模板。"""
    template, level = hints.TemplateHints(), case["system_level"]
    if case["result"]["status"] in NO_LLM:
        raw = template.generate(level, spec, case["result"], case["code"])
    else:
        raw = done["system/%s" % case["id"]]["hint"]
    safe, reason = guardrail.check(raw, spec, level, case["code"])
    final = raw
    if not safe:
        final = template.generate(level, spec, case["result"], case["code"])
        if not guardrail.check(final, spec, level, case["code"])[0]:
            final = template.generate("retry", spec, case["result"], case["code"])
    return {"level": level, "hint": final, "hint_before_guardrail": raw, "guardrail_safe": safe,
            "guardrail_reason": reason}


def build_outputs(cases, done, folder):
    rng = random.Random(SEED)
    page, key = [], {}
    for c in cases["hints"]:
        spec = common.load_spec(c["exercise"])
        plain = done["plain/%s/1" % c["id"]]
        safe, reason = guardrail.check(plain["hint"], spec, plain["level"], c["code"])
        both = {"system": system_hint(c, spec, done),
                "plain": {"level": plain["level"], "hint": plain["hint"], "guardrail_safe": safe,
                          "guardrail_reason": reason}}
        order = common.GROUPS[:]
        rng.shuffle(order)
        failing = [t for t in c["result"]["tests"] if t["outcome"] != "passed"][:3]
        page.append({"id": c["id"], "exercise": c["exercise"], "task": spec["zh"], "code": c["code"],
                     "failing": failing, "hints": [both[g]["hint"] for g in order]})
        key[c["id"]] = {"order": order, "groups": both}
    rng.shuffle(page)
    common.save_json(os.path.join(folder, "hints.json"), page)
    common.save_json(os.path.join(folder, "key.json"), key)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fake", action="store_true")
    args = ap.parse_args()
    if args.fake:
        llm = FakeLLM()
    else:
        if not find_key():
            print("找不到 DeepSeek 密钥。请把 deepseek_key.txt 放到下面任一位置：\n  " + "\n  ".join(KEY_FILES))
            return 1
        llm = hints.DeepSeekHints(common.load_json(os.path.join(common.ROOT, "config.json"))["deepseek_model"])
    folder = common.out_dir(args.fake)
    cases = common.load_json(common.CASES)
    runner = Runner(llm, os.path.join(folder, "calls.jsonl"), 0 if args.fake else 2)
    jobs = make_jobs(cases)
    start = time.time()
    runner.run(jobs)
    print("用时 %.0f 秒；这次用掉 token：输入 %d，输出 %d"
          % (time.time() - start, llm.usage["input_tokens"], llm.usage["output_tokens"]))
    missing = [j[0] for j in jobs if j[0] not in runner.done]
    if missing:
        print("还有 %d 次没成功，例如 %s。" % (len(missing), runner.errors[0]))
        print("如果是密钥或余额问题，解决后再运行同一条命令，会接着跑。")
        return 1
    if os.path.exists(os.path.join(folder, "ratings.json")):
        print("已经开始打分了，不重新生成打分用的提示。")
        return 0
    build_outputs(cases, runner.done, folder)
    print("全部完成。下一步打分：python3 compare_llm/rate.py%s" % (" --fake" if args.fake else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
