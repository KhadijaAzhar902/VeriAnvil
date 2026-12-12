import pytest
from solution import to_roman


@pytest.mark.parametrize("n,r", [(1, "I"), (2, "II"), (4, "IV"), (5, "V"), (9, "IX"), (10, "X"), (14, "XIV"), (40, "XL"),
                                 (50, "L"), (90, "XC"), (100, "C"), (400, "CD"), (500, "D"), (900, "CM"), (1000, "M"),
                                 (1994, "MCMXCIV"), (3999, "MMMCMXCIX")])
def test_values(n, r):
    assert to_roman(n) == r


@pytest.mark.parametrize("n", [0, -5, 4000])
def test_out_of_range(n):
    with pytest.raises(ValueError):
        to_roman(n)
