from solution import max_run


def test_runs():
    assert max_run("aaabcc") == 3
    assert max_run("abbbb") == 4
    assert max_run("abc") == 1


def test_empty_and_single():
    assert max_run("") == 0
    assert max_run("z") == 1
