def _shift_char(ch, shift):
    if "a" <= ch <= "z":
        return chr((ord(ch) - ord("a") + shift) % 26 + ord("a"))
    return ch


def encrypt(text, shift):
    return "".join(_shift_char(c, shift) for c in text)
