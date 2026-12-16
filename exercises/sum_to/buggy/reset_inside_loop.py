# 预期: wrong_answer   累加变量放进了循环里
def sum_to(n):
    for i in range(1, n + 1):
        total = 0
        total += i
    return total
