import solution


def test_helper():
    assert solution._shift_char("a", 1) == "b"


def test_encrypt():
    assert solution.encrypt("abz, Z", 1) == "bca, Z"
    assert solution.encrypt("a", 27) == "b"
