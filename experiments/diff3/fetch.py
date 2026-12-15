"""Pull result files from the VM into results/, keeping only small files that parse as expected."""
import json, subprocess, sys, pathlib
HERE = pathlib.Path(__file__).parent; OUT = HERE / "results"; MAX = 5_000_000
def run(*a): return subprocess.run([sys.executable, str(HERE / "vm.py"), *a], capture_output=True, text=True, timeout=120)
names = run("ssh", "ls out").stdout.split()
for n in names:
    if not (n.endswith(".json") or n.endswith(".log") or n.endswith(".txt")): continue
    dst = OUT / n
    r = run("get", f"out/{n}", str(dst))
    if r.returncode or not dst.exists(): print("FAIL", n); continue
    ok = dst.stat().st_size <= MAX
    if ok and n.endswith(".json"):
        try: json.loads(dst.read_text())
        except Exception: ok = False
    if not ok: dst.unlink(); print("REJECTED", n)
    else: print("ok", n, dst.stat().st_size)
