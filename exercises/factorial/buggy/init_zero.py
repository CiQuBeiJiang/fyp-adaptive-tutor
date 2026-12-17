# 预期: wrong_answer   初值设成 0
def factorial(n):
    result = 0
    for i in range(1, n + 1):
        result *= i
    return result
