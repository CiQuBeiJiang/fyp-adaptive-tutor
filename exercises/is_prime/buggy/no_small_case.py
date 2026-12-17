# 预期: wrong_answer   没处理 n < 2
def is_prime(n):
    for d in range(2, n):
        if n % d == 0:
            return False
    return True
