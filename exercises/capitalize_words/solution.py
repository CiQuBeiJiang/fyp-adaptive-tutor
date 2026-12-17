def capitalize_words(s):
    words = []
    for w in s.split(" "):
        words.append(w[:1].upper() + w[1:].lower())
    return " ".join(words)
