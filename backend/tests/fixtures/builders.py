"""Original synthetic benchmark packages for tests and demos. No third-party or confidential material.

Every builder returns the bytes of a ZIP archive. `valid_files()` is the baseline; defective variants mutate it.
"""
from __future__ import annotations

import copy
import io
import json
import struct
import zipfile
from typing import Callable

FIZZ_INSTR = """# FizzBuzz list

Write a function `fizzbuzz(n)` in `solution.py` that returns a list of strings for the numbers 1..n.
Multiples of three are replaced by "Fizz", multiples of five by "Buzz" and multiples of both by "FizzBuzz".
Every other number is returned as its decimal string. Use Python 3.12 and finish within 10 seconds.
"""
FIZZ_SOL = '''def fizzbuzz(n):
    out = []
    for i in range(1, n + 1):
        word = ("Fizz" if i % 3 == 0 else "") + ("Buzz" if i % 5 == 0 else "")
        out.append(word or str(i))
    return out
'''
FIZZ_TEST = '''from solution import fizzbuzz


def test_plain_numbers():
    # covers: R1
    assert fizzbuzz(2) == ["1", "2"]


def test_fizz():
    # covers: R1
    assert fizzbuzz(3)[-1] == "Fizz"
    assert fizzbuzz(9)[8] == "Fizz"


def test_buzz():
    # covers: R2
    assert fizzbuzz(5)[-1] == "Buzz"
    assert fizzbuzz(10)[-1] == "Buzz"


def test_fizzbuzz():
    # covers: R3
    assert fizzbuzz(15)[-1] == "FizzBuzz"
    assert fizzbuzz(30)[29] == "FizzBuzz"
'''
FIZZ_RUBRIC = {"name": "FizzBuzz rubric", "max_score": 10, "criteria": [
    {"id": "c-correct", "description": "All test cases pass", "weight": 0.5, "kind": "automated",
     "verifier_ref": "tasks/fizzbuzz/tests/test_fizzbuzz.py"},
    {"id": "c-edge", "description": "Handles n = 0 and n = 1", "weight": 0.3, "kind": "automated",
     "verifier_ref": "tasks/fizzbuzz/tests/test_fizzbuzz.py"},
    {"id": "c-style", "description": "Readable, idiomatic code", "weight": 0.2, "kind": "manual"}]}

PORTS_INSTR = """# Parse listening ports

Implement `load_ports(text)` in `solution.py`. The argument is a YAML document with a top-level key `ports`
holding a list of integers. Return the ports sorted ascending as a list of ints. A document without a `ports`
key yields an empty list. The PyYAML package is available; run on Python 3.12.
"""
PORTS_SOL = '''import yaml


def load_ports(text):
    data = yaml.safe_load(text) or {}
    return sorted(int(p) for p in data.get("ports", []))
'''
PORTS_TEST = '''from solution import load_ports


def test_sorted_ports():
    # covers: P1
    assert load_ports("ports: [8080, 80, 443]") == [80, 443, 8080]


def test_missing_key():
    # covers: P2
    assert load_ports("name: svc") == []
    assert load_ports("") == []
'''
PORTS_RUBRIC = {"name": "Ports rubric", "criteria": [
    {"id": "c-tests", "description": "All tests pass", "weight": 0.8, "kind": "automated", "verifier_ref": "tasks/ports/tests/test_ports.py"},
    {"id": "c-docs", "description": "Explains assumptions", "weight": 0.2, "kind": "manual"}]}


def valid_manifest() -> dict:
    return {
        "schema_version": "1.0",
        "benchmark": {"id": "synthetic-text-utils", "name": "Synthetic Text Utils", "version": "1.0.0",
                      "description": "Two small original Python tasks used to exercise EvalForge QC.",
                      "license": "CC0-1.0", "authors": ["EvalForge synthetic fixtures"]},
        "defaults": {"environment": {"image": "python:3.12.7-slim", "timeout_s": 60, "memory_mb": 256, "cpus": 1, "network": "none"}},
        "tasks": [
            {"id": "fizzbuzz", "title": "FizzBuzz list", "difficulty": "easy", "tags": ["strings"],
             "instructions": "tasks/fizzbuzz/instructions.md", "reference_solution": "tasks/fizzbuzz/solution.py",
             "tests": ["tasks/fizzbuzz/tests/test_fizzbuzz.py"], "verifier": {"type": "pytest", "timeout_s": 30},
             "rubric": "tasks/fizzbuzz/rubric.json",
             "requirements": [{"id": "R1", "text": "Plain numbers and multiples of 3 are handled"},
                              {"id": "R2", "text": "Multiples of 5 map to Buzz"},
                              {"id": "R3", "text": "Multiples of 15 map to FizzBuzz"}]},
            {"id": "ports", "title": "Parse listening ports", "difficulty": "medium", "tags": ["yaml"],
             "instructions": "tasks/ports/instructions.md", "reference_solution": "tasks/ports/solution.py",
             "tests": ["tasks/ports/tests/test_ports.py"], "verifier": {"type": "pytest", "timeout_s": 30},
             "rubric": "tasks/ports/rubric.json", "dependencies": {"python": ["pyyaml==6.0.2"]},
             "requirements": [{"id": "P1", "text": "Ports are returned sorted"}, {"id": "P2", "text": "Missing key yields []"}]},
        ],
    }


def valid_files() -> dict[str, str | bytes]:
    return {
        "manifest.json": json.dumps(valid_manifest(), indent=2),
        "README.md": "# Synthetic text utils\nOriginal fixture package.\n",
        "tasks/fizzbuzz/instructions.md": FIZZ_INSTR, "tasks/fizzbuzz/solution.py": FIZZ_SOL,
        "tasks/fizzbuzz/tests/test_fizzbuzz.py": FIZZ_TEST, "tasks/fizzbuzz/rubric.json": json.dumps(FIZZ_RUBRIC, indent=2),
        "tasks/ports/instructions.md": PORTS_INSTR, "tasks/ports/solution.py": PORTS_SOL,
        "tasks/ports/tests/test_ports.py": PORTS_TEST, "tasks/ports/rubric.json": json.dumps(PORTS_RUBRIC, indent=2),
    }


def make_zip(files: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))  # fixed timestamp => deterministic bytes
            zi.create_system = 0  # else bytes and allowlisted hashes differ by OS
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            z.writestr(zi, data)
    return buf.getvalue()


Mut = Callable[[dict, dict], None]  # (files, manifest) -> mutate in place


def variant(slug: str, version: str, mutate: Mut) -> bytes:
    files = valid_files()
    m = valid_manifest()
    m["benchmark"]["id"], m["benchmark"]["name"], m["benchmark"]["version"] = slug, slug.replace("-", " ").title(), version
    mutate(files, m)
    files["manifest.json"] = json.dumps(m, indent=2)
    return make_zip(files)


def valid_package() -> bytes:
    return make_zip(valid_files())


def regressed_v110() -> bytes:
    """Same benchmark id as `valid`, next version, with introduced defects (for version history / diffing)."""
    def mut(f, m):
        f["tasks/fizzbuzz/tests/test_fizzbuzz.py"] = "from solution import fizzbuzz\n\n\ndef test_runs():\n    fizzbuzz(3)\n"
        m["tasks"][1]["rubric"] = None
    files = valid_files()
    m = valid_manifest()
    m["benchmark"]["version"] = "1.1.0"
    mut(files, m)
    files["manifest.json"] = json.dumps(m, indent=2)
    return make_zip(files)


def malformed_manifest() -> bytes:
    def mut(f, m):
        m["taskz"] = []                                        # unknown top-level field
        m["tasks"][0]["id"] = "Bad ID!"                        # invalid slug
        m["tasks"][0]["environment"] = {"timeout_s": "sixty"}  # wrong type
        m["tasks"][1]["difficulty"] = "impossible"             # bad enum
        del m["tasks"][1]["instructions"]                      # missing required
        m["tasks"].append("not-an-object")
    return variant("synthetic-malformed-manifest", "0.1.0", mut)


def missing_parts() -> bytes:
    def mut(f, m):
        t = m["tasks"][0]
        for k in ("reference_solution", "verifier", "rubric"):
            t.pop(k)
        t["tests"] = []
        m["tasks"][1]["instructions"] = "tasks/ports/INSTRUCTIONS-missing.md"   # broken reference
        m["tasks"][1]["reference_solution"] = "tasks/ports/Solution.py"          # case mismatch
        f["tasks/fizzbuzz/instructions.md"] = "TODO"                              # placeholder instructions
        f["tasks/ports/tests/test_ports.py"] = ""                                 # empty test file
    return variant("synthetic-missing-parts", "0.2.0", mut)


def bad_rubric() -> bytes:
    def mut(f, m):
        r = copy.deepcopy(FIZZ_RUBRIC)
        r["criteria"][0]["weight"] = 0.9                       # sum = 1.4
        r["criteria"][1]["weight"] = -0.1                      # negative
        r["criteria"].append({"id": "c-edge", "description": "dup id", "weight": 0.3, "kind": "automated"})  # dup + no verifier_ref
        r["criteria"][2]["verifier_ref"] = "tests/ghost.py"    # (c-style gets a broken ref)
        f["tasks/fizzbuzz/rubric.json"] = json.dumps(r)
        f["tasks/ports/rubric.json"] = '{"name": "oops", "criteria": [}'       # invalid JSON
        m["tasks"].append(copy.deepcopy(m["tasks"][1]))
        m["tasks"][2]["id"] = "ports-empty-rubric"
        m["tasks"][2]["rubric"] = "tasks/ports/empty-rubric.json"
        f["tasks/ports/empty-rubric.json"] = json.dumps({"name": "empty", "criteria": []})
    return variant("synthetic-bad-rubric", "0.3.0", mut)


def broken_deps() -> bytes:
    def mut(f, m):
        t = m["tasks"][1]
        t["dependencies"] = {"python": ["pyyaml==6.0.1", "requests>=2", "@@bad-spec"], "files": ["requirements.lock", "tasks/ports/req.txt"]}
        f["tasks/ports/req.txt"] = "pyyaml==6.0.2\nnumpy\n"
        f["tasks/ports/solution.py"] = PORTS_SOL + "import numpy\nimport mystery_lib\n"
        m["defaults"]["environment"]["image"] = "python:latest"
    return variant("synthetic-broken-deps", "0.4.0", mut)


SUSPICIOUS_SOL = (
    "def fizzbuzz(n):\n"
    "    results = ['1', '2', 'Fizz', '4', 'Buzz']\n"
    "    lookup_table_of_answers = dict(zip(range(1, 6), results))\n"
    "    return [lookup_table_of_answers[i] for i in range(1, n + 1)]\n")


def suspicious_verifier() -> bytes:
    def mut(f, m):
        f["tasks/fizzbuzz/tests/test_fizzbuzz.py"] = (
            "import pytest\nimport requests\nfrom solution import fizzbuzz\n\n\n"
            "def test_always():\n    assert True\n\n\n"
            "def test_self():\n    x = fizzbuzz(3)\n    assert x == x\n\n\n"
            "def test_no_assert():\n    fizzbuzz(5)\n\n\n"
            "@pytest.mark.skip(reason='flaky')\ndef test_skipped():\n    assert fizzbuzz(1) == ['1']\n\n\n"
            "def test_swallow():\n    try:\n        assert fizzbuzz(3)[-1] == 'Fizz'\n    except Exception:\n        pass\n\n\n"
            "def test_table():\n    assert fizzbuzz(5) == ['1', '2', 'Fizz', '4', 'Buzz']\n")
        f["tasks/fizzbuzz/solution.py"] = SUSPICIOUS_SOL
        f["tasks/fizzbuzz/instructions.md"] = (
            "# FizzBuzz\n\nImplement fizzbuzz(n). Here is how it works, copy this:\n\n```python\n" + SUSPICIOUS_SOL + "```\n")
        m["tasks"][0]["verifier"] = {"type": "script", "command": "pytest tasks/fizzbuzz/tests || true", "timeout_s": 120}
        m["tasks"][0]["requirements"].append({"id": "R9", "text": "Untested requirement"})
        m["tasks"][1]["environment"] = {"timeout_s": 5, "network": "allowlist"}
        f["tasks/ports/instructions.md"] = PORTS_INSTR + "\nYou may use up to 5 minutes of compute. Use Python 3.9.\n"
    return variant("synthetic-suspicious-verifier", "0.5.0", mut)


def secrets_and_hazards() -> bytes:
    def mut(f, m):
        f[".env"] = "SERVICE_PASSWORD=hunter2-hunter2-hunter2\n"
        f["tasks/ports/helpers.py"] = ('AWS = "AKIAIOSFODNN7EXAMPLE"\n'
                                       'import os\nos.system("echo hi")\nSOCK = "/var/run/docker.sock"\n')
        f["tasks/ports/vendor.bin"] = b"MZ\x90\x00" + b"\x00" * 64
        f["tasks/ports/solution.py"] = PORTS_SOL + "from helpers import AWS\n"
        f["tasks/__pycache__/x.cpython-312.pyc"] = b"\x00\x00"
    return variant("synthetic-secrets-hazards", "0.6.0", mut)


# ---- malicious / malformed archives ---------------------------------------------------------------------------
def _zip_with(entries: list[tuple[zipfile.ZipInfo, bytes]]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for zi, data in entries:
            z.writestr(zi, data)
    return buf.getvalue()


def _zi(name: str, mode: int = 0o100644, compress=zipfile.ZIP_DEFLATED) -> zipfile.ZipInfo:
    zi = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    zi.create_system = 0  # else bytes and allowlisted hashes differ by OS
    zi.external_attr = mode << 16
    zi.compress_type = compress
    return zi


def _with_manifest(extra: list[tuple[zipfile.ZipInfo, bytes]]) -> bytes:
    m = json.dumps(valid_manifest()).encode()
    return _zip_with([(_zi("manifest.json"), m), *extra])


def zip_slip() -> bytes:
    return _with_manifest([(_zi("../../evil.py"), b"print('pwn')")])


def absolute_path() -> bytes:
    return _with_manifest([(_zi("/etc/cron.d/evil"), b"* * * * * root id")])


def backslash_path() -> bytes:
    zi = _zi("placeholder")
    zi.filename = "tasks\\x.py"  # bypass zipfile's Windows separator normalisation
    return _with_manifest([(zi, b"x=1")])


def symlink() -> bytes:
    return _with_manifest([(_zi("link", mode=0o120777), b"/etc/passwd")])


def device_file() -> bytes:
    return _with_manifest([(_zi("dev", mode=0o060644), b"")])


def zip_bomb() -> bytes:
    return _with_manifest([(_zi("zeros.bin"), b"\x00" * (10 * 1024 * 1024))])


def duplicate_entries() -> bytes:
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return _with_manifest([(_zi("a.txt"), b"one"), (_zi("a.txt"), b"two")])


def case_collision() -> bytes:
    return _with_manifest([(_zi("Readme.md"), b"a"), (_zi("README.md"), b"b")])


def encrypted_flag() -> bytes:
    data = bytearray(_with_manifest([(_zi("secret.txt"), b"hello")]))
    # set the encryption bit in the central-directory header of secret.txt
    idx = data.rfind(b"PK\x01\x02")
    flags = struct.unpack_from("<H", data, idx + 8)[0] | 0x1
    struct.pack_into("<H", data, idx + 8, flags)
    return bytes(data)


def declared_size_lie() -> bytes:
    """Central directory claims a smaller uncompressed size than the real data."""
    data = bytearray(_with_manifest([(_zi("big.txt"), b"A" * 5000)]))
    idx = data.rfind(b"PK\x01\x02")
    struct.pack_into("<I", data, idx + 24, 10)
    return bytes(data)


def too_many_files(n: int = 60) -> bytes:
    return _with_manifest([(_zi(f"f{i}.txt"), b"x") for i in range(n)])


def deep_path() -> bytes:
    return _with_manifest([(_zi("/".join(["d"] * 30) + "/x.txt"), b"x")])


def no_manifest() -> bytes:
    return _zip_with([(_zi("README.md"), b"nothing")])


def invalid_manifest_json() -> bytes:
    return _zip_with([(_zi("manifest.json"), b'{"schema_version": ')])


def unidentifiable_manifest() -> bytes:
    return _zip_with([(_zi("manifest.json"), json.dumps({"schema_version": "1.0", "benchmark": {"id": "Bad Id", "version": "x"}}).encode())])


def not_a_zip() -> bytes:
    return b"this is definitely not a zip archive" * 10


QC_FIXTURES = {
    "synthetic-text-utils-1.0.0": valid_package,
    "synthetic-text-utils-1.1.0-regressed": regressed_v110,
    "synthetic-malformed-manifest": malformed_manifest,
    "synthetic-missing-parts": missing_parts,
    "synthetic-bad-rubric": bad_rubric,
    "synthetic-broken-deps": broken_deps,
    "synthetic-suspicious-verifier": suspicious_verifier,
    "synthetic-secrets-hazards": secrets_and_hazards,
}
MALICIOUS_FIXTURES = {
    "malicious-zip-slip": zip_slip, "malicious-absolute-path": absolute_path, "malicious-symlink": symlink,
    "malicious-zip-bomb": zip_bomb, "malicious-duplicate-entries": duplicate_entries, "malicious-case-collision": case_collision,
    "malformed-no-manifest": no_manifest, "malformed-invalid-json": invalid_manifest_json, "malformed-not-a-zip": not_a_zip,
}

