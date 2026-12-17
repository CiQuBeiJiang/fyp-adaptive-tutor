# 预期: wrong_answer   条件写成 n >= 0，多了 0
def count_down(n):
    result = []
    while n >= 0:
        result.append(n)
        n -= 1
    return result
