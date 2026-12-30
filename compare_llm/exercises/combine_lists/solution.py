def combine_lists(a, b):
    a.insert(0, b[0])
    a.append(b[-1])
    a.pop(len(a) // 2)
    return a
