# 预期: runtime_error   total 没有初始化
def digit_sum(n):
    while n > 0:
        total += n % 10
        n //= 10
    return total
