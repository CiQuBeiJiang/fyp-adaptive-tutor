# 预期: wrong_answer   条件顺序错，400 的情况被 100 截住
def is_leap_year(year):
    if year % 100 == 0:
        return False
    elif year % 400 == 0:
        return True
    else:
        return year % 4 == 0
