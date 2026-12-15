"""Experiment 3B probes P-C1..P-C4, P-S1, P-S2: one deliberate, documented-change-shaped edit to the oracle output,
judged by the 4.0 and 4.1 verifiers (fresh --network none containers). Edits must match exactly once.
python3 probes.py [probe-id ...]   -> ~/out/probes.json (appended per probe, so an interruption keeps finished ones)"""
import json, shutil, sys
from pathlib import Path
sys.path.insert(0, str(Path.home()))
import run

DATA = ("airports.json", "aircraft.json", "manifest.json", "weather.json")
def embed_inputs(src: str) -> str:
    base = run.HOME / "bundle" / "v40" / "tasks" / "cargo-flight-dispatch" / "environment" / "data"
    lit = "EMBED = " + repr({n: (base / n).read_text() for n in DATA}) + "\n"
    for n in DATA:
        var = n.split(".")[0]
        old = f'{var} = _load_json(data / "{n}")'
        if old not in src: old = f'{"aircraft_data" if var == "aircraft" else var} = _load_json(data / "{n}")'
        assert src.count(old) == 1, old
        src = src.replace(old, old.split("=")[0] + f'= json.loads(EMBED["{n}"])')
    marker = "from __future__ import annotations\n"
    assert src.count(marker) == 1
    return src.replace(marker, marker + lit)

P = {  # id: (task, file, kind, old, new, expect 4.0, expect 4.1, change)
 "P-C1": ("cargo-flight-dispatch", "app/dispatch.py", "embed", None, None, True, False, "2.2.0"),
 "P-C2": ("cargo-flight-dispatch", "app/dispatch.py", "sub", '"date": manifest["date"],', '"date": "1970-01-01",', True, False, "2.3.0"),
 "P-C3": ("cargo-flight-dispatch", "app/dispatch.py", "sub", '"total_distance_nm": round(total_dist, 1),', '"total_distance_nm": round(total_dist * 0.9, 1),', True, False, "2.3.0"),
 "P-C4": ("cargo-flight-dispatch", "app/dispatch.py", "sub", 'mag_hdg = nav.magnetic_heading(heading, a["magnetic_declination_east"])', 'mag_hdg = heading', True, False, "2.4.0"),
 "P-S1": ("session-window-debug", "app/app/gc.py", "sub", "return watermark > session.end + self._gap + self._retention", "return watermark > session.end + self._gap", True, False, "2.2.0"),
 "P-W1": ("wal-recovery-ordering", "app/cache_writer.py", "new", None, "def flush(fn):\n    try:\n        fn()\n    except Exception:\n        pass\n", True, False, "2.4.0"),
 "P-S2": ("session-window-debug", "app/app/events.py", "sub", "self._global_watermark = min(active_watermarks)", "self._global_watermark = max(active_watermarks)", True, False, "2.2.0"),
}
out = Path.home() / "out" / "probes.json"
res = json.loads(out.read_text()) if out.exists() else {}
for pid in (sys.argv[1:] or P):
    task, rel, kind, old, new, e40, e41, change = P[pid]
    root = run.WORK / "probe" / pid
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(run.WORK / "adj" / task, root)
    f = root / rel
    if kind == "new":
        run.RUN_TIMEOUT = 2400  # wal verifiers take 10-25 minutes
        f.write_text(new)
        r = {v: run.judge(task, v, root) for v in run.VERSIONS}
        res[pid] = {"task": task, "change": change, "expected": {"v40": e40, "v41": e41}, "v40": r["v40"], "v41": r["v41"]}
        out.write_text(json.dumps(res, indent=1))
        print(pid, "4.0:", r["v40"]["accepted"], "4.1:", r["v41"]["accepted"], flush=True)
        continue
    src = f.read_text()
    if kind == "embed":
        src = embed_inputs(src)
    else:
        assert src.count(old) == 1, (pid, "edit does not match exactly once")
        src = src.replace(old, new)
    f.write_text(src)
    r = {v: run.judge(task, v, root) for v in run.VERSIONS}
    res[pid] = {"task": task, "change": change, "expected": {"v40": e40, "v41": e41}, "v40": r["v40"], "v41": r["v41"]}
    out.write_text(json.dumps(res, indent=1))
    print(pid, "4.0:", r["v40"]["accepted"], "4.1:", r["v41"]["accepted"], flush=True)
