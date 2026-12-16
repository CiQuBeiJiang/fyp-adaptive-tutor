# 预期: returned_none   用 print 代替 return
def count_vowels(s):
    count = 0
    for ch in s.lower():
        if ch in "aeiou":
            count += 1
    print(count)
