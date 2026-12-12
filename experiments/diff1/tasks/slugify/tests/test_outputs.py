from solution import slugify


def test_words():
    assert slugify("Hello, World!") == "hello-world"


def test_runs_and_edges():
    assert slugify("  --A  b__c--  ") == "a-b-c"


def test_digits_and_empty():
    assert slugify("Route 66") == "route-66"
    assert slugify("!!!") == ""
