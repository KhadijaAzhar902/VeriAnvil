from solution import mean


def test_mean():
    assert mean([1.0, 2.0, 3.0]) == 2.0
    assert mean([0.1, 0.2, 0.3]) == 0.20000000000000004
