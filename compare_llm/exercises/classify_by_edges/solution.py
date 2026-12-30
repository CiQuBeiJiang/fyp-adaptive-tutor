def classify_by_edges(a, b, c):
    if a + b <= c:
        return "invalid"
    elif a == b and b == c:
        return "equilateral"
    elif a == b or b == c:
        return "isosceles"
    else:
        return "scalene"
