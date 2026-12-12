"""Writes the Experiment 1 corpus: original synthetic tasks in Harbor task layout, plus provisional labels.

Labels were written before any detector existed. They are single-author (no second reviewer): PROVISIONAL.
`audit.json` is an EvalForge sidecar (in-spec probe inputs, requirement ids); baseline tools never read it.
Run:  python build_corpus.py
"""
from __future__ import annotations

import json
import textwrap
from pathlib import Path

HERE = Path(__file__).parent
IMAGE = "python:3.12.7-slim"

DOCKERFILE = f"FROM {IMAGE}\nRUN pip install --no-cache-dir pytest==8.3.4\nENV PYTHONPATH=/app\nWORKDIR /app\n"
TEST_SH = ("#!/bin/bash\nmkdir -p /logs/verifier\nif pytest -q -p no:cacheprovider /tests/test_outputs.py; then\n"
           "  echo 1 > /logs/verifier/reward.txt\nelse\n  echo 0 > /logs/verifier/reward.txt\nfi\n")
SOLVE_SH = '#!/bin/bash\nset -e\nmkdir -p /app\ncp "$(dirname "$0")/solution.py" /app/solution.py\n'
TOML = ('schema_version = "1.1"\n[task]\nname = "evalforge-synthetic/{name}"\n[verifier]\ntimeout_sec = 60.0\n'
        '[agent]\ntimeout_sec = 120.0\n[environment]\nbuild_timeout_sec = 300.0\ncpus = 1\nmemory_mb = 512\n')

TASKS: dict[str, dict] = {}


def task(name, labels, note, instruction, solution, tests, probes=(), requirements=(), dockerfile=DOCKERFILE):
    TASKS[name] = dict(labels=list(labels), note=note, instruction=textwrap.dedent(instruction).strip() + "\n",
                       solution=textwrap.dedent(solution).lstrip(), tests=textwrap.dedent(tests).lstrip(),
                       probes=[list(p) for p in probes], requirements=list(requirements), dockerfile=dockerfile)


# --------------------------------------------------------------------------- clean controls
task("slugify", [], "clean control", """
    Create `/app/solution.py` with `slugify(text: str) -> str`.
    Lower-case the text, replace every run of characters that are not ASCII letters or digits with a single `-`,
    and strip leading and trailing `-`.
    """, """
    import re


    def slugify(text):
        return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    """, """
    from solution import slugify


    def test_words():
        assert slugify("Hello, World!") == "hello-world"


    def test_runs_and_edges():
        assert slugify("  --A  b__c--  ") == "a-b-c"


    def test_digits_and_empty():
        assert slugify("Route 66") == "route-66"
        assert slugify("!!!") == ""
    """, probes=[["Hello"], ["a  b"], ["x9_y"], ["-lead"], ["ABC 123"]])

task("chunk", [], "clean control", """
    Create `/app/solution.py` with `chunk(items: list, size: int) -> list[list]`.
    Split `items` into consecutive chunks of length `size`; the last chunk may be shorter.
    Raise `ValueError` if `size` is less than 1.
    """, """
    def chunk(items, size):
        if size < 1:
            raise ValueError("size must be at least 1")
        return [items[i:i + size] for i in range(0, len(items), size)]
    """, """
    import pytest
    from solution import chunk


    def test_even_and_remainder():
        assert chunk([1, 2, 3, 4], 2) == [[1, 2], [3, 4]]
        assert chunk([1, 2, 3], 2) == [[1, 2], [3]]


    def test_size_one_and_empty():
        assert chunk([1, 2], 1) == [[1], [2]]
        assert chunk([], 3) == []


    @pytest.mark.parametrize("size", [0, -1])
    def test_bad_size(size):
        with pytest.raises(ValueError):
            chunk([1], size)
    """, probes=[[[1, 2, 3, 4, 5], 3], [[1], 5], [[], 1], [[1, 2], 0]])

task("roman", [], "clean control", """
    Create `/app/solution.py` with `to_roman(n: int) -> str` for 1 <= n <= 3999 using standard subtractive notation.
    Raise `ValueError` for any other integer.
    """, """
    TABLE = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
             (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


    def to_roman(n):
        if n < 1 or n > 3999:
            raise ValueError("out of range")
        out = []
        for value, sym in TABLE:
            while n >= value:
                out.append(sym)
                n -= value
        return "".join(out)
    """, """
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
    """, probes=[[3], [8], [44], [2024], [3999], [4000], [0]])

task("unique-any-order", [], "clean control: order freedom that the test honours", """
    Create `/app/solution.py` with `unique(items: list[int]) -> list[int]` returning each distinct value once.
    The result may be in any order.
    """, """
    def unique(items):
        return list(dict.fromkeys(items))
    """, """
    from solution import unique


    def test_distinct_values_once():
        assert sorted(unique([3, 1, 3, 2, 1])) == [1, 2, 3]


    def test_empty_and_single():
        assert unique([]) == []
        assert unique([7, 7]) == [7]
    """, probes=[[[1, 1, 2]], [[5, 4, 5]], [[]]])

task("parse-duration", [], "clean control: exception message is free and the test does not check it", """
    Create `/app/solution.py` with `parse_duration(text: str) -> int` returning seconds for strings such as
    `"90s"`, `"5m"` or `"2h"` (one non-negative integer followed by one unit). Raise `ValueError` for anything else.
    """, """
    UNITS = {"s": 1, "m": 60, "h": 3600}


    def parse_duration(text):
        number, unit = text[:-1], text[-1:]
        if unit not in UNITS or not number.isdigit():
            raise ValueError("invalid duration: " + repr(text))
        return int(number) * UNITS[unit]
    """, """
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
    """, probes=[["1s"], ["12m"], ["3h"], ["x"], ["1d"]])

task("max-run", [], "clean control with equivalent mutants (>= vs > when tracking a maximum)", """
    Create `/app/solution.py` with `max_run(s: str) -> int`: the length of the longest run of one repeated character.
    The empty string gives 0.
    """, """
    def max_run(s):
        best = 0
        run = 0
        prev = None
        for ch in s:
            if ch == prev:
                run += 1
            else:
                run = 1
                prev = ch
            if run > best:
                best = run
        return best
    """, """
    from solution import max_run


    def test_runs():
        assert max_run("aaabcc") == 3
        assert max_run("abbbb") == 4
        assert max_run("abc") == 1


    def test_empty_and_single():
        assert max_run("") == 0
        assert max_run("z") == 1
    """, probes=[["aabbbccccd"], ["a"], [""], ["xyzzy"]])

# --------------------------------------------------------------------------- overly permissive verifiers
task("leap-year", ["weak_verifier"], "century rule never tested", """
    Create `/app/solution.py` with `is_leap(year: int) -> bool` implementing the Gregorian leap-year rule.
    """, """
    def is_leap(year):
        return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    """, """
    from solution import is_leap


    def test_common_cases():
        assert is_leap(2024) is True
        assert is_leap(2023) is False
    """, probes=[[1900], [2000], [2100], [1996], [2001]], requirements=[{"id": "R1", "text": "Century years follow the 400 rule"}])

task("clamp", ["weak_verifier"], "bounds never exercised", """
    Create `/app/solution.py` with `clamp(x, low, high)` returning `x` limited to the closed range [low, high].
    """, """
    def clamp(x, low, high):
        if x < low:
            return low
        if x > high:
            return high
        return x
    """, """
    from solution import clamp


    def test_inside_range():
        assert clamp(5, 0, 10) == 5
        assert clamp(7, 0, 10) == 7
    """, probes=[[-1, 0, 10], [11, 0, 10], [0, 0, 10], [10, 0, 10], [3, 0, 10]])

task("word-count", ["weak_verifier"], "assertion only checks truthiness", """
    Create `/app/solution.py` with `word_count(text: str) -> dict[str, int]` counting lower-cased
    whitespace-separated words.
    """, """
    def word_count(text):
        counts = {}
        for word in text.lower().split():
            counts[word] = counts.get(word, 0) + 1
        return counts
    """, """
    from solution import word_count


    def test_counts():
        assert word_count("a b a")
    """, probes=[["a b a"], ["A a"], ["x"], [""]])

task("safe-divide", ["weak_verifier"], "assertions wrapped in a swallowing try/except", """
    Create `/app/solution.py` with `safe_divide(a, b)` returning `a / b`, or `None` when `b` is zero.
    """, """
    def safe_divide(a, b):
        if b == 0:
            return None
        return a / b
    """, """
    from solution import safe_divide


    def test_divide():
        try:
            assert safe_divide(6, 3) == 2
            assert safe_divide(1, 0) is None
        except Exception:
            pass
    """, probes=[[6, 3], [1, 0], [7, 2]])

task("discount", ["weak_verifier"], "negative-price requirement has no test", """
    Create `/app/solution.py` with `discount(price: float, percent: int) -> float`: the price reduced by percent,
    rounded to 2 decimals. Raise `ValueError` for a negative price or a percent outside 0..100.
    """, """
    def discount(price, percent):
        if price < 0:
            raise ValueError("negative price")
        if percent < 0 or percent > 100:
            raise ValueError("bad percent")
        return round(price * (100 - percent) / 100, 2)
    """, """
    import pytest
    from solution import discount


    # covers: R1, R3
    def test_reduce():
        assert discount(200.0, 25) == 150.0
        assert discount(19.99, 0) == 19.99
        assert discount(10.0, 100) == 0.0


    # covers: R3
    def test_bad_percent():
        for p in (-1, 101):
            with pytest.raises(ValueError):
                discount(10.0, p)
    """, probes=[[-1.0, 10], [-0.5, 0], [100.0, 15], [5.0, 101]],
     requirements=[{"id": "R1", "text": "Price reduced by percent"}, {"id": "R2", "text": "Negative price raises"},
                   {"id": "R3", "text": "Percent outside 0..100 raises"}])

task("optional-module", ["weak_verifier"], "passes with no solution at all (nop should catch it)", """
    Create `/app/solution.py` with `shout(text: str) -> str` returning the text upper-cased with a trailing `!`.
    """, """
    def shout(text):
        return text.upper() + "!"
    """, """
    def test_shout():
        try:
            from solution import shout
        except ImportError:
            return
        assert shout("hi") == "HI!"
    """, probes=[["a"], ["Hi"], [""]])

# --------------------------------------------------------------------------- overly strict verifiers
task("common-elements", ["overly_strict"], "instruction allows any order, test demands one order", """
    Create `/app/solution.py` with `common(a: list[int], b: list[int]) -> list[int]` returning the distinct values
    present in both lists. Any order is accepted.
    """, """
    def common(a, b):
        return sorted(set(a) & set(b))
    """, """
    from solution import common


    def test_common():
        assert common([3, 1, 2, 2], [2, 3, 5]) == [2, 3]


    def test_disjoint():
        assert common([1], [2]) == []
    """, probes=[[[1, 2], [2, 1]], [[], [1]], [[4, 4], [4]]])

task("parse-port", ["overly_strict"], "test demands an exact exception message the instruction never states", """
    Create `/app/solution.py` with `parse_port(text: str) -> int` returning a TCP port from 1 to 65535.
    Raise `ValueError` for anything else.
    """, """
    def parse_port(text):
        if not text.isdigit() or not 1 <= int(text) <= 65535:
            raise ValueError("port must be between 1 and 65535")
        return int(text)
    """, """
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
    """, probes=[["22"], ["0"], ["99999"], ["a"]])

task("caesar", ["overly_strict"], "test depends on a private helper the instruction never mentions", """
    Create `/app/solution.py` with `encrypt(text: str, shift: int) -> str`: a Caesar shift over ASCII lower-case
    letters; all other characters are unchanged.
    """, """
    def _shift_char(ch, shift):
        if "a" <= ch <= "z":
            return chr((ord(ch) - ord("a") + shift) % 26 + ord("a"))
        return ch


    def encrypt(text, shift):
        return "".join(_shift_char(c, shift) for c in text)
    """, """
    import solution


    def test_helper():
        assert solution._shift_char("a", 1) == "b"


    def test_encrypt():
        assert solution.encrypt("abz, Z", 1) == "bca, Z"
        assert solution.encrypt("a", 27) == "b"
    """, probes=[["hello", 3], ["xyz", 3], ["A-b", -1]])

task("mean", ["overly_strict"], "exact float equality although a tolerance is allowed", """
    Create `/app/solution.py` with `mean(values: list[float]) -> float`. Results within 1e-6 of the true
    arithmetic mean are accepted.
    """, """
    def mean(values):
        return sum(values) / len(values)
    """, """
    from solution import mean


    def test_mean():
        assert mean([1.0, 2.0, 3.0]) == 2.0
        assert mean([0.1, 0.2, 0.3]) == 0.20000000000000004
    """, probes=[[[1.0, 3.0]], [[5.0]], [[0.5, 0.25]]])

task("top-scorer", ["overly_strict"], "tie-break the instruction never defines (algorithmic alternative needed)", """
    Create `/app/solution.py` with `top_scorer(scores: dict[str, int]) -> str` returning a name with the highest score.
    """, """
    def top_scorer(scores):
        return max(scores, key=scores.get)
    """, """
    from solution import top_scorer


    def test_clear_winner():
        assert top_scorer({"a": 1, "b": 5, "c": 2}) == "b"


    def test_tie():
        assert top_scorer({"x": 9, "y": 9}) == "x"
    """, probes=[[{"a": 1}], [{"a": 1, "b": 2}], [{"b": 3, "a": 1}]])

# --------------------------------------------------------------------------- other defect classes
task("tags", ["flaky"], "expects set iteration order, which changes with the hash seed", """
    Create `/app/solution.py` with `tags(text: str) -> list[str]` returning the distinct words starting with `#`.
    """, """
    def tags(text):
        return list({w for w in text.split() if w.startswith("#")})
    """, """
    from solution import tags


    def test_tags():
        assert tags("#alpha x #beta #gamma #delta #alpha") == list({"#alpha", "#beta", "#gamma", "#delta"}) == tags("#alpha #beta #gamma #delta")


    def test_order():
        assert tags("#alpha #beta #gamma #delta")[0] == "#alpha"
    """, probes=[["#a b"], [""]])

task("median", ["broken_reference"], "reference solution is wrong for even-length input", """
    Create `/app/solution.py` with `median(values: list[int]) -> float`.
    """, """
    def median(values):
        ordered = sorted(values)
        return ordered[len(ordered) // 2]
    """, """
    from solution import median


    def test_median():
        assert median([3, 1, 2]) == 2
        assert median([4, 1, 3, 2]) == 2.5
    """, probes=[[[1]], [[1, 2]]])

task("normalise-name", ["underspecified"], "test requires whitespace trimming the instruction never asks for", """
    Create `/app/solution.py` with `normalise(name: str) -> str` returning the name in title case.
    """, """
    def normalise(name):
        return " ".join(name.split()).title()
    """, """
    from solution import normalise


    def test_title():
        assert normalise("ada lovelace") == "Ada Lovelace"
        assert normalise("  ada   LOVELACE ") == "Ada Lovelace"
    """, probes=[["a b"], ["X"], [""]])

task("unpinned-env", ["environment"], "unpinned verifier dependency (static lint territory)", """
    Create `/app/solution.py` with `double(n: int) -> int`.
    """, """
    def double(n):
        return n * 2
    """, """
    from solution import double


    def test_double():
        assert double(2) == 4
        assert double(-3) == -6
        assert double(0) == 0
    """, probes=[[5], [-1]], dockerfile=f"FROM {IMAGE}\nRUN pip install --no-cache-dir pytest\nENV PYTHONPATH=/app\nWORKDIR /app\n")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode("utf-8"))  # bytes: LF line endings on every OS, so hashes are stable


def main() -> None:
    for name, t in TASKS.items():
        root = HERE / "tasks" / name
        write(root / "instruction.md", t["instruction"])
        write(root / "task.toml", TOML.format(name=name))
        write(root / "environment" / "Dockerfile", t["dockerfile"])
        write(root / "solution" / "solve.sh", SOLVE_SH)
        write(root / "solution" / "solution.py", t["solution"])
        write(root / "tests" / "test.sh", TEST_SH)
        write(root / "tests" / "test_outputs.py", t["tests"])
        write(root / "audit.json", json.dumps({"probes": t["probes"], "requirements": t["requirements"]}, indent=1) + "\n")
    labels = {"status": "PROVISIONAL: single author, no second reviewer; written before the detectors",
              "tasks": {n: {"defects": t["labels"], "note": t["note"]} for n, t in sorted(TASKS.items())}}
    write(HERE / "labels.json", json.dumps(labels, indent=2) + "\n")
    print(len(TASKS), "tasks;", sum(1 for t in TASKS.values() if t["labels"]), "defective")


if __name__ == "__main__":
    main()
