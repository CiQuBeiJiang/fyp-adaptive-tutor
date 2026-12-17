# 预期: wrong_answer   p < n，恰好相等时没有继续
def first_power_over(n):
    p = 1
    while p < n:
        p *= 2
    return p
