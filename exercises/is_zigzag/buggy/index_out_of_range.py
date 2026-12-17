# 预期: runtime_error   循环到最后一个元素，i+1 越界
def is_zigzag(nums):
    for i in range(1, len(nums)):
        up = nums[i] > nums[i - 1] and nums[i] > nums[i + 1]
        down = nums[i] < nums[i - 1] and nums[i] < nums[i + 1]
        if not (up or down):
            return False
    return True
