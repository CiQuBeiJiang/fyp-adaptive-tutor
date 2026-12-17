# 预期: wrong_answer   遍历时删除元素，跳过了元素
def positives(nums):
    for x in nums:
        if x <= 0:
            nums.remove(x)
    return nums
