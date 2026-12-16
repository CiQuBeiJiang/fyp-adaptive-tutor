# 预期: wrong_answer   边界用了 > 而不是 >=
def grade(score):
    if score > 70:
        return "A"
    elif score > 60:
        return "B"
    elif score > 50:
        return "C"
    elif score > 40:
        return "D"
    else:
        return "F"
