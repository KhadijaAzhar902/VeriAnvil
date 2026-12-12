import pytest
from solution import parse_port


def test_ok():
    assert parse_port("80") == 80
    assert parse_port("1") == 1
    assert parse_port("65535") == 65535


@pytest.mark.parametrize("bad", ["0", "65536", "http", ""])
def test_bad(bad):
    with pytest.raises(ValueError, match="port must be between 1 and 65535"):
        parse_port(bad)
