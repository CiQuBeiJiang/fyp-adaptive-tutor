"""把 ProgFeed 数据集转成 replay.py 能读的格式。

  git clone --depth 1 https://github.com/umass-ml4ed/progFeed-dataset-public progfeed
  python3 datasets/progfeed_to_jsonl.py progfeed/all_submissions_consolidated.csv datasets/progfeed.jsonl
  python3 replay.py datasets/progfeed.jsonl --fit

ProgFeed: Heickal & Lan (2026), UMass CS110, CC BY 4.0。数据本身不放进本仓库，用的时候自己 clone。
每行 = 一个学生在某个时间对某个函数的一次提交。只保留 progfeed_qmatrix.json 里有的函数；
同一个学生对同一个函数、代码没变的重复提交（function_changed == False）去掉，因为它不是新的作答证据。
"""
import csv
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main(argv):
    if len(argv) != 2:
        print(__doc__)
        return 1
    with open(os.path.join(HERE, "progfeed_qmatrix.json"), encoding="utf-8") as f:
        qm = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    csv.field_size_limit(10 ** 8)
    kept = dropped_scope = dropped_same = 0
    rows = []
    with open(argv[0], encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = "%s/%s" % (r["lab"], r["function_name"])
            if key not in qm:
                dropped_scope += 1
                continue
            if r["function_changed"] == "False":
                dropped_same += 1
                continue
            mask = json.loads(r["testcase_mask"]) if r["testcase_mask"] else None
            if mask:
                passed, total = sum(mask), len(mask)
            else:
                passed, total = (1, 1) if r["status"] == "passed" else (0, 1)
            rows.append({
                "student_id": r["student_id"],
                "exercise_id": key,
                "kcs": qm[key],
                "tests_passed": passed,
                "tests_total": total,
                "order": r["submission_timestamp"],
                "arm": r["ai_feedback_type"],   # no_feedback / tc / nl：ProgFeed 随机分的反馈组，calibrate.py 用
            })
            kept += 1
    rows.sort(key=lambda x: (x["student_id"], x["order"], x["exercise_id"]))
    with open(argv[1], "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("kept %d rows; dropped %d out of scope, %d unchanged resubmissions -> %s"
          % (kept, dropped_scope, dropped_same, argv[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
