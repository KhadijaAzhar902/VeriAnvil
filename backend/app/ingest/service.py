"""Package ingestion: validate -> identify -> persist metadata. Never executes package content."""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.ingest.archive import ArchiveLimits, ArchiveRejected, Violation, validate_archive
from app.ingest.manifest import (
    MANIFEST_PATH, SEMVER, SLUG, RubricSpec, effective_environment, parse_manifest_lenient,
)
from app.ingest.package import PackageView
from app.models import Benchmark, BenchmarkVersion, Rubric, Task


class VersionConflict(Exception):
    """Same benchmark id + version already exists with different content (versions are immutable)."""


@dataclass
class IngestResult:
    benchmark: Benchmark
    version: BenchmarkVersion
    deduplicated: bool


def storage_dir(settings: Settings | None = None) -> Path:
    p = Path((settings or get_settings()).package_storage_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def storage_path(sha256: str, settings: Settings | None = None) -> Path:
    return storage_dir(settings) / f"{sha256}.zip"


class UploadTooLarge(Exception):
    pass


def save_upload(stream: BinaryIO, settings: Settings | None = None) -> tuple[Path, str, int]:
    """Stream the upload to a private temp file with a hard size cap. Returns (tmp_path, sha256, size)."""
    s = settings or get_settings()
    tmp = storage_dir(s) / f".upload-{uuid.uuid4().hex}.tmp"
    h = hashlib.sha256()
    size = 0
    try:
        with open(tmp, "wb") as out:
            while chunk := stream.read(64 * 1024):
                size += len(chunk)
                if size > s.max_upload_bytes:
                    raise UploadTooLarge(size)
                h.update(chunk)
                out.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return tmp, h.hexdigest(), size


def _identify(pkg: PackageView) -> tuple[dict, dict]:
    """Return (raw_manifest, benchmark_meta) or raise ArchiveRejected."""
    if not pkg.has(MANIFEST_PATH):
        raise ArchiveRejected([Violation("MANIFEST_MISSING", f"package must contain {MANIFEST_PATH} at its root", MANIFEST_PATH)])
    data = pkg.read(MANIFEST_PATH)
    if data is None:
        raise ArchiveRejected([Violation("MANIFEST_TOO_LARGE", f"{MANIFEST_PATH} exceeds 1 MiB", MANIFEST_PATH)])
    try:
        raw = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ArchiveRejected([Violation("MANIFEST_INVALID_JSON", f"{MANIFEST_PATH} is not valid UTF-8 JSON: {exc}", MANIFEST_PATH)]) from exc
    meta = raw.get("benchmark") if isinstance(raw, dict) else None
    if not (isinstance(meta, dict) and isinstance(meta.get("id"), str) and re.match(SLUG, meta["id"])
            and isinstance(meta.get("version"), str) and re.match(SEMVER, meta["version"])):
        raise ArchiveRejected([Violation(
            "MANIFEST_UNIDENTIFIABLE",
            "manifest must contain benchmark.id (lowercase slug) and benchmark.version (semver) so the package can be versioned",
            MANIFEST_PATH)])
    return raw, meta


def ingest_package(db: Session, tmp_path: Path, sha256: str, size: int, filename: str,
                   settings: Settings | None = None) -> IngestResult:
    res = _ingest(db, tmp_path, sha256, size, filename, settings)  # archive handle is closed when this returns
    if res.deduplicated:
        tmp_path.unlink(missing_ok=True)
    return res


def _ingest(db: Session, tmp_path: Path, sha256: str, size: int, filename: str,
            settings: Settings | None = None) -> IngestResult:
    s = settings or get_settings()
    report = validate_archive(tmp_path, ArchiveLimits.from_settings(s))  # raises ArchiveRejected
    with PackageView(tmp_path) as pkg:
        raw, meta = _identify(pkg)
        parsed = parse_manifest_lenient(raw)
        slug, version = meta["id"], meta["version"]

        existing = db.scalar(select(Benchmark).where(Benchmark.slug == slug))
        if existing:
            same_sha = db.scalar(select(BenchmarkVersion).where(
                BenchmarkVersion.benchmark_id == existing.id, BenchmarkVersion.sha256 == sha256))
            if same_sha:
                return IngestResult(existing, same_sha, True)
            clash = db.scalar(select(BenchmarkVersion).where(
                BenchmarkVersion.benchmark_id == existing.id, BenchmarkVersion.version == version))
            if clash:
                raise VersionConflict(f"{slug}@{version} already exists with different content (sha256 {clash.sha256[:12]}…); bump the version")

        final = storage_path(sha256, s)
        bm = existing or Benchmark(slug=slug, source="upload", config={})
        bm.name = str(meta.get("name") or slug)[:200]
        bm.description = str(meta.get("description") or "")[:5000]
        bm.version, bm.package_sha256 = version, sha256
        task_specs = [(i, raw_t, t) for i, raw_t, t in parsed.tasks if isinstance(raw_t.get("id"), str)]
        ver = BenchmarkVersion(
            version=version, sha256=sha256, size_bytes=size, uncompressed_bytes=report.uncompressed_bytes,
            file_count=report.file_count, task_count=len(parsed.tasks), original_filename=(filename or "")[:255],
            storage_key=final.name, schema_version=str(parsed.schema_version)[:20] if parsed.schema_version else None,
            manifest=raw if isinstance(raw, dict) else {},
        )
        bm.versions.append(ver)

        seen: set[str] = set()
        for i, raw_t, t in task_specs:
            tid = raw_t["id"][:120]
            if tid in seen:
                continue  # duplicate IDs are reported by QC rule EF-MAN-002
            seen.add(tid)
            env = effective_environment(t, parsed.defaults) if t else {}
            task = Task(
                slug=tid, title=str(raw_t.get("title") or tid)[:300],
                instructions=(pkg.text(t.instructions) or "") if t else "",
                reference_solution_path=(t.reference_solution if t else None),
                test_suite_path=(t.tests[0] if t and t.tests else None),
                environment=env, spec=raw_t, version=ver, benchmark=bm,
            )
            if t and t.rubric:
                rb = _try_rubric(pkg, t.rubric)
                if rb:
                    task.rubrics.append(Rubric(name=rb.name, criteria=[c.model_dump() for c in rb.criteria],
                                               max_score=rb.max_score, source_path=t.rubric))
            db.add(task)
        db.add(bm)

    # The archive handle is closed here (required on Windows) before the file is moved into content-addressed storage.
    if final.exists():
        tmp_path.unlink(missing_ok=True)
    else:
        os.replace(tmp_path, final)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()  # concurrent identical upload won the race
        bm2 = db.scalar(select(Benchmark).where(Benchmark.slug == slug))
        v2 = db.scalar(select(BenchmarkVersion).where(BenchmarkVersion.benchmark_id == bm2.id, BenchmarkVersion.sha256 == sha256)) if bm2 else None
        if bm2 and v2:
            return IngestResult(bm2, v2, True)
        raise VersionConflict(f"{slug}@{version} conflicts with a concurrent upload")
    return IngestResult(bm, ver, False)


def _try_rubric(pkg: PackageView, path: str) -> RubricSpec | None:
    from app.ingest.archive import normalize_ref
    p = normalize_ref(path)
    text = pkg.text(p) if p else None
    if not text:
        return None
    try:
        return RubricSpec.model_validate(json.loads(text))
    except Exception:  # noqa: BLE001 - malformed rubrics are reported by QC, not ingestion
        return None
