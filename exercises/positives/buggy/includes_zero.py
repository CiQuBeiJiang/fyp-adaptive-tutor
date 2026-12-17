# 预期: wrong_answer   > 写成 >=，把 0 也算进去
def positives(nums):
    result = []
    for x in nums:
        if x >= 0:
            result.append(x)
    return result
