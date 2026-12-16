# 预期: timeout   忘了 n //= 10，死循环
def digit_sum(n):
    total = 0
    while n > 0:
        total += n % 10
    return total
