"""Builds the sandbox payload (a TAR) from a stored package. Re-validates the archive and its checksum first.
Nothing is extracted to the host filesystem: files are read from the zip into memory and streamed to the container."""
from __future__ import annotations

import hashlib
import io
import json
import posixpath
import tarfile
import zipfile
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.ingest.archive import ArchiveLimits, ArchiveRejected, validate_archive

MAX_PAYLOAD_BYTES = 16 * 1024 * 1024
MAX_MEMBER_BYTES = 1024 * 1024


class IntegrityError(Exception):
    """Stored archive no longer matches its recorded checksum or fails revalidation. Never executed."""


def verify_archive(path: Path, expected_sha256: str) -> None:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while chunk := f.read(1 << 20):
                h.update(chunk)
    except FileNotFoundError as e:
        raise IntegrityError(f"archive missing from storage: {path.name}") from e
    if h.hexdigest() != expected_sha256:
        raise IntegrityError("stored archive checksum does not match the recorded version checksum")
    try:
        validate_archive(path, ArchiveLimits.from_settings(get_settings()))
    except ArchiveRejected as e:
        raise IntegrityError(f"archive failed revalidation: {e}") from e


@dataclass
class TaskPlan:
    slug: str
    tests: list[str]
    solution: str
    controls: list[dict]  # {id, path, expected_failures}
    timeout_s: int
    memory_mb: int
    cpus: float
    network: str


def _safe(p: str) -> bool:
    return bool(p) and not p.startswith("/") and "\\" not in p and "\x00" not in p and ".." not in p.split("/")


def build_payload(zip_path: Path, plan: TaskPlan, control_path: str | None, repeat_index: int, max_log_bytes: int, solution_override: bytes | None = None) -> bytes:
    """control_path=None -> oracle (reference solution). Otherwise the control file REPLACES the solution content."""
    sol_dir = posixpath.dirname(plan.solution)
    test_dirs = {posixpath.dirname(t) for t in plan.tests}
    exclude = {c["path"] for c in plan.controls} | {plan.solution}
    with zipfile.ZipFile(zip_path) as zf:
        names = {i.orig_filename: i for i in zf.infolist() if not i.is_dir()}
        want: dict[str, bytes] = {}

        def add(name: str, content_from: str | None = None) -> None:
            src = content_from or name
            info = names.get(src)
            if info is None or not _safe(name):
                raise IntegrityError(f"declared file missing or unsafe: {src}")
            if info.file_size > MAX_MEMBER_BYTES:
                raise IntegrityError(f"file too large for sandbox payload: {src}")
            want[name] = zf.read(info)

        add(plan.solution, control_path)  # same destination path either way
        if solution_override is not None:  # model-generated candidate replaces the solution file (still run only inside the sandbox)
            if len(solution_override) > MAX_MEMBER_BYTES:
                raise IntegrityError("candidate solution too large")
            want[plan.solution] = solution_override
        for t in plan.tests:
            add(t)
        for n in sorted(names):  # sibling support files (conftest.py, helpers) next to tests / solution
            d = posixpath.dirname(n)
            if n in exclude or n in want or n.endswith("/") or not (d in test_dirs or d == sol_dir):
                continue
            if n.lower().endswith((".py", ".txt", ".json", ".yaml", ".yml", ".ini", ".cfg", ".toml", ".csv")) and names[n].file_size <= MAX_MEMBER_BYTES:
                add(n)
    job = {
        "timeout_s": plan.timeout_s, "test_paths": plan.tests, "pythonpath": [sol_dir, ""], "workdir": "ws",
        "env": {"EVALFORGE_REPEAT_INDEX": str(repeat_index)}, "max_log_bytes": max_log_bytes,
    }
    return pack_payload(job, want)


def pack_payload(job: dict, files: dict[str, bytes]) -> bytes:
    """Deterministic TAR of job.json plus workspace files, as the trusted in-image entrypoint expects."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tf:
        def put(name: str, data: bytes) -> None:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode, ti.mtime, ti.uid, ti.gid = len(data), 0o644, 0, 0, 0
            tf.addfile(ti, io.BytesIO(data))
        put("job.json", json.dumps(job).encode())
        for name in sorted(files):
            put(f"ws/{name}", files[name])
    data = buf.getvalue()
    if len(data) > MAX_PAYLOAD_BYTES:
        raise IntegrityError("sandbox payload exceeds size limit")
    return data
