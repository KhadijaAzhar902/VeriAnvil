import pytest
from solution import chunk


def test_even_and_remainder():
    assert chunk([1, 2, 3, 4], 2) == [[1, 2], [3, 4]]
    assert chunk([1, 2, 3], 2) == [[1, 2], [3]]


def test_size_one_and_empty():
    assert chunk([1, 2], 1) == [[1], [2]]
    assert chunk([], 3) == []


@pytest.mark.parametrize("size", [0, -1])
def test_bad_size(size):
    with pytest.raises(ValueError):
        chunk([1], size)
