"""Trusted in-container harness (the image ENTRYPOINT).

Protocol
  stdin  : 8-byte big-endian length N, then N bytes of a TAR archive (job.json + workspace files). Length-prefixed so
           no EOF/half-close is needed over the Docker attach stream.
  stdout : exactly one result frame:   \\n@@EVALFORGE_RESULT@@<single-line JSON>\\n   (everything else is harness noise)
  exit   : 0 when a frame was produced; non-zero only if the harness itself failed.

Security notes
  * The tar is re-validated here (defense in depth, in addition to host-side validation): regular files/dirs only,
    no absolute paths, no '..', bounded count/size; extraction uses tarfile's 'data' filter.
  * The child (pytest) gets a minimal environment and its stdout/stderr are captured and bounded; it cannot write to the
    container's stdout, which carries only the frame.
  * A watchdog terminates the whole process group on timeout, and an overall alarm ensures the container cannot outlive
    its budget even if the host-side supervisor dies.
"""
import io
import json
import os
import resource
import signal
import struct
import subprocess
import sys
import tarfile
import threading
import time
from importlib import metadata

MARK = "@@EVALFORGE_RESULT@@"
WORK = os.environ.get("EVALFORGE_WORKDIR", "/work")
MAX_TAR = 64 * 1024 * 1024
MAX_FILES = 5000
MAX_FILE = 16 * 1024 * 1024


def emit(frame: dict) -> None:
    sys.stdout.write("\n" + MARK + json.dumps(frame, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def read_exact(stream, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = stream.read(min(1 << 20, n - len(buf)))
        if not chunk:
            raise EOFError(f"stdin closed after {len(buf)} of {n} bytes")
        buf += chunk
    return bytes(buf)


def extract(payload: bytes, dest: str) -> None:
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:") as tf:
        members = tf.getmembers()
        if len(members) > MAX_FILES:
            raise ValueError("too many entries")
        for m in members:
            n = m.name
            if n.startswith("/") or ".." in n.split("/") or "\\" in n or "\x00" in n:
                raise ValueError(f"unsafe path in payload: {n!r}")
            if not (m.isfile() or m.isdir()):
                raise ValueError(f"non-regular entry in payload: {n!r}")
            if m.size > MAX_FILE:
                raise ValueError(f"file too large: {n!r}")
        tf.extractall(dest, members=members, filter="data")


def tail(b: bytes, limit: int) -> tuple[str, bool]:
    truncated = len(b) > limit
    return b[-limit:].decode("utf-8", "replace"), truncated


def pump(stream, sink: bytearray, cap: int) -> None:
    # keep only the first cap/2 and last cap/2 bytes' worth: simple approach = rolling tail buffer
    while True:
        chunk = stream.read(8192)
        if not chunk:
            return
        sink += chunk
        if len(sink) > cap * 2:
            del sink[: len(sink) - cap]


def main() -> int:
    t_start = time.monotonic()
    frame = {"harness": "evalforge-entry/1", "python": sys.version.split()[0]}
    try:
        n = struct.unpack(">Q", read_exact(sys.stdin.buffer, 8))[0]
        if n > MAX_TAR:
            raise ValueError(f"payload too large: {n}")
        payload = read_exact(sys.stdin.buffer, n)
        extract(payload, WORK)
        job = json.load(open(os.path.join(WORK, "job.json"), encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        frame.update(stage="setup", setup_error=f"{type(exc).__name__}: {exc}", exit_code=None)
        emit(frame)
        return 0

    timeout = float(job["timeout_s"])
    cap = int(job.get("max_log_bytes", 65536))
    signal.signal(signal.SIGALRM, lambda *_: os._exit(124))
    signal.alarm(int(timeout) + 15)  # last-resort self-destruct
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    ws = os.path.join(WORK, job.get("workdir", "ws"))
    out_dir = os.path.join(WORK, "out")
    os.makedirs(out_dir, exist_ok=True)
    results_path = os.path.join(out_dir, "results.json")
    pythonpath = os.pathsep.join(os.path.join(ws, p) if p else ws for p in job.get("pythonpath", [""]))
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": pythonpath, "EVALFORGE_RESULTS": results_path, "PYTHONHASHSEED": "0",
        "PYTHONUNBUFFERED": "1", "TMPDIR": "/tmp",
    }
    env.update({k: str(v) for k, v in job.get("env", {}).items()})
    cmd = [sys.executable, "-B", "-m", "pytest", "-p", "evalforge_plugin", "-p", "no:cacheprovider", "-q", "--no-header",
           f"--rootdir={ws}", "-o", "addopts=", *job["test_paths"]]
    env["PYTHONPATH"] = pythonpath + os.pathsep + "/opt/evalforge"

    out, err = bytearray(), bytearray()
    timed_out = False
    t0 = time.monotonic()
    proc = subprocess.Popen(cmd, cwd=ws, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                            start_new_session=True)
    threads = [threading.Thread(target=pump, args=(proc.stdout, out, cap), daemon=True),
               threading.Thread(target=pump, args=(proc.stderr, err, cap), daemon=True)]
    for t in threads:
        t.start()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
    for t in threads:
        t.join(timeout=2)
    duration_ms = int((time.monotonic() - t0) * 1000)
    # make sure nothing is left behind in the group
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass

    results = {}
    if os.path.exists(results_path):
        try:
            results = json.load(open(results_path, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            results = {"unreadable_results": True}
    so, so_trunc = tail(bytes(out), cap)
    se, se_trunc = tail(bytes(err), cap)
    ru = resource.getrusage(resource.RUSAGE_CHILDREN)
    dists = {}
    for d in metadata.distributions():
        nm = (d.metadata["Name"] or "").lower()
        if nm in ("pytest", "pyyaml", "pluggy", "iniconfig", "packaging"):
            dists[nm] = d.version
    frame.update(
        stage="done", exit_code=None if timed_out else proc.returncode, timed_out=timed_out, duration_ms=duration_ms,
        stdout=so, stderr=se, stdout_truncated=so_trunc, stderr_truncated=se_trunc,
        tests=results.get("tests", []), collection_errors=results.get("collection_errors", []),
        collected=results.get("collected"), results_file=bool(results), pytest_exitstatus=results.get("exitstatus"),
        peak_rss_kb=int(ru.ru_maxrss), cpu_user_s=round(ru.ru_utime, 3), cpu_sys_s=round(ru.ru_stime, 3),
        packages=dists, harness_ms=int((time.monotonic() - t_start) * 1000),
    )
    emit(frame)
    return 0


if __name__ == "__main__":
    sys.exit(main())
