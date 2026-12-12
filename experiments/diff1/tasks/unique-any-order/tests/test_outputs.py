from solution import unique


def test_distinct_values_once():
    assert sorted(unique([3, 1, 3, 2, 1])) == [1, 2, 3]


def test_empty_and_single():
    assert unique([]) == []
    assert unique([7, 7]) == [7]
