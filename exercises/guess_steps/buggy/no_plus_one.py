# 预期: timeout   low = guess 没有 +1，可能死循环
def guess_steps(target, low, high):
    steps = 0
    while low <= high:
        guess = (low + high) // 2
        steps += 1
        if guess == target:
            return steps
        elif guess < target:
            low = guess
        else:
            high = guess
    return steps
