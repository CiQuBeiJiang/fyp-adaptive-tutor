# 人工标注：检验"错误代码 → 知识点"判得准不准

从 ProgFeed 抽 100 份真实的错误代码，人工标出主要错在哪个知识点，再和判题器的 `kc_evidence` 对比。

```bash
git clone --depth 1 https://github.com/umass-ml4ed/progFeed-dataset-public progfeed
python3 labelling/make_exercises.py        # 10 道原题 -> labelling/exercises/
python3 labelling/sample.py progfeed       # 抽样 -> labelling/sample.json（种子固定，约半分钟）
pip3 install openpyxl
python3 labelling/build_sheet.py 输出文件夹  # -> 人工标注表.xlsx、复标表_20份.xlsx
```

**还没标完时，不要看判题器对这 100 份的判断。** `sample.json` 和表格里都没有写。

## 样本

- 10 道题，100 份代码：试标 10（每题 1 份）+ 正式 90；正式里随机 20 份隔一周复标。
- 每道题的份数是定好的（`sample.py` 的 `QUOTA`），不是按真实比例，目的是让各知识点都有样本。
  所以这里的准确率不能直接说成"全部真实提交上的准确率"。
- 去掉了：语法错误、只差变量名的重复代码、用本系统重跑能全过的、离开原文件就缺东西的、超过 30 行的。

## 和 `datasets/progfeed_qmatrix.json` 不一样的地方

`labelling/exercises/*/exercise.json` 的 `kcs` 在标注前定死，标完不能再改。

| 题目 | Q-matrix | 这里 | 原因 |
|---|---|---|---|
| is_prime | KC3, KC2, KC1 | **KC4**, KC2, KC1 | 原题明确要求用 while 循环 |
| average_scores | KC3, KC5, KC1 | 加 **KC2** | 迟交扣分要用 if / elif |
| move_task | KC5 | 加 **KC6** | 要返回指定格式的字符串 |

## 标完以后怎么算（标注前定好）

判题器对一份代码可能同时怪好几个知识点（答案不对时，默认怪这道题的所有知识点），人工只选一个主要的，
所以不能直接算一个 kappa。正式 90 份上算：

1. **命中率**：人工选的主要知识点在不在判题器怪的知识点里；同时报告平均怪了几个，怪得越多越容易命中。
2. **严格准确率**：判题器只怪了一个，而且就是人工选的那个。
3. **每个知识点各算一个 Cohen's kappa**：判题器有没有怪它，对比人工有没有标它（主要 + 其他）。
4. **对照**：永远怪这道题的所有知识点，看判题器比它好多少。classify_by_edges 和 combine_lists 只有一个候选知识点，单独列出。
5. **自己的一致性**：20 份复标和第一次的主要知识点算 Cohen's kappa。

选"文字抄写错"和"拿不准"的不进 1–4，单独报告有多少份。"文字抄写错"是判题器现在没有的一类。

题目、测试和学生代码来自 ProgFeed（Heickal & Lan 2026，CC BY 4.0），有改编。

## 第二批：30 份，只写哪里错

`sample.py progfeed --extra 30` 抽 30 份和上面 100 份不重复的代码（`sample30.json`），`build_sheet.py 输出文件夹 --extra 30` 做成表。
Xavier 只用自己的话写哪里错，Claude 按事先定好的 [`MAPPING.md`](MAPPING.md) 归到知识点。报告里要写明这个分工。
结果见 [`RESULTS30.md`](RESULTS30.md)。

## 第三批：检验改过的判题规则（30 份，`sample30b.json`，编号 P001–P030）

2026-12-27 按上面的结果改了判题规则（`grader.py` 的 `diagnose` 和 `repair.py`）：加"其他（非知识点错误）"、
参数个数和 print 返回值算 KC7、自动试"只改一处能不能改对"。

- 规则已经对着 `sample.json` 的代码和题库里的错误示例调过，也知道 N001–N030 的答案，**所以这些都不能证明改进有效**。
- P001–P030 和前面都不重复。判题规则在抽样前已提交；Xavier 填完、归类固定之前，不看判题器对它们的判断，也不改判题规则。
- 归类仍用 `MAPPING.md`，不改。
- 指标（填写前定好）：命中率、严格准确率、平均怪几个、合并 kappa、每个知识点的 kappa，新旧两版判题器在同样 30 份上比。
  旧版 = 提交 `34a4aee` 的 `grader.py`。另外报告判题器的"其他"和人工的"文字抄写错"有几份一致。
- count_strings 没有剩余样本，这一批只有 9 道题。
