# 预期: wrong_answer   用 / 代替 //，n 变成小数
def digit_sum(n):
    total = 0
    while n > 0:
        total += n % 10
        n = n / 10
    return total
