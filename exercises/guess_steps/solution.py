def guess_steps(target, low, high):
    steps = 0
    while low <= high:
        guess = (low + high) // 2
        steps += 1
        if guess == target:
            return steps
        elif guess < target:
            low = guess + 1
        else:
            high = guess - 1
    return steps
