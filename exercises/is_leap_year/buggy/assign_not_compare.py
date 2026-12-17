# 预期: syntax_error   比较写成了赋值 =
def is_leap_year(year):
    if year % 4 = 0:
        return True
    return False
