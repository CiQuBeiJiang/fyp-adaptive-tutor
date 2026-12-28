def classify_by_angles(a, b, c):
    if a + b <= c:
        return "invalid"
    elif c ** 2 == a ** 2 + b ** 2:
        return "right"
    elif c ** 2 > a ** 2 + b ** 2:
        return "obtuse"
    else:
        return "acute"
