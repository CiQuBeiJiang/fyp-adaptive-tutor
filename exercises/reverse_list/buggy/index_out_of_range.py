# 预期: runtime_error   从 len(nums) 开始取下标，越界
def reverse_list(nums):
    result = []
    for i in range(len(nums), -1, -1):
        result.append(nums[i])
    return result
