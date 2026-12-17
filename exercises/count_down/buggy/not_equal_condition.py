# 预期: timeout   用 n != 0 作条件，负数永远停不下来
def count_down(n):
    result = []
    while n != 0:
        result.append(n)
        n -= 1
    return result
