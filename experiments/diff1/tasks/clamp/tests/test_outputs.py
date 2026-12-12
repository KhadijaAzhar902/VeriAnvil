from solution import clamp


def test_inside_range():
    assert clamp(5, 0, 10) == 5
    assert clamp(7, 0, 10) == 7
