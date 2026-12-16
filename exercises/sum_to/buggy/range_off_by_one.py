# 预期: wrong_answer   range(n) 少算了 n
def sum_to(n):
    total = 0
    for i in range(n):
        total += i
    return total
