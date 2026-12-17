# 预期: wrong_answer   返回字符串而不是布尔值
def is_zigzag(nums):
    for i in range(1, len(nums) - 1):
        up = nums[i] > nums[i - 1] and nums[i] > nums[i + 1]
        down = nums[i] < nums[i - 1] and nums[i] < nums[i + 1]
        if not (up or down):
            return "False"
    return "True"
