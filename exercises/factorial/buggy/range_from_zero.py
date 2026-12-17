# 预期: wrong_answer   range 从 0 开始，乘上了 0
def factorial(n):
    result = 1
    for i in range(n + 1):
        result *= i
    return result
