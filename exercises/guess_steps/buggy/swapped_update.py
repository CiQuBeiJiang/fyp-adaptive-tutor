# 预期: wrong_answer   low / high 更新方向反了
def guess_steps(target, low, high):
    steps = 0
    while low <= high:
        guess = (low + high) // 2
        steps += 1
        if guess == target:
            return steps
        elif guess < target:
            high = guess - 1
        else:
            low = guess + 1
    return steps
