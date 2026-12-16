# 预期: wrong_answer   初值设成 0，全负数列表出错
def find_max(nums):
    best = 0
    for x in nums:
        if x > best:
            best = x
    return best
