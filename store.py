"""学生状态：每个学生一个 JSON 文件，放在 students/ 下。"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
STUDENTS_DIR = os.path.join(HERE, "students")


def _path(student_id):
    return os.path.join(STUDENTS_DIR, "%s.json" % student_id)


def new_student(student_id, kc_ids, p_init):
    return {
        "id": student_id,
        "mastery": {kc: p_init for kc in kc_ids},
        "attempts": {},      # 每道题提交了几次
        "passed": [],        # 已通过的题
        "current": None,     # 当前在做的题
        "history": [],       # 每次提交的完整记录（以后做评估用）
    }


def load(student_id, kc_ids, p_init):
    if os.path.exists(_path(student_id)):
        with open(_path(student_id), encoding="utf-8") as f:
            return json.load(f)
    return new_student(student_id, kc_ids, p_init)


def save(student):
    os.makedirs(STUDENTS_DIR, exist_ok=True)
    with open(_path(student["id"]), "w", encoding="utf-8") as f:
        json.dump(student, f, ensure_ascii=False, indent=2)


def reset(student_id):
    if os.path.exists(_path(student_id)):
        os.remove(_path(student_id))
