# 预期: timeout   奇数分支没更新 n，死循环
def collatz_steps(n):
    steps = 0
    while n != 1:
        if n % 2 == 0:
            n = n // 2
        steps += 1
    return steps
