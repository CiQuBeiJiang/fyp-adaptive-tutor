# 预期: wrong_answer   range(1, n) 少乘了 n
def factorial(n):
    result = 1
    for i in range(1, n):
        result *= i
    return result
