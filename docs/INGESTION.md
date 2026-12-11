# Ingestion and archive security

Uploaded packages are **untrusted**. Ingestion never extracts to disk and never executes anything: the archive is
inspected through the ZIP central directory and stream-verified in memory, then stored as-is under its checksum.

## Pipeline (`POST /api/v1/packages`, multipart `file`)
1. **Pre-parse gate** (middleware): `Content-Length` required and ≤ limit + 64 KiB, so oversized bodies are refused
   (411/413) before the multipart parser can spool them to disk.
2. **Bounded streaming** to a private temp file with a hard byte cap while computing SHA-256.
3. **Archive validation** (`app/ingest/archive.py`) — all violations are collected (max 25) and returned together.
4. **Identification**: `manifest.json` parsed as JSON; `benchmark.id` + `benchmark.version` required.
5. **Persist**: temp file moved to `PACKAGE_STORAGE_DIR/<sha256>.zip` (content-addressed, name never derived from the
   upload); metadata, tasks and rubrics stored; QC run queued (idempotent). Temp files are removed on every rejection.

## Rejection codes (HTTP 422 unless noted)
| Code | Condition |
|---|---|
| `ARC_TOO_LARGE` (413) | upload > `MAX_UPLOAD_BYTES` (25 MiB) |
| `ARC_NOT_ZIP`, `ARC_CORRUPT` | not a ZIP / unreadable entry / CRC failure |
| `ARC_TOO_MANY_FILES` | > 2000 entries |
| `ARC_FILE_TOO_LARGE`, `ARC_TOTAL_TOO_LARGE` | > 20 MiB per file / > 200 MiB total uncompressed |
| `ARC_RATIO` | per-file (≥ 64 KiB) or overall compression ratio > 100:1 (zip bomb) |
| `ARC_SIZE_MISMATCH` | actual decompressed bytes differ from the declared header size (lying headers) |
| `ARC_PATH_TRAVERSAL`, `ARC_ABSOLUTE_PATH` | `..` component; `/x` or `C:` paths |
| `ARC_BAD_PATH` | NUL/control chars, backslashes, empty or `.` components, trailing dot/space, Windows device names |
| `ARC_PATH_TOO_LONG`, `ARC_PATH_TOO_DEEP` | > 240 chars (255 per component) / > 12 levels |
| `ARC_SYMLINK`, `ARC_SPECIAL_FILE` | symlinks; device/fifo/socket entries |
| `ARC_DUPLICATE`, `ARC_CASE_COLLISION`, `ARC_OVERLAP` | duplicate names; names that collide after NFC + case folding; shared data offsets |
| `ARC_ENCRYPTED`, `ARC_UNSUPPORTED_COMPRESSION` | encrypted entries; anything except stored/deflate |
| `MANIFEST_MISSING`, `MANIFEST_INVALID_JSON`, `MANIFEST_UNIDENTIFIABLE`, `MANIFEST_TOO_LARGE` | manifest problems |
| `VERSION_CONFLICT` (409) | same `id@version`, different content |

Limits are configurable through environment variables (see `app/core/config.py`).

## Not covered yet (see roadmap)
Malware/AV scanning, per-tenant quotas and rate limiting, upload authentication, signed packages. Static QC flags
dangerous constructs (`EF-SEC-*`) but cannot substitute for the Phase-3 sandbox.
