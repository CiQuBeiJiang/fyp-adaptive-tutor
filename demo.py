"""演示：一个虚拟学生跟着系统推荐做题。每道题先交两份错误代码，再交正确答案，
把系统每一步（判题、掌握度变化、提示等级、提示、下一题）打印出来。

  python3 demo.py
"""
import glob
import os

import grader
import store
import tutor

SID = "demo_student"
N_EXERCISES = 4


def main():
    store.reset(SID)
    student = tutor.load_student(SID)
    ex = tutor.next_exercise(student)
    store.save(student)
    print("=" * 70)
    tutor.show_exercise(ex)
    for _ in range(N_EXERCISES):
        if ex is None:
            break
        folder = os.path.join(grader.EXERCISES_DIR, ex)
        files = sorted(glob.glob(os.path.join(folder, "buggy", "*.py")))[:2]
        files.append(os.path.join(folder, "solution.py"))
        for f in files:
            print("=" * 70)
            print(">>> %s submits %s/%s" % (SID, ex, os.path.relpath(f, folder)))
            record = tutor.submit(SID, ex, f)
            tutor.show_record(record)
        ex = record["next_exercise"]
    print("=" * 70)
    tutor.show_status(tutor.load_student(SID))
    print("\nFull history saved in students/%s.json" % SID)


if __name__ == "__main__":
    main()
