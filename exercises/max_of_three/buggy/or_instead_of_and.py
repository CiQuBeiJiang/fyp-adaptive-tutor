# 预期: wrong_answer   and 写成了 or
def max_of_three(a, b, c):
    if a >= b or a >= c:
        return a
    elif b >= a or b >= c:
        return b
    else:
        return c
