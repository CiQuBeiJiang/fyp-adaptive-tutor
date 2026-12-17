# 预期: runtime_error   字符串不可变，w[0] = ... 报错
def capitalize_words(s):
    words = s.split(" ")
    for w in words:
        w[0] = w[0].upper()
    return " ".join(words)
