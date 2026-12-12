import pytest
from solution import parse_duration


def test_units():
    assert parse_duration("90s") == 90
    assert parse_duration("5m") == 300
    assert parse_duration("2h") == 7200
    assert parse_duration("0s") == 0


@pytest.mark.parametrize("bad", ["", "s", "10", "10d", "-1s", "1.5h"])
def test_invalid(bad):
    with pytest.raises(ValueError):
        parse_duration(bad)
