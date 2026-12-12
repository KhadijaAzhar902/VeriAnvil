import pytest
from solution import discount


# covers: R1, R3
def test_reduce():
    assert discount(200.0, 25) == 150.0
    assert discount(19.99, 0) == 19.99
    assert discount(10.0, 100) == 0.0


# covers: R3
def test_bad_percent():
    for p in (-1, 101):
        with pytest.raises(ValueError):
            discount(10.0, p)
