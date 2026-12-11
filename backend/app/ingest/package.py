"""Read-only, bounded view over a (previously validated) package archive. Nothing is extracted or executed."""
from __future__ import annotations

import zipfile
from pathlib import Path

MAX_READ_BYTES = 1024 * 1024  # files larger than this are not analysed (reported by EF-ENG-002)


class PackageView:
    def __init__(self, path: Path):
        self._zf = zipfile.ZipFile(path)
        self.sizes: dict[str, int] = {i.orig_filename: i.file_size for i in self._zf.infolist() if not i.is_dir()}
        self._lower = {p.lower(): p for p in self.sizes}
        self._cache: dict[str, bytes | None] = {}
        self.skipped_large: list[str] = []

    def close(self) -> None:
        self._zf.close()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    @property
    def files(self) -> list[str]:
        return sorted(self.sizes)

    def has(self, path: str) -> bool:
        return path in self.sizes

    def case_variant(self, path: str) -> str | None:
        hit = self._lower.get(path.lower())
        return hit if hit and hit != path else None

    def read(self, path: str) -> bytes | None:
        if path not in self.sizes:
            return None
        if path in self._cache:
            return self._cache[path]
        if self.sizes[path] > MAX_READ_BYTES:
            if path not in self.skipped_large:
                self.skipped_large.append(path)
            self._cache[path] = None
            return None
        data = self._zf.read(path)
        self._cache[path] = data
        return data

    def text(self, path: str) -> str | None:
        data = self.read(path)
        if data is None:
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            return None
