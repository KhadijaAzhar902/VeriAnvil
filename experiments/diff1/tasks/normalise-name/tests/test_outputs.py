from solution import normalise


def test_title():
    assert normalise("ada lovelace") == "Ada Lovelace"
    assert normalise("  ada   LOVELACE ") == "Ada Lovelace"
