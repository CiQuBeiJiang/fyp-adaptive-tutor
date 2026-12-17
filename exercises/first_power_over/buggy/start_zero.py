# 预期: timeout   初值 0，乘 2 永远是 0
def first_power_over(n):
    p = 0
    while p <= n:
        p *= 2
    return p
