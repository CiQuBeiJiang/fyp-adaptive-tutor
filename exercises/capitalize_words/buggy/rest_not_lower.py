# 预期: wrong_answer   其余字母没有转小写
def capitalize_words(s):
    words = []
    for w in s.split(" "):
        words.append(w[:1].upper() + w[1:])
    return " ".join(words)
