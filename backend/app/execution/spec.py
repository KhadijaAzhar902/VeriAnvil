"""JSON-serialisable job/result contracts. A remote or cloud worker only needs to implement `Runner.run(JobSpec) -> SandboxResult`."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

MARKER = "\n@@EVALFORGE_RESULT@@"


@dataclass
class JobSpec:
    job_id: str
    image: str
    timeout_s: int
    memory_mb: int
    cpus: float
    pids: int
    disk_mb: int
    max_log_bytes: int
    payload: bytes = b""  # length-prefixed tar is built by the runner from this tar
    scratch_dirs: tuple[str, ...] = ()  # extra writable tmpfs mounts; only names in sandbox.SCRATCH_ALLOWED

    def public(self) -> dict[str, Any]:
        d = asdict(self)
        d.pop("payload")
        return d


@dataclass
class SandboxResult:
    infra_error: str | None = None          # daemon / image / attach failure => never a verdict about the package
    container_id: str | None = None
    image_id: str | None = None
    frame: dict | None = None               # structured result emitted by the trusted in-image entrypoint
    exit_code: int | None = None            # container exit code
    oom_killed: bool = False
    wall_timed_out: bool = False            # host-side watchdog fired (container force-killed)
    duration_ms: int = 0
    effective_host_config: dict = field(default_factory=dict)
    raw_log_tail: str = ""


class Runner(Protocol):
    name: str

    def run(self, spec: JobSpec) -> SandboxResult: ...
    def ping(self) -> bool: ...
