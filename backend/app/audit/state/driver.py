"""Trusted in-container driver for one state-audit scenario. Shipped into the sandbox as a pytest file.

It lays out /app, /solution and /tests from the job payload, runs a solution script, optionally perturbs the
resulting files, runs the task's verifier and prints one JSON line with the reward and the state of /app.

The solution and verifier share this container, so they could forge that line. That is acceptable only because the
tasks that reach here are allow-listed; it is not a boundary against hostile tasks.
"""
import hashlib
import json
import os
import shutil
import subprocess

MARK = "@@EFSTATE@@"
TEXT_LIMIT = 4096


def snapshot(root="/app"):
    out = {}
    for base, dirs, files in os.walk(root):
        for name in sorted(dirs + files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root)
            info = {"mode": oct(os.lstat(path).st_mode & 0o7777)}
            if os.path.islink(path):
                info.update(type="link", target=os.readlink(path))
            elif os.path.isdir(path):
                info["type"] = "dir"
            elif os.path.isfile(path):
                with open(path, "rb") as fh:
                    data = fh.read()
                info.update(type="file", sha=hashlib.sha256(data).hexdigest()[:16])
                if len(data) <= TEXT_LIMIT:
                    info["text"] = data.decode("utf-8", "replace")
            out[rel] = info
    return out


def perturb(op, rel):
    path = os.path.join("/app", rel)
    if op == "restore":
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copyfile(os.path.join("ef", "seed", rel), path)
        return
    if op == "delete":
        os.remove(path)
        return
    with open(path, "rb") as fh:
        data = fh.read()
    if op == "truncate":
        data = b""
    elif op == "append_line":
        data += (b"" if data.endswith(b"\n") or not data else b"\n") + b"unexpected extra line\n"
    elif op == "drop_last_line":
        data = b"".join(data.splitlines(True)[:-1])
    elif op == "reverse_lines":
        data = b"".join(line + b"\n" for line in reversed(data.splitlines()))
    elif op == "toggle_newline":
        data = data[:-1] if data.endswith(b"\n") else data + b"\n"
    elif op == "reformat_json":
        value = json.loads(data)
        if isinstance(value, dict):
            value = dict(reversed(list(value.items())))
        data = (json.dumps(value, indent=2) + "\n").encode()
    with open(path, "wb") as fh:
        fh.write(data)


def run(args, timeout):
    return subprocess.run(args, cwd="/app", capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL).returncode


def test_ef(capsys):
    with open(os.path.join("ef", "scenario.json"), encoding="utf-8") as fh:
        scenario = json.load(fh)
    for name, dest in (("seed", "/app"), ("solution", "/solution"), ("tests", "/tests")):
        src = os.path.join("ef", name)
        if os.path.isdir(src):
            shutil.copytree(src, dest, dirs_exist_ok=True)
    os.makedirs("/logs/verifier", exist_ok=True)
    before = snapshot()
    solve_exit = None
    if scenario["script"] is not None:
        with open("/solution/_scenario.sh", "w", encoding="utf-8", newline="\n") as fh:
            fh.write(scenario["script"])
        solve_exit = run(["bash", "/solution/_scenario.sh"], scenario["timeout_s"])
    for op, rel in scenario["perturb"]:
        perturb(op, rel)
    after = snapshot()
    verifier_exit = run(["bash", "/tests/test.sh"], scenario["timeout_s"])
    try:
        with open("/logs/verifier/reward.txt", encoding="utf-8") as fh:
            reward = float(fh.read().strip())
    except (OSError, ValueError):
        reward = None
    with capsys.disabled():
        print("\n" + MARK + json.dumps({"reward": reward, "solve_exit": solve_exit, "verifier_exit": verifier_exit,
                                        "before": before, "after": after}))
