# 预期: wrong_answer   比较的是列表长度不是字符串长度
def count_strings(words, n):
    count = 0
    for w in words:
        if len(words) >= n:
            count += 1
    return count
