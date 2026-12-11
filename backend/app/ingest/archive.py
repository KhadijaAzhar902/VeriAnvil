"""Hostile-archive validation.

The archive is inspected and stream-verified WITHOUT extracting anything to disk and without executing any content.
All violations (up to a cap) are collected so the uploader gets complete feedback.
"""
from __future__ import annotations

import posixpath
import re
import stat
import unicodedata
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import Settings

ALLOWED_COMPRESSION = {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}
WINDOWS_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}
MAX_VIOLATIONS = 25
CHUNK = 64 * 1024
RATIO_MIN_SIZE = 64 * 1024  # ratios of tiny files are meaningless


@dataclass(frozen=True)
class ArchiveLimits:
    max_upload_bytes: int = 25 * 1024 * 1024
    max_uncompressed_bytes: int = 200 * 1024 * 1024
    max_file_bytes: int = 20 * 1024 * 1024
    max_file_count: int = 2000
    max_compression_ratio: float = 100.0
    max_path_length: int = 240
    max_path_depth: int = 12

    @classmethod
    def from_settings(cls, s: Settings) -> "ArchiveLimits":
        return cls(s.max_upload_bytes, s.max_uncompressed_bytes, s.max_file_bytes, s.max_file_count,
                   s.max_compression_ratio, s.max_path_length, s.max_path_depth)


@dataclass
class Violation:
    code: str
    message: str
    path: str | None = None

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "path": self.path}


class ArchiveRejected(Exception):
    def __init__(self, violations: list[Violation]):
        self.violations = violations
        super().__init__("; ".join(f"{v.code}: {v.message}" for v in violations[:3]))


@dataclass
class ArchiveEntry:
    path: str
    size: int
    compressed_size: int


@dataclass
class ArchiveReport:
    entries: list[ArchiveEntry] = field(default_factory=list)  # regular files only
    uncompressed_bytes: int = 0

    @property
    def file_count(self) -> int:
        return len(self.entries)


def _check_path(raw: str, limits: ArchiveLimits) -> str | None:
    """Return a problem description, or None if the entry name is acceptable."""
    if "\x00" in raw or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return ("ARC_BAD_PATH", "path contains NUL/control characters")
    if "\\" in raw:
        return ("ARC_BAD_PATH", "path contains a backslash (ambiguous across platforms)")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        return ("ARC_ABSOLUTE_PATH", "absolute path")
    name = raw.rstrip("/")
    if not name:
        return ("ARC_BAD_PATH", "empty path")
    parts = name.split("/")
    if any(p == ".." for p in parts):
        return ("ARC_PATH_TRAVERSAL", "path traversal ('..') component")
    if any(p in ("", ".") for p in parts):
        return ("ARC_BAD_PATH", "empty or '.' path component")
    if len(name) > limits.max_path_length or any(len(p) > 255 for p in parts):
        return ("ARC_PATH_TOO_LONG", f"path longer than {limits.max_path_length} characters")
    if len(parts) > limits.max_path_depth:
        return ("ARC_PATH_TOO_DEEP", f"path deeper than {limits.max_path_depth} levels")
    for p in parts:
        if p != p.strip() or p.endswith("."):
            return ("ARC_BAD_PATH", "component with leading/trailing space or trailing dot")
        if p.split(".")[0].lower() in WINDOWS_RESERVED:
            return ("ARC_BAD_PATH", f"reserved device name '{p}'")
    return None


def validate_archive(path: Path, limits: ArchiveLimits) -> ArchiveReport:
    """Raise ArchiveRejected if the file is not a safe, well-formed ZIP within limits."""
    violations: list[Violation] = []

    def add(code: str, msg: str, p: str | None = None) -> None:
        if len(violations) < MAX_VIOLATIONS:
            violations.append(Violation(code, msg, p))

    size = path.stat().st_size
    if size == 0:
        raise ArchiveRejected([Violation("ARC_NOT_ZIP", "file is empty")])
    if size > limits.max_upload_bytes:
        raise ArchiveRejected([Violation("ARC_TOO_LARGE", f"upload is {size} bytes; limit is {limits.max_upload_bytes}")])
    if not zipfile.is_zipfile(path):
        raise ArchiveRejected([Violation("ARC_NOT_ZIP", "not a valid ZIP archive")])

    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, NotImplementedError, OSError) as exc:
        raise ArchiveRejected([Violation("ARC_CORRUPT", f"unreadable ZIP: {exc}")]) from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > limits.max_file_count:
            raise ArchiveRejected([Violation("ARC_TOO_MANY_FILES", f"{len(infos)} entries; limit is {limits.max_file_count}")])

        seen_exact: set[str] = set()
        seen_folded: dict[str, str] = {}
        seen_offsets: set[int] = set()
        report = ArchiveReport()
        declared_total = 0
        declared_compressed = 0

        for info in infos:
            raw = info.orig_filename
            problem = _check_path(raw, limits)
            if problem:
                add(problem[0], problem[1], raw[:200])
                continue
            is_dir = raw.endswith("/")
            name = raw.rstrip("/")

            if raw in seen_exact:
                add("ARC_DUPLICATE", "duplicate entry name", name)
            seen_exact.add(raw)
            folded = unicodedata.normalize("NFC", name).casefold()
            if folded in seen_folded and seen_folded[folded] != name:
                add("ARC_CASE_COLLISION", f"collides with '{seen_folded[folded]}' on case-insensitive/normalizing filesystems", name)
            seen_folded.setdefault(folded, name)
            if info.header_offset in seen_offsets:
                add("ARC_OVERLAP", "entries share the same data offset", name)
            seen_offsets.add(info.header_offset)

            if info.flag_bits & 0x1:
                add("ARC_ENCRYPTED", "encrypted entries are not allowed", name)
                continue
            if info.compress_type not in ALLOWED_COMPRESSION:
                add("ARC_UNSUPPORTED_COMPRESSION", f"compression method {info.compress_type} not allowed (use stored/deflate)", name)
                continue

            mode = info.external_attr >> 16
            ftype = stat.S_IFMT(mode)
            if ftype == stat.S_IFLNK:
                add("ARC_SYMLINK", "symbolic links are not allowed", name)
                continue
            if ftype not in (0, stat.S_IFREG, stat.S_IFDIR):
                add("ARC_SPECIAL_FILE", "device/fifo/socket entries are not allowed", name)
                continue
            if is_dir:
                continue

            if info.file_size > limits.max_file_bytes:
                add("ARC_FILE_TOO_LARGE", f"{info.file_size} bytes uncompressed; per-file limit is {limits.max_file_bytes}", name)
                continue
            if info.file_size >= RATIO_MIN_SIZE and info.file_size / max(info.compress_size, 1) > limits.max_compression_ratio:
                add("ARC_RATIO", f"compression ratio {info.file_size / max(info.compress_size, 1):.0f}:1 exceeds {limits.max_compression_ratio:.0f}:1 (zip bomb)", name)
                continue
            declared_total += info.file_size
            declared_compressed += info.compress_size
            report.entries.append(ArchiveEntry(name, info.file_size, info.compress_size))

        if declared_total > limits.max_uncompressed_bytes:
            add("ARC_TOTAL_TOO_LARGE", f"declared uncompressed total {declared_total} exceeds {limits.max_uncompressed_bytes}")
        if declared_total >= RATIO_MIN_SIZE and declared_total / max(declared_compressed, 1) > limits.max_compression_ratio:
            add("ARC_RATIO", f"overall compression ratio exceeds {limits.max_compression_ratio:.0f}:1")

        if violations:
            raise ArchiveRejected(violations)

        # Stream-verify actual decompressed sizes (headers may lie) and CRCs, bounded by the limits.
        actual_total = 0
        for info in infos:
            if info.is_dir():
                continue
            name = info.orig_filename
            read = 0
            try:
                with zf.open(info) as fh:
                    while chunk := fh.read(CHUNK):
                        read += len(chunk)
                        actual_total += len(chunk)
                        if read > info.file_size or read > limits.max_file_bytes or actual_total > limits.max_uncompressed_bytes:
                            raise ArchiveRejected([Violation("ARC_SIZE_MISMATCH", "decompressed data exceeds declared/limit size", name)])
            except ArchiveRejected:
                raise
            except (zipfile.BadZipFile, EOFError, RuntimeError, OSError, ValueError) as exc:
                raise ArchiveRejected([Violation("ARC_CORRUPT", f"corrupt entry: {exc}", name)]) from exc
            if read != info.file_size:
                raise ArchiveRejected([Violation("ARC_SIZE_MISMATCH", f"declared {info.file_size} bytes, got {read}", name)])
        report.uncompressed_bytes = actual_total
        return report


def normalize_ref(ref: str) -> str | None:
    """Normalize a manifest-relative reference; None if it is unsafe (absolute, escapes root, backslashes)."""
    if not isinstance(ref, str) or not ref or "\\" in ref or "\x00" in ref:
        return None
    if ref.startswith("/") or re.match(r"^[A-Za-z]:", ref):
        return None
    norm = posixpath.normpath(ref)
    if norm == ".." or norm.startswith("../") or norm == ".":
        return None
    return norm
