"""Hostile-archive handling. Nothing is extracted and nothing is executed."""
import pytest

from app.ingest.archive import ArchiveLimits, ArchiveRejected, normalize_ref, validate_archive
from tests.fixtures import builders as b

SMALL = ArchiveLimits(max_file_count=50, max_upload_bytes=5 * 1024 * 1024, max_path_depth=12)


def codes(tmp_path, data: bytes, limits=SMALL) -> set[str]:
    p = tmp_path / "a.zip"
    p.write_bytes(data)
    with pytest.raises(ArchiveRejected) as e:
        validate_archive(p, limits)
    return {v.code for v in e.value.violations}


def test_valid_package_passes(tmp_path):
    p = tmp_path / "ok.zip"
    p.write_bytes(b.valid_package())
    rep = validate_archive(p, SMALL)
    assert rep.file_count == 10 and rep.uncompressed_bytes > 0


@pytest.mark.parametrize("builder,expected", [
    (b.zip_slip, "ARC_PATH_TRAVERSAL"),
    (b.absolute_path, "ARC_ABSOLUTE_PATH"),
    (b.backslash_path, "ARC_BAD_PATH"),
    (b.symlink, "ARC_SYMLINK"),
    (b.device_file, "ARC_SPECIAL_FILE"),
    (b.zip_bomb, "ARC_RATIO"),
    (b.duplicate_entries, "ARC_DUPLICATE"),
    (b.case_collision, "ARC_CASE_COLLISION"),
    (b.encrypted_flag, "ARC_ENCRYPTED"),
    (b.too_many_files, "ARC_TOO_MANY_FILES"),
    (b.deep_path, "ARC_PATH_TOO_DEEP"),
    (b.not_a_zip, "ARC_NOT_ZIP"),
])
def test_malicious_archives_are_rejected(tmp_path, builder, expected):
    assert expected in codes(tmp_path, builder())


def test_header_size_lie_is_rejected(tmp_path):
    assert codes(tmp_path, b.declared_size_lie()) & {"ARC_SIZE_MISMATCH", "ARC_CORRUPT"}


def test_total_uncompressed_and_per_file_limits(tmp_path):
    data = b._with_manifest([(b._zi("a.bin"), bytes(range(256)) * 400)])
    assert "ARC_FILE_TOO_LARGE" in codes(tmp_path, data, ArchiveLimits(max_file_bytes=1000))
    assert "ARC_TOTAL_TOO_LARGE" in codes(tmp_path, data, ArchiveLimits(max_uncompressed_bytes=1000))


def test_upload_size_limit(tmp_path):
    assert "ARC_TOO_LARGE" in codes(tmp_path, b.valid_package(), ArchiveLimits(max_upload_bytes=100))


def test_all_violations_are_reported_together(tmp_path):
    data = b._with_manifest([(b._zi("../x"), b"1"), (b._zi("/y"), b"2"), (b._zi("l", 0o120777), b"/etc")])
    assert {"ARC_PATH_TRAVERSAL", "ARC_ABSOLUTE_PATH"} <= codes(tmp_path, data)


@pytest.mark.parametrize("name", ["con.txt", "a/./b", "a//b", "trailing.", " lead", "nul\x00byte", "a" * 300])
def test_odd_names_rejected(tmp_path, name):
    assert codes(tmp_path, b._with_manifest([(b._zi(name), b"x")]))


@pytest.mark.parametrize("ref,ok", [("tasks/a/x.py", True), ("./tasks//a/x.py", True), ("../x", False), ("/etc/passwd", False),
                                    ("C:/x", False), ("a\\b", False), ("", False), ("a/../../b", False)])
def test_normalize_ref(ref, ok):
    assert (normalize_ref(ref) is not None) is ok


# ---- API-level behaviour -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("builder,status,code", [
    (b.zip_slip, 422, "ARC_PATH_TRAVERSAL"), (b.symlink, 422, "ARC_SYMLINK"), (b.zip_bomb, 422, "ARC_RATIO"),
    (b.no_manifest, 422, "MANIFEST_MISSING"), (b.invalid_manifest_json, 422, "MANIFEST_INVALID_JSON"),
    (b.unidentifiable_manifest, 422, "MANIFEST_UNIDENTIFIABLE"), (b.not_a_zip, 422, "ARC_NOT_ZIP"),
])
def test_api_rejects_and_stores_nothing(env, builder, status, code):
    r = env.upload(builder())
    assert r.status_code == status
    assert code in {v["code"] for v in r.json()["detail"]["violations"]}
    assert env.client.get("/api/v1/benchmarks").json() == []
    import os
    from app.core.config import get_settings
    leftovers = [f for f in os.listdir(get_settings().package_storage_dir) if f.startswith(".upload-")]
    assert leftovers == []  # temp files cleaned up on rejection
    assert env.queue == []


def test_api_rejects_oversized_declared_length(env, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "max_upload_bytes", 1000)
    r = env.upload(b.valid_package())
    assert r.status_code == 413

