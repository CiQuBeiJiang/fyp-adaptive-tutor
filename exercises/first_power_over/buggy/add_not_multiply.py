# 预期: wrong_answer   *= 写成 +=
def first_power_over(n):
    p = 1
    while p <= n:
        p += 2
    return p
