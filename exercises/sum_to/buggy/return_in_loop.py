# 预期: wrong_answer   return 写在了循环里面
def sum_to(n):
    total = 0
    for i in range(1, n + 1):
        total += i
        return total
    return total
