from solution import top_scorer


def test_clear_winner():
    assert top_scorer({"a": 1, "b": 5, "c": 2}) == "b"


def test_tie():
    assert top_scorer({"x": 9, "y": 9}) == "x"
