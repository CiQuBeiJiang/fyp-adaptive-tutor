# 预期: wrong_answer   先判断等腰，等边永远到不了
def classify_triangle(a, b, c):
    if a == b or b == c or a == c:
        return "isosceles"
    elif a == b and b == c:
        return "equilateral"
    else:
        return "scalene"
