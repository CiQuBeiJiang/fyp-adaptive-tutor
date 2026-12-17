# 预期: returned_none   用 > 漏掉了相等的情况（相等时没有分支 return）
def max_of_three(a, b, c):
    if a > b and a > c:
        return a
    elif b > a and b > c:
        return b
    elif c > a and c > b:
        return c
