"""决定给哪一级帮助。

等级: 0 retry（只指出哪里错，让学生再试）
      1 concept（讲相关概念，不给代码）
      2 partial_code（给代码骨架，关键语句挖空）

规则（方法论里的规则表）:
  1. 先按本题已经错了几次定基础等级: 第 1 次错 -> 0，第 2 次 -> 1，第 3 次及以后 -> 2
  2. 再看出错知识点里掌握度最低的那个 m:
       m >= high_mastery  -> 降一级（多半是失误，不需要多帮）
       m <  low_mastery   -> 升一级（确实不会，多帮一点）
  3. 语法错误固定为 0：只需要指出哪一行有问题
  4. 非知识点错误（文字拼错、标点抄错）固定为 0：提醒检查文字就行，不用讲概念
"""

import grader

LEVELS = ["retry", "concept", "partial_code"]


def choose_level(result, mastery, failed_attempts, cfg):
    if result["status"] == "all_passed":
        return None
    if result["status"] == "syntax_error" or grader.is_other_error(result):
        return "retry"
    level = min(failed_attempts - 1, 2)
    blamed = [kc for kc, v in result["kc_evidence"].items() if v == 0]
    if blamed:
        m = min(mastery.get(kc, 0) for kc in blamed)
        if m >= cfg["high_mastery"]:
            level -= 1
        elif m < cfg["low_mastery"]:
            level += 1
    return LEVELS[max(0, min(level, 2))]


def choose_level_attempts_only(result, failed_attempts):
    """对照组：不看掌握度，只按错了几次升级。"""
    if result["status"] == "all_passed":
        return None
    if result["status"] == "syntax_error" or grader.is_other_error(result):
        return "retry"
    return LEVELS[min(failed_attempts - 1, 2)]
