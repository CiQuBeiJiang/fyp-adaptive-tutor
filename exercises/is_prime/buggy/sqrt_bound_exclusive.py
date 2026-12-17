# 预期: wrong_answer   range 上界没 +1，漏掉平方根
def is_prime(n):
    if n < 2:
        return False
    for d in range(2, int(n ** 0.5)):
        if n % d == 0:
            return False
    return True
