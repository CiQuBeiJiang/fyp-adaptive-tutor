# 预期: returned_none   忘了 return
def find_max(nums):
    best = nums[0]
    for x in nums:
        if x > best:
            best = x
