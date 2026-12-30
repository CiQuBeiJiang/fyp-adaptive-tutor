"""对照实验几个脚本共用的部分：读题目、读写文件。"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import grader  # noqa: E402

CASES = os.path.join(HERE, "cases.json")
LEVELS = ["retry", "concept", "partial_code"]
GROUPS = ["system", "plain"]


def out_dir(fake):
    """真实结果和假 LLM 的结果分开放，避免混在一起。"""
    path = os.path.join(HERE, "out_fake" if fake else "out")
    os.makedirs(path, exist_ok=True)
    return path


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    """先写临时文件再改名，中途断掉也不会留下半个文件。"""
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)


def grading_folder(name):
    return os.path.join(ROOT, "labelling", "exercises", name)


def load_spec(name):
    """写提示用的题目：英文题面、标准答案，函数名用学生写的那个（不是判题用的包装函数）。"""
    spec = grader.load_exercise(grading_folder(name))
    folder = os.path.join(HERE, "exercises", name)
    with open(os.path.join(folder, "description.txt"), encoding="utf-8") as f:
        spec["description"] = f.read().strip()
    spec["function"] = spec["student_function"]
    spec["_folder"] = folder
    return spec
