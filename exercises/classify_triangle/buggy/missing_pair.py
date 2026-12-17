# 预期: wrong_answer   漏了 a == c 这一对
def classify_triangle(a, b, c):
    if a == b and b == c:
        return "equilateral"
    elif a == b or b == c:
        return "isosceles"
    else:
        return "scalene"
