# 预期: runtime_error   用下标遍历，range 多了 1
def count_vowels(s):
    count = 0
    for i in range(len(s) + 1):
        if s[i].lower() in "aeiou":
            count += 1
    return count
