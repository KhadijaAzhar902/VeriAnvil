"""Experiment 3B: for each survivor id, write the exact change against the oracle output (unified diff) to ~/out/survivors.json.
Rebuilds the candidates with the same code as run.py, so ids match.  python3 dump_survivors.py ids.json"""
import ast, difflib, json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path.home()))
import run
ids = json.loads(Path(sys.argv[1]).read_text())
out = {}
for task, want in ids.items():
    root = run.WORK / "adj" / task
    shutil.rmtree(root, ignore_errors=True)
    run.collect(task, "v40", root, solved=True)
    base = root
    instruction = (run.HOME / "bundle" / "v41" / "tasks" / task / "instruction.md").read_text()
    out[task] = {}
    for cid, kind, expected, rel, new in run.candidates(base, instruction):
        if cid not in want:
            continue
        old = (base / rel).read_text("utf-8") if (base / rel).exists() else ""
        if new is None:
            diff = f"(file deleted: {rel}, {len(old)} bytes)"
        else:
            new_t = new.decode()
            if rel.endswith(".py"):  # candidates are ast.unparse output: normalise the base the same way so only real changes show
                old = ast.unparse(ast.parse(old)) + "\n"
                new_t = ast.unparse(ast.parse(new_t)) + "\n"
            diff = "".join(difflib.unified_diff(old.splitlines(True), new_t.splitlines(True), rel, rel + " (candidate)", n=2))
        out[task][cid] = {"kind": kind, "rel": rel, "diff": diff[:4000]}
Path.home().joinpath("out", "survivors.json").write_text(json.dumps(out, indent=1))
print({t: len(v) for t, v in out.items()})
