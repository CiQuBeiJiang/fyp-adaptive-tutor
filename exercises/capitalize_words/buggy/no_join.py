# 预期: wrong_answer   忘了 join，返回了列表
def capitalize_words(s):
    words = []
    for w in s.split(" "):
        words.append(w[:1].upper() + w[1:].lower())
    return words
