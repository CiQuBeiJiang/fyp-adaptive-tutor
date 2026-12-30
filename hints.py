"""提示生成。两种后端，接口一样: generate(level, spec, result, student_code) -> 文本

  TemplateHints  默认，离线模板，不用 API，不花钱
  DeepSeekHints  调用 DeepSeek（TUTOR_HINTS=deepseek），key 见类里的说明
  ClaudeHints    可选，调用 Claude API（需要 pip install anthropic 并登录 / 设置 ANTHROPIC_API_KEY）

提示是给学生看的，所以用英文写。
"""
import os
import re

import grader

KC_CONCEPTS = {
    "KC1": "Check your arithmetic: `/` always gives a float, `//` rounds down to an int, "
           "and `*` and `/` are done before `+` and `-` unless you add brackets. "
           "Also make sure every variable has a value before you use it.",
    "KC2": "Check your conditions: think about the boundary values (is it `>` or `>=`?), "
           "and remember Python tests `if` / `elif` branches from top to bottom and stops at the first true one.",
    "KC3": "Check your for loop: `range(a, b)` stops *before* b, and an accumulator "
           "(like a running total) must be set up once *before* the loop, not inside it.",
    "KC4": "Check your while loop: something inside the loop must change so that the condition "
           "eventually becomes False, otherwise the loop never ends.",
    "KC5": "Check your list handling: valid indexes go from 0 to len(list) - 1, "
           "and think about special inputs such as negative numbers or a list with one item.",
    "KC6": "Check your string handling: indexes go from 0 to len(s) - 1, string comparisons are "
           "case-sensitive (`'A' != 'a'`), and methods like `.lower()` return a new string.",
    "KC7": "Your function must `return` its answer. `print` only shows a value on the screen; "
           "the caller receives None.",
}

ERROR_HINTS = {
    "returned_none": "Your function returned None. Did you use `print` instead of `return`, "
                     "or forget the `return` line?",
    "timeout": "Your code took too long. This usually means a loop that never stops.",
    "wrong_answer": "Your function returned a value, but not the expected one.",
    "runtime_error": "Your code crashed while running.",
}

OTHER_HINT = ("The logic of your code looks fine. Compare the text you return with the text the exercise "
              "asks for, letter by letter: check the spelling and the punctuation.")


def _first_failure(result):
    for t in result["tests"]:
        if t["outcome"] != "passed":
            return t
    return None


def _skeleton(spec, version="v1"):
    """标准答案的骨架: 保留 def / for / while / if 这些结构行，其余语句挖空成 ...。

    v1 把结构行原样保留（例如 `for i in range(1, n + 1):`），错误正好在这一行时等于给了改法；
    v2 只留关键字，条件和范围也挖空（`for ...:`）。compare_llm 用的是 v1（默认），不要改默认值。
    """
    path = os.path.join(spec["_folder"], "solution.py")
    if not os.path.exists(path):
        return None
    out = []
    keep = re.compile(r"^(def|for|while|if|elif|else)\b")
    with open(path, encoding="utf-8") as f:
        for line in f:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            indent = line[: len(line) - len(line.lstrip())]
            m = keep.match(stripped)
            if not m:
                out.append(indent + "...  # your code")
            elif version == "v1" or stripped.startswith(("def", "else")):
                out.append(line.rstrip())
            else:
                out.append(indent + m.group(1) + " ...:")
    return "\n".join(out)


class TemplateHints:
    name = "template"

    def __init__(self, prompt_version="v1"):
        # 不带参数时是 v1（compare_llm 用）；系统本身经 get_generator 用 config.json 的 hint_prompt
        self.prompt_version = prompt_version

    def generate(self, level, spec, result, student_code):
        if result["status"] == "syntax_error":
            e = result["error"]
            return ("Python could not read your code (%s on line %s: %s). "
                    "Check colons at the end of if/for/while/def lines, brackets and indentation."
                    % (e["type"], e["line"], e["message"]))
        if result["status"] in ("load_error", "missing_function", "timeout", "crashed"):
            msg = {"missing_function": "I could not find a function called `%s`." % spec["function"],
                   "timeout": ERROR_HINTS["timeout"],
                   "crashed": "Your program stopped unexpectedly.",
                   "load_error": "Your file crashed before any test could run."}[result["status"]]
            if result.get("error"):
                msg += " (%s: %s)" % (result["error"]["type"], result["error"]["message"])
            return msg

        t = _first_failure(result)
        parts = []
        # level 0: 指出哪个测试错了、什么类型的错
        if t["outcome"] == "runtime_error":
            e = t["error"]
            parts.append("%s(%s) crashed with %s on line %s: %s."
                         % (spec["function"], t["args"][1:-1], e["type"], e["line"], e["message"]))
        elif t["outcome"] == "timeout":
            parts.append("%s(%s) did not finish. %s" % (spec["function"], t["args"][1:-1], ERROR_HINTS["timeout"]))
        else:
            parts.append("%s(%s) should return %s, but your code returned %s."
                         % (spec["function"], t["args"][1:-1], t["expected"], t.get("got")))
            if t["outcome"] == "returned_none":
                parts.append(ERROR_HINTS["returned_none"])
        if grader.is_other_error(result):
            parts.append(OTHER_HINT)
            return " ".join(parts)
        if level == "retry":
            parts.append("Have another look at that case and try again.")
            return " ".join(parts)

        # level 1: 加上相关概念
        blamed = [kc for kc, v in result["kc_evidence"].items() if v == 0]
        for kc in blamed:
            if kc in KC_CONCEPTS and KC_CONCEPTS[kc] not in parts:
                parts.append(KC_CONCEPTS[kc])
        if level == "concept":
            return " ".join(parts)

        # level 2: 再给代码骨架
        sk = _skeleton(spec, getattr(self, "prompt_version", "v1"))
        if sk:
            parts.append("Here is the structure of one possible solution. Fill in the `...` lines:\n\n" + sk)
        return " ".join(parts[:-1]) + ("\n\n" + parts[-1] if sk else " " + parts[-1])


# v1：2026-12-27 第一次真实试跑用的版本。已冻结：compare_llm（和普通 LLM 的对照实验）用的就是它，不要改。
LEVEL_INSTRUCTIONS_V1 = {
    "retry": "Only tell the student which test failed and what kind of error it is. "
             "Do not explain how to fix it.",
    "concept": "Explain the programming concept behind the mistake in 2-4 sentences. "
               "Do not write any code that solves the exercise.",
    "partial_code": "Give a code skeleton with the control structure only; replace every statement "
                    "that does real work with `...`. Never give a complete working solution.",
}
LEVEL_INSTRUCTIONS = LEVEL_INSTRUCTIONS_V1  # 旧名字，compare_llm 在用

# v2（2026-12-30）：按第一次试跑的问题改。retry 有两条说多了（指出了改哪里），
# partial_code 在学生代码接近正确时骨架几乎就是答案，一条概念提示用了 for-else。
LEVEL_INSTRUCTIONS_V2 = {
    "retry": "In one or two short sentences, say which test failed (the input, the expected value and "
             "what the code gave) or what kind of error happened. Stop there: do not say where the bug is, "
             "why it happens or how to fix it, and do not mention any line, variable, operator or concept. "
             "No code.",
    "concept": "Explain the programming concept behind the mistake in 2-4 sentences, using only basic Python "
               "that a first-year student has met (no for-else, comprehensions, lambda or library functions). "
               "Do not point to the exact line or say what to change, and write no code that solves the exercise.",
    "partial_code": "Give a short code skeleton. Keep only the `def` line and the `for` / `while` / `if` / "
                    "`elif` / `else` header lines; you may replace a header's condition with `...`. Write every "
                    "other line as `...` followed by a short comment saying what that line should do. "
                    "The line or lines that would fix the student's mistake must be `...`. "
                    "Do not copy expressions from the reference solution, and never give a working solution. "
                    "Put one sentence before the skeleton naming the failing test.",
}
PROMPT_VERSIONS = {"v1": LEVEL_INSTRUCTIONS_V1, "v2": LEVEL_INSTRUCTIONS_V2}
DEFAULT_PROMPT = "v2"


def build_prompt(level, spec, result, student_code, version="v1"):
    """给 LLM 的提示词（Claude 和 DeepSeek 共用，方便公平比较）。

    version 默认 v1，这样 compare_llm 直接调用时结果不变；系统本身用 config.json 的 hint_prompt（默认 v2）。
    """
    with open(os.path.join(spec["_folder"], "solution.py"), encoding="utf-8") as f:
        solution = f.read()
    failed = [t for t in result["tests"] if t["outcome"] != "passed"][:3]
    wrong = [k for k, v in result["kc_evidence"].items() if v == 0]
    if grader.is_other_error(result):
        wrong = "none (the logic is right; only the spelling or punctuation of the output text is wrong)"
    return (
        "You are a tutor for a first-year Python course. Write one short hint for the student.\n\n"
        "Exercise: %s\n\nStudent code:\n```python\n%s\n```\n\n"
        "Grader result: status=%s, error types=%s, failing tests=%s\n"
        "Knowledge components the student got wrong: %s\n\n"
        "Reference solution (for your understanding only, NEVER show it or any line of it):\n"
        "```python\n%s\n```\n\nHelp level: %s. %s\nReply with the hint text only."
        % (spec["description"], student_code, result["status"], result["error_types"],
           failed, wrong,
           solution, level, PROMPT_VERSIONS[version][level])
    )


class LLMHints:
    """LLM 后端的共同部分：失败就退回模板，并统计调用次数和 token 用量（用来估算费用）。"""
    name = "llm"

    def __init__(self, prompt_version=DEFAULT_PROMPT):
        self.fallback = TemplateHints(prompt_version)
        self.prompt_version = prompt_version
        self.usage = {"calls": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0}

    def call(self, prompt):
        raise NotImplementedError

    def generate(self, level, spec, result, student_code):
        if result["status"] in ("syntax_error", "load_error", "missing_function", "timeout", "crashed"):
            # 这几种情况模板已经说清楚了，不用花钱调 LLM
            return self.fallback.generate(level, spec, result, student_code)
        self.usage["calls"] += 1
        try:
            text = self.call(build_prompt(level, spec, result, student_code, self.prompt_version)).strip()
            if not text:
                raise RuntimeError("empty reply")
            return text
        except Exception as e:  # 网络、没有 key、额度等问题都退回模板，系统不崩
            self.usage["failures"] += 1
            self.last_error = "%s: %s" % (type(e).__name__, str(e)[:200])
            return self.fallback.generate(level, spec, result, student_code) + \
                "\n[note: %s call failed (%s), used template hint]" % (self.name, type(e).__name__)


def read_secret(env_name, filename):
    """先看环境变量，再看本文件夹里的密钥文件（已在 .gitignore 里，不会被提交）。"""
    value = os.environ.get(env_name, "").strip()
    if value:
        return value
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    return ""


class DeepSeekHints(LLMHints):
    """用 DeepSeek 生成提示（OpenAI 兼容接口，只用 Python 自带的 urllib，不用装包）。

    API key: 环境变量 DEEPSEEK_API_KEY，或者本文件夹里的 deepseek_key.txt（只写 key 一行）。
    文档: https://api-docs.deepseek.com/
    """
    name = "deepseek"
    URL = "https://api.deepseek.com/chat/completions"

    def __init__(self, model="deepseek-flash", thinking=False, timeout=60, prompt_version=DEFAULT_PROMPT):
        super().__init__(prompt_version)
        self.model, self.thinking, self.timeout = model, thinking, timeout

    def call(self, prompt):
        import json
        import urllib.request
        key = read_secret("DEEPSEEK_API_KEY", "deepseek_key.txt")
        if not key:
            raise RuntimeError("no DeepSeek API key (set DEEPSEEK_API_KEY or create deepseek_key.txt)")
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": 800,
            "thinking": {"type": "enabled" if self.thinking else "disabled"},
        }
        req = urllib.request.Request(
            self.URL, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        usage = data.get("usage") or {}
        self.usage["input_tokens"] += usage.get("prompt_tokens", 0)
        self.usage["output_tokens"] += usage.get("completion_tokens", 0)
        return data["choices"][0]["message"].get("content") or ""


class ClaudeHints(LLMHints):
    """用 Claude 生成提示（需要 pip install anthropic，并登录或设置 ANTHROPIC_API_KEY）。"""
    name = "claude"

    def __init__(self, model, prompt_version=DEFAULT_PROMPT):
        super().__init__(prompt_version)
        self.model = model

    def call(self, prompt):
        import anthropic
        client = anthropic.Anthropic()
        response = client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": prompt}],
        )
        if response.stop_reason == "refusal":
            raise RuntimeError("model refused")
        self.usage["input_tokens"] += response.usage.input_tokens
        self.usage["output_tokens"] += response.usage.output_tokens
        return "".join(b.text for b in response.content if b.type == "text")


def get_generator(cfg):
    backend = os.environ.get("TUTOR_HINTS", cfg.get("hint_backend", "template"))
    if backend == "deepseek":
        return DeepSeekHints(cfg.get("deepseek_model", "deepseek-flash"),
                             prompt_version=cfg.get("hint_prompt", DEFAULT_PROMPT))
    if backend == "claude":
        return ClaudeHints(cfg.get("claude_model", "claude-opus-5-5"),
                           prompt_version=cfg.get("hint_prompt", DEFAULT_PROMPT))
    return TemplateHints(cfg.get("hint_prompt", DEFAULT_PROMPT))
