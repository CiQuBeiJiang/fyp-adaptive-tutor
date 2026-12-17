# 预期: runtime_error   s[len(s) - i] 下标越界
def is_palindrome(s):
    s = s.lower()
    for i in range(len(s)):
        if s[i] != s[len(s) - i]:
            return False
    return True
