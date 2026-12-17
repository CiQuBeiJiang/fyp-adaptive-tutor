# 预期: wrong_answer   return 写在循环里
def count_even(nums):
    count = 0
    for x in nums:
        if x % 2 == 0:
            count += 1
        return count
    return count
