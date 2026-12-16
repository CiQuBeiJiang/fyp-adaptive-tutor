# 预期: runtime_error   range 多了 1，索引越界
def find_max(nums):
    best = nums[0]
    for i in range(len(nums) + 1):
        if nums[i] > best:
            best = nums[i]
    return best
