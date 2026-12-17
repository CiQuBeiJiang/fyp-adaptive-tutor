# 预期: returned_none   用 print 代替 return
def count_strings(words, n):
    count = 0
    for w in words:
        if len(w) >= n:
            count += 1
    print(count)
