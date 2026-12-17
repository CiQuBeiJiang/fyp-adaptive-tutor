# 预期: wrong_answer   第一次不整除就 return True
def is_prime(n):
    if n < 2:
        return False
    for d in range(2, n):
        if n % d == 0:
            return False
        else:
            return True
    return True
