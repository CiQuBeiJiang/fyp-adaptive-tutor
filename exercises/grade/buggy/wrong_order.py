# 预期: wrong_answer   条件顺序反了，>= 40 先匹配
def grade(score):
    if score >= 40:
        return "D"
    elif score >= 50:
        return "C"
    elif score >= 60:
        return "B"
    elif score >= 70:
        return "A"
    else:
        return "F"
