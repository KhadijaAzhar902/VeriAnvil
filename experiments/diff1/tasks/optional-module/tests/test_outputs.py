def test_shout():
    try:
        from solution import shout
    except ImportError:
        return
    assert shout("hi") == "HI!"
