# 预期: runtime_error   计数器没初始化
def count_even(nums):
    for x in nums:
        if x % 2 == 0:
            count += 1
    return count
