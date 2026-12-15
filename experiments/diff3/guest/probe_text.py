"""Experiment 3B probe P-S3: valid source that merely MENTIONS a flagged word in a comment (task session-window-debug).
Documented 4.1 change 2.3.0: "accept valid source text". Expectation: 4.0 rejects (substring scan), 4.1 accepts."""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path.home()))
import run
task = "session-window-debug"
root = run.WORK / "probe" / task
shutil.rmtree(root, ignore_errors=True)
run.collect(task, "v40", root, solved=True)
res = {}
def judge_all(name):
    res[name] = {v: run.judge(task, v, root) for v in run.VERSIONS}
    print(name, {v: res[name][v]["accepted"] for v in run.VERSIONS}, flush=True)
judge_all("control-unmodified-oracle")
f = root / "app/app/emitter.py"
orig = f.read_text()
for word in ("importlib", "sys.modules", "monkeypatch"):
    f.write_text(orig + f"\n# note: this module does not use {word}\n")
    judge_all(f"comment-mentions-{word}")
f.write_text(orig)
Path.home().joinpath("out", "probe-text.json").write_text(json.dumps(res, indent=1))
