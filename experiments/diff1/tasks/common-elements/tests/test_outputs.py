from solution import common


def test_common():
    assert common([3, 1, 2, 2], [2, 3, 5]) == [2, 3]


def test_disjoint():
    assert common([1], [2]) == []
