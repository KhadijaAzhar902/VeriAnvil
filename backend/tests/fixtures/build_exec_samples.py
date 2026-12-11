"""Writes samples/exec/*.zip and the trusted-fixture allowlist (backend/app/execution/trusted_fixtures.json).
    python -m tests.fixtures.build_exec_samples"""
import hashlib
import json
from pathlib import Path

from tests.fixtures.exec_builders import EXEC_FIXTURES

ROOT = Path(__file__).resolve().parents[3]


def main() -> None:
    out = ROOT / "samples" / "exec"
    out.mkdir(parents=True, exist_ok=True)
    entries = []
    for slug, (fn, verdict, rules) in EXEC_FIXTURES.items():
        data = fn()
        (out / f"{slug}.zip").write_bytes(data)
        entries.append({"slug": slug, "sha256": hashlib.sha256(data).hexdigest(), "expected": verdict, "rules": sorted(rules)})
    p = ROOT / "backend" / "app" / "execution" / "trusted_fixtures.json"
    p.write_text(json.dumps({"note": "Original synthetic fixtures built by tests/fixtures/exec_builders.py. Only these (plus EXECUTION_TRUSTED_SHA256) may execute.",
                             "fixtures": entries}, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(entries)} fixtures")


if __name__ == "__main__":
    main()
