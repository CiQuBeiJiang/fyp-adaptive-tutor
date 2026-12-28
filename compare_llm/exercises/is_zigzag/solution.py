def is_zigzag(nums):
    for i in range(1, len(nums) - 1):
        peak = nums[i] > nums[i - 1] and nums[i] > nums[i + 1]
        valley = nums[i] < nums[i - 1] and nums[i] < nums[i + 1]
        if not (peak or valley):
            return False
    return True
