# FYP 自适应辅导系统（骨架版）

> Adaptive LLM tutor for introductory Python (University of Reading final year project). Docs below are in Chinese.

整套流程都能跑了。题库 24 道（`exercises/`），可以随时增删。只用 Python 自带的库。

最新结果见 [`docs/first_results_2026-12-17.md`](docs/first_results_2026-12-17.md)。

```
学生代码 → 判题器 → 知识点证据 → BKT 更新掌握度 → 规则选帮助等级
        → 生成提示（默认离线模板 / 可选 Claude）→ 防泄露检查 → 选下一题 → 保存学生状态
```

## 网页界面（推荐演示用）

```bash
cd ~/Documents/主文件夹/2026项目/FYP/tutor
python3 webapp.py          # 然后用浏览器打开 http://localhost:8000 ，Ctrl+C 停止
```

右上角填学生名字（只能用字母、数字、_、-），左边做题，提交后显示每个测试的结果和提示，
右边是各知识点掌握度（这次提交前后的变化也会标出来）和题目列表（点一下可以换题）。
记录和命令行版一样存在 `students/<名字>.json`。界面代码在 `webapp.py` 和 `web/index.html`。

## 怎么跑（命令行）

```bash
cd ~/Documents/主文件夹/2026项目/FYP/tutor

python3 demo.py                              # 演示：虚拟学生跟着系统做 4 道题，每一步都打印出来
python3 tutor.py next   alice                # 给学生 alice 推荐下一道题
python3 tutor.py submit alice sum_to 答案.py  # alice 交代码，看判题结果、掌握度变化、提示、下一题
python3 tutor.py status alice                # 看 alice 各知识点的掌握度
python3 tutor.py reset  alice                # 清空 alice

python3 run_examples.py                      # 只测判题器：所有示例代码判一遍
python3 grade.py sum_to 答案.py               # 只判题，不更新学生
```

每个学生的状态和每次提交的完整记录存在 `students/<名字>.json`，以后做评估直接读这个文件。

## 文件对应系统的哪一块

| 文件 | 作用 | 方法论里对应 |
|---|---|---|
| `grader.py` `harness.py` | 判题：子进程跑测试，超时保护，输出错误类型和知识点证据 | RQ1：代码运行证据 |
| `repair.py` | 自动试"只改一处能不能改对"，用改动位置判断错在哪个知识点 | RQ1：错误 → 知识点 |
| `bkt.py` | BKT 更新掌握度（参数在 `config.json`） | 学习者模型 |
| `policy.py` | 选帮助等级：retry / concept / partial_code | RQ2：规则表 |
| `hints.py` | 生成提示：`TemplateHints`（默认）、`DeepSeekHints`、`ClaudeHints` | 提示生成 |
| `try_llm.py` | 小规模试跑真实 LLM，出人工打分报告和费用估算 | 提示质量评估 |
| `guardrail.py` | 检查提示有没有泄露标准答案，泄露就换成安全的模板提示 | 防泄露 |
| `selector.py` | 选下一题 | 自适应选题 |
| `tutor.py` | 把上面串起来 + 命令行 | 系统架构图 |
| `store.py` | 存学生状态 | |
| `webapp.py` `web/index.html` | 网页界面（本机网站） | 系统实现 / 演示 |
| `simulate.py` `evaluate.py` | 模拟学生、对照实验、评估指标 | RQ3：离线评估 |
| `replay.py` | 真实数据重放 | 可选：真实数据评估 |
| `calibrate.py` | 用 ProgFeed 真实作答序列校准模拟学生参数 | 模拟学生是否可信 |
| `experiments.py` | 多种子模拟、KC7 修正前后、校准前后、参数敏感性分析 | RQ3：结果稳不稳 |

## 几条规则（都可以改，改完写进方法论）

**错在哪个知识点**（`grader.py` 的 `diagnose`，按顺序试，前面定下来就不往后走）：
1. 错误类型就能说明的：全部返回 None、参数个数不对、用了 `print` 的返回值 → KC7；变量没赋值就用 → KC1；死循环 → KC4 / KC3；下标越界 → KC5 / KC6。
2. 只改一处就能全过的（`repair.py`）：改哪里，就算哪里的知识点。只是固定文字拼错或标点抄错，算**其他（非知识点错误）**，不更新掌握度；差的是空格或引号，算 KC6。
3. 只有空列表、0、1 这类边界输入错 → KC2（漏了特殊情况）。
4. 改一处不能全对，但原来过的都还过、没过的至少多过一半 → 也按改动位置算。
5. 都不行才怪本题所有知识点。
判断方式记在 `diagnosis.by`。具体改法只留在判题结果里做研究，不给学生看，也不存进学生记录。

**帮助等级**（`policy.py`）：本题第 1 次错给 retry，第 2 次给 concept，第 3 次起给 partial_code；
出错知识点掌握度 ≥ 0.6 降一级（多半是失误），< 0.2 升一级（确实不会）；语法错误和非知识点错误固定 retry。

**选下一题**（`selector.py`）：当前题没过就继续做；过了就在没做过的题里，
选"未掌握知识点最少"的那道（一次只加一个难点），一样多就选掌握度更低的。掌握线 0.95。

**防泄露**（`guardrail.py`）：提示里出现完整函数定义，或者标准答案里的某一行原样出现（忽略空格），就判为泄露。

## 模拟学生和评估（不需要真人）

```bash
python3 simulate.py                  # 每种水平(新手/中等/较好)各 20 个模拟学生 × 3 个对照组，几秒跑完
python3 simulate.py --students 50 --seed 1
python3 evaluate.py results/<时间>/log.jsonl     # 重新算指标（simulate 跑完会自动算）
python3 replay.py   results/<时间>/submissions.jsonl   # 真实数据接口，先用模拟数据试
```

- **模拟学生**（`simulate.py`）：每个学生有系统看不到的"真实掌握情况"，按假设的规则答题、看提示后学习，
  看到 partial_code 还可能直接照抄（模拟过度依赖）。所有假设参数都在文件顶部 `SIM` 里，报告里要写明。
- **对照组**：`full`（完整系统）、`no_learner_model`（不用 BKT，只按错几次升级、固定顺序选题）、`no_guardrail`（不做防泄露）。
  同一个学生在三组里用同一个随机种子，保证可比。
- **指标**（`evaluate.py` 顶部有完整说明）：学习效果（最终掌握比例、提升）、BKT 估计误差（对比"答对比例"这种朴素估计）、
  帮助等级合适率 / 过度帮助 / 帮助不足、泄露率（防泄露前 / 后）。结果存成 `summary.md` 和 `summary.csv`。
- **泄露率**：默认用 `mock_llm`（一个假 LLM，20% 的概率把答案的一行塞进提示），只是用来验证防泄露检查和指标能用，
  不是真实 LLM 的泄露率。有经费后用 `--backend claude` 跑真实的。
- **真实数据**（`replay.py`）：按时间顺序重放真实提交，看 BKT 预测"下次能不能交对"的 AUC / RMSE，对比"整体通过率"基线。
  支持两种格式：带代码的（用本系统判题器重新跑），或者带测试结果 + KC 标注的（给 ProgFeed 这类数据集用，不用跑代码）。

## 真实数据：ProgFeed

```bash
git clone --depth 1 https://github.com/umass-ml4ed/progFeed-dataset-public progfeed   # 数据不放进本仓库
python3 datasets/progfeed_to_jsonl.py progfeed/all_submissions_consolidated.csv datasets/progfeed.jsonl
python3 replay.py datasets/progfeed.jsonl --fit       # 拟合 BKT 参数，并和简单基线比较
```

ProgFeed 题目到知识点的对应（Q-matrix）在 `datasets/progfeed_qmatrix.json`，是人工标的，可以改。

```bash
python3 calibrate.py datasets/progfeed.jsonl          # 校准模拟学生 -> datasets/sim_calibrated.json
python3 experiments.py all                            # KC7 修正、校准前后、敏感性分析 -> results/experiments/
```
结果和解读见 `docs/results_2026-12-31.md`。

## 用真实 LLM 生成提示（DeepSeek）

默认提示是离线模板。换成 DeepSeek（`deepseek-flash`，OpenAI 兼容接口，只用自带库调用）：

1. 在 [DeepSeek 开放平台](https://platform.deepseek.com/) 注册、充值几块钱、创建 API key。
2. 把 key 存到这个文件夹里的 `deepseek_key.txt`（只写 key 一行）。这个文件已经写进 `.gitignore`，不会被提交。
   也可以用环境变量 `export DEEPSEEK_API_KEY=...`。**别把 key 贴到聊天或代码里。**
3. 先小规模试跑：`python3 try_llm.py`（3 道题 × 3 份错误代码 × 3 个等级 = 27 条提示），
   报告在 `llm_trials/<时间>/report.md`，每条提示下面留了人工打分的位置。
4. 网页里用：`TUTOR_HINTS=deepseek python3 webapp.py`；模拟评估用：`python3 simulate.py --backend deepseek`。

没有 key、网络出错或额度用完时，会自动退回模板提示（提示末尾会注明），系统不会崩。LLM 生成的提示一样要过防泄露检查。
给 LLM 的提示词在 `hints.py` 的 `build_prompt`，Claude 和 DeepSeek 共用同一份，方便以后比较。
提示词有两版：`v1`（第一次试跑，`compare_llm` 对照实验冻结用的就是它）和 `v2`（2026-12-30，默认，`config.json` 的 `hint_prompt`）。
`python3 try_llm.py --all --prompt v1` 可以跑旧版，`python3 try_llm.py --summary llm_trials/A llm_trials/B` 对比自动指标。

费用（2026-12-24 官方价格，高峰时段翻倍）：一条提示大约 400 个输入 token、150 个输出 token。
试跑 27 条约 $0.01；全部 24 道题（216 条）约 $0.06；完整模拟评估（每种水平 30 人 × 3 组，约 3,500 条）约 $0.5–1，但要跑一两个小时。

也可以接 Claude：`pip3 install anthropic`，登录后用 `TUTOR_HINTS=claude`。

## 怎么加自己的题

1. 复制 `exercises/_template`，文件夹改成题目名
2. 改 `exercise.json`：`description`（给学生看的英文题目）、`function`、`kcs`、`tests`（`args` + `expected`，列表参数要再包一层 `[[1, 2]]`）
3. 写 `solution.py`（判题自检用，partial_code 骨架和防泄露检查也用它）
4. 在 `buggy/` 里放错误代码，第一行写 `# 预期: wrong_answer  说明`
5. 跑 `python3 run_examples.py`，全部 OK 就加好了；可选 `"order": 1` 控制推荐顺序

## 注意

- 判题器是轻量沙箱（独立子进程 + 每个测试 1 秒超时 + CPU/内存限制），不防恶意代码。
- 提示是给学生看的，所以是英文；这份说明是中文。
