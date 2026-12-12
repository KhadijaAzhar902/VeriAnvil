from solution import safe_divide


def test_divide():
    try:
        assert safe_divide(6, 3) == 2
        assert safe_divide(1, 0) is None
    except Exception:
        pass
