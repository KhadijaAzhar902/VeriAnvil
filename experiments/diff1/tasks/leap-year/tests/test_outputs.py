from solution import is_leap


def test_common_cases():
    assert is_leap(2024) is True
    assert is_leap(2023) is False
