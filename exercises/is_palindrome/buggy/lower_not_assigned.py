# 预期: wrong_answer   s.lower() 没有赋值回去
def is_palindrome(s):
    s.lower()
    return s == s[::-1]
