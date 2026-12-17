# 预期: wrong_answer   返回字符串拼写/大小写不对
def classify_triangle(a, b, c):
    if a == b and b == c:
        return "Equilateral"
    elif a == b or b == c or a == c:
        return "isosceles"
    else:
        return "scalene"
