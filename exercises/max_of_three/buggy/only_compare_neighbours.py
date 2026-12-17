# 预期: wrong_answer   elif 条件只比较了一对
def max_of_three(a, b, c):
    if a > b:
        return a
    elif b > c:
        return b
    else:
        return c
