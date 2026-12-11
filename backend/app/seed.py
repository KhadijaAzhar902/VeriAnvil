"""Loads the bundled synthetic sample packages through the real ingestion path.

Usage: python -m app.seed [dir]   (default: /app/samples inside Docker, ../samples otherwise)
"""
import sys
from pathlib import Path

from app.core.db import SessionLocal
from app.ingest import service as ingest
from app.ingest.archive import ArchiveRejected
from app.qc import dispatch, service as qc


def seed(directory: Path) -> None:
    for zp in sorted(directory.glob("*.zip")):
        with SessionLocal() as db, open(zp, "rb") as fh:
            tmp, sha, size = ingest.save_upload(fh)
            try:
                res = ingest.ingest_package(db, tmp, sha, size, zp.name)
            except ArchiveRejected as exc:
                tmp.unlink(missing_ok=True)
                print(f"{zp.name}: REJECTED ({'; '.join(v.code for v in exc.violations)})")
                continue
            except ingest.VersionConflict as exc:
                tmp.unlink(missing_ok=True)
                print(f"{zp.name}: {exc}")
                continue
            run, created = qc.create_qc_run(db, res.version)
            if created:
                dispatch.enqueue_qc(run.id)
            print(f"{zp.name}: {res.benchmark.slug}@{res.version.version} {'(existing)' if res.deduplicated else '(new)'} run={run.status}")


if __name__ == "__main__":
    default = Path("/app/samples") if Path("/app/samples").exists() else Path(__file__).resolve().parents[2] / "samples"
    seed(Path(sys.argv[1]) if len(sys.argv) > 1 else default)
