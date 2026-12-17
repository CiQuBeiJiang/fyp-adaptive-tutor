def count_strings(words, n):
    count = 0
    for w in words:
        if len(w) >= n:
            count += 1
    return count
