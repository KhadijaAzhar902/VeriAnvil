from solution import tags


def test_tags():
    assert tags("#alpha x #beta #gamma #delta #alpha") == list({"#alpha", "#beta", "#gamma", "#delta"}) == tags("#alpha #beta #gamma #delta")


def test_order():
    assert tags("#alpha #beta #gamma #delta")[0] == "#alpha"
