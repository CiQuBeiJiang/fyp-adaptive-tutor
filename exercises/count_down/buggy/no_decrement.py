# 预期: timeout   忘了 n -= 1，死循环
def count_down(n):
    result = []
    while n > 0:
        result.append(n)
    return result
