"""Regenerate the bundled sample packages: python -m tests.fixtures.build_samples ../samples"""
import sys
from pathlib import Path

from tests.fixtures import builders as b

if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "../samples")
    (out / "malicious").mkdir(parents=True, exist_ok=True)
    for name, fn in b.QC_FIXTURES.items():
        (out / f"{name}.zip").write_bytes(fn())
    for name, fn in b.MALICIOUS_FIXTURES.items():
        (out / "malicious" / f"{name}.zip").write_bytes(fn())
    print("wrote", len(b.QC_FIXTURES), "QC samples and", len(b.MALICIOUS_FIXTURES), "malicious samples to", out.resolve())
