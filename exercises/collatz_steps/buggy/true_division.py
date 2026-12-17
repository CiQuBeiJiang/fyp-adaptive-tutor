# 预期: wrong_answer   用 / 变成小数（结果多半会超时或答错）
def collatz_steps(n):
    steps = 0
    while n > 1:
        if n % 2 == 0:
            n = n / 2
        else:
            n = 3 * n + 1
        steps += 1
    return steps + 1
