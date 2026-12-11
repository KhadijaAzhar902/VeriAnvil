"""Structured response validation: turn raw model text into candidate code, or a precise, evidence-bearing failure."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

MAX_CODE_CHARS = 50_000
_FENCE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.S | re.I)


@dataclass
class ParseResult:
    ok: bool
    format: str
    code: str | None = None
    notes: str | None = None
    errors: list[str] = field(default_factory=list)
    lenient: bool = False  # accepted only after tolerant extraction (e.g. JSON wrapped in prose / fences)

    def as_dict(self) -> dict:
        return {"ok": self.ok, "format": self.format, "errors": self.errors, "lenient": self.lenient, "notes": self.notes,
                "code_chars": len(self.code) if self.code else 0}


def _json_files(text: str, filename: str) -> ParseResult:
    r = ParseResult(False, "json_files")
    raw, lenient = text.strip(), False
    obj = None
    try:
        obj = json.loads(raw)
    except ValueError:
        m = re.search(r"\{.*\}", raw, re.S)  # tolerate prose / fences around the object, but record that we had to
        if m:
            try:
                obj, lenient = json.loads(m.group(0)), True
            except ValueError:
                pass
    if obj is None:
        r.errors.append("response is not valid JSON" + (" (possibly truncated)" if raw.startswith("{") and not raw.endswith("}") else ""))
        return r
    if not isinstance(obj, dict) or not isinstance(obj.get("files"), dict):
        r.errors.append('JSON must be an object with a "files" object')
        return r
    files = obj["files"]
    if set(files) != {filename}:
        r.errors.append(f'"files" must contain exactly {filename!r}; got {sorted(files)}')
        return r
    code = files[filename]
    if not isinstance(code, str) or not code.strip():
        r.errors.append(f"{filename!r} must be a non-empty string")
        return r
    if len(code) > MAX_CODE_CHARS:
        r.errors.append(f"code exceeds {MAX_CODE_CHARS} characters")
        return r
    extra = set(obj) - {"files", "notes"}
    if extra:
        r.errors.append(f"unexpected top-level keys: {sorted(extra)}")
        r.lenient = True
    r.ok, r.code, r.lenient = True, code, lenient or r.lenient
    r.notes = obj.get("notes") if isinstance(obj.get("notes"), str) else None
    return r


def _fenced(text: str) -> ParseResult:
    r = ParseResult(False, "fenced_code")
    blocks = _FENCE.findall(text)
    if not blocks:
        r.errors.append("no fenced python code block found")
        return r
    if len(blocks) > 1:
        r.errors.append(f"expected exactly one code block, found {len(blocks)}")
        return r
    code = blocks[0]
    if not code.strip():
        r.errors.append("code block is empty")
    elif len(code) > MAX_CODE_CHARS:
        r.errors.append(f"code exceeds {MAX_CODE_CHARS} characters")
    else:
        r.ok, r.code = True, code
    return r


def parse_response(text: str | None, response_format: str, filename: str = "solution.py") -> ParseResult:
    if not text or not text.strip():
        return ParseResult(False, response_format, errors=["empty response"])
    return _json_files(text, filename) if response_format == "json_files" else _fenced(text)
