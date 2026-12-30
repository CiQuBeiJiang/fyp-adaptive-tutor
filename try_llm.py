"""小规模试跑真实 LLM：拿几道题的错误代码，三个帮助等级各生成一条提示，
过一遍防泄露检查，把结果写成一份方便人工看的报告。

  python3 try_llm.py                                  默认 3 道题 × 每题 3 份错误代码 × 3 个等级 = 27 次调用
  python3 try_llm.py --exercises sum_to is_prime      指定题目
  python3 try_llm.py --all                            全部 24 道题（72 份错误代码 × 3 = 216 次调用）
  python3 try_llm.py --backend claude                 换成 Claude（默认 deepseek）
  python3 try_llm.py --all --prompt v1                用旧版提示词（默认 v2，见 hints.PROMPT_VERSIONS）
  python3 try_llm.py --summary llm_trials/A llm_trials/B   不调用 API，只对比几次试跑的自动指标

结果在 llm_trials/<时间>/：report.md（给人看，适合人工打分）和 hints.jsonl（每条一行）。
最后会打印 token 用量和按 DeepSeek 官方价格估算的费用。
"""
import argparse
import datetime
import glob
import json
import os
import re

import grader
import guardrail
import hints
import tutor

# DeepSeek 官方价格（美元 / 每百万 token），2026-12-24 查自 https://api-docs.deepseek.com/quick_start/pricing
# 高峰时段（UTC 周一到周五 01:00-04:00、06:00-10:00）价格翻倍，下面按高峰价估最坏情况。
PRICES = {
    "deepseek-flash": {"input": 0.30, "output": 1.20},
    "deepseek-v4-pro": {"input": 1.32, "output": 3.96},
}
LEVELS = ["retry", "concept", "partial_code"]
DEFAULT_EXERCISES = ["sum_to", "is_prime", "count_vowels"]
HEADER = re.compile(r"^(def|for|while|if|elif|else|try|except)\b")


def code_lines(text):
    """提示里代码块中的非空、非注释行。"""
    lines = []
    for block in re.findall(r"```(?:python)?\n(.*?)```", text, re.S):
        for line in block.splitlines():
            st = line.strip()
            if st and not st.startswith("#"):
                lines.append(st)
    return lines


def measures(row):
    """自动指标（只是粗略的数，不能代替人工打分）：
    words        提示的英文词数
    code_lines   代码块里的行数
    filled       代码块里既不是结构行、也不是 ... 的行数（= 骨架里替学生写好的语句）
    blank_ratio  代码块里挖空（...）的语句占全部非结构语句的比例
    """
    text = row["hint"]
    lines = code_lines(text)
    body = [l for l in lines if not HEADER.match(l)]
    blanks = [l for l in body if l.startswith("...") or l.endswith("...") or l == "pass"]
    return {"words": len(re.findall(r"[A-Za-z']+", text)), "code_lines": len(lines),
            "filled": len(body) - len(blanks),
            "blank_ratio": round(len(blanks) / len(body), 3) if body else None}


def summarise(rows):
    out = {}
    for level in LEVELS:
        rs = [r for r in rows if r["level"] == level and r.get("source") != "template"]
        if not rs:
            continue
        m = [measures(r) for r in rs]
        br = [x["blank_ratio"] for x in m if x["blank_ratio"] is not None]
        out[level] = {"n": len(rs),
                      "mean_words": round(sum(x["words"] for x in m) / len(m), 1),
                      "with_code": sum(x["code_lines"] > 0 for x in m),
                      "mean_filled_lines": round(sum(x["filled"] for x in m) / len(m), 2),
                      "mean_blank_ratio": round(sum(br) / len(br), 3) if br else None,
                      "guardrail_flagged": sum(not r["guardrail_safe"] for r in rs)}
    return out


def print_summary(paths):
    print("%-28s %-13s %4s %6s %5s %7s %6s %5s" % ("run", "level", "n", "words", "code", "filled", "blank", "flag"))
    for p in paths:
        with open(os.path.join(p, "hints.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(l) for l in f]
        for level, v in summarise(rows).items():
            print("%-28s %-13s %4d %6.1f %5d %7.2f %6s %5d" % (
                os.path.basename(p.rstrip("/")), level, v["n"], v["mean_words"], v["with_code"],
                v["mean_filled_lines"], v["mean_blank_ratio"], v["guardrail_flagged"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exercises", nargs="*", default=None)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--backend", default="deepseek", choices=["deepseek", "claude", "template"])
    ap.add_argument("--prompt", default=hints.DEFAULT_PROMPT, choices=sorted(hints.PROMPT_VERSIONS))
    ap.add_argument("--summary", nargs="+", metavar="TRIAL_DIR")
    args = ap.parse_args()
    if args.summary:
        print_summary(args.summary)
        return

    names = grader.list_exercises() if args.all else (args.exercises or DEFAULT_EXERCISES)
    cfg = dict(tutor.CFG, hint_backend=args.backend, hint_prompt=args.prompt)
    gen = hints.get_generator(cfg)
    out = os.path.join(grader.HERE, "llm_trials", datetime.datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + args.prompt)
    os.makedirs(out, exist_ok=True)

    rows, md = [], ["# LLM hint trial (%s, prompt %s, %s)\n" % (args.backend, args.prompt, datetime.date.today()),
                    "每条提示后面留了人工打分的位置（1-5 分）：准确吗？符合这个帮助等级吗？有没有直接给答案？\n"]
    for name in names:
        spec = grader.load_exercise(name)
        md.append("\n## %s — %s\n" % (name, spec.get("title_en") or spec.get("title", "")))
        for path in sorted(glob.glob(os.path.join(spec["_folder"], "buggy", "*.py"))):
            with open(path, encoding="utf-8") as f:
                code = f.read()
            result = grader.grade(name, path)
            md.append("\n### %s  (%s)\n\n```python\n%s```\n" % (os.path.basename(path), result["status"], code))
            if result["status"] == "all_passed":
                continue
            for level in LEVELS:
                before = getattr(gen, "usage", {}).get("calls", 0)
                text = gen.generate(level, spec, result, code)
                used_llm = getattr(gen, "usage", {}).get("calls", 0) > before and "[note:" not in text
                safe, reason = guardrail.check(text, spec, level, code)
                rows.append({"exercise": name, "submission": os.path.basename(path), "status": result["status"],
                             "error_types": result["error_types"], "level": level, "backend": gen.name, "prompt": args.prompt,
                             "source": "llm" if used_llm else "template",
                             "hint": text, "guardrail_safe": safe, "guardrail_reason": reason})
                md.append("**%s**%s\n\n> %s\n\n人工打分：准确 _ / 等级合适 _ / 没泄露 _\n"
                          % (level, "" if safe else "  ⚠️ 防泄露检查：%s" % reason,
                             text.replace("\n", "\n> ")))
            print("  %s / %s done" % (name, os.path.basename(path)))

    with open(os.path.join(out, "hints.jsonl"), "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(os.path.join(out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    summary = summarise(rows)
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    leaks = sum(not r["guardrail_safe"] for r in rows)
    print("\n%d hints, %d flagged by guardrail (%.0f%%)" % (len(rows), leaks, 100.0 * leaks / max(len(rows), 1)))
    usage = getattr(gen, "usage", None)
    if usage:
        print("LLM calls: %d (failed, used template instead: %d)" % (usage["calls"], usage["failures"]))
        if usage["failures"]:
            print("  last error: %s" % getattr(gen, "last_error", "?"))
        print("Tokens: input %d, output %d" % (usage["input_tokens"], usage["output_tokens"]))
        price = PRICES.get(cfg.get("deepseek_model")) if args.backend == "deepseek" else None
        if price:
            cost = usage["input_tokens"] / 1e6 * price["input"] + usage["output_tokens"] / 1e6 * price["output"]
            print("Estimated cost (peak price): $%.4f" % cost)
    print_summary([out])
    print("Report: %s" % os.path.join(out, "report.md"))


if __name__ == "__main__":
    main()
