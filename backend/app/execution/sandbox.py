"""Docker sandbox runner. The ONLY component that talks to the Docker API (via the exec worker).

Isolation: no network, non-root, all capabilities dropped, no-new-privileges, read-only rootfs, tmpfs-only scratch space
with noexec, memory/pids/cpu/ulimit quotas, private IPC, no host mounts, no Docker socket, no env from the host.
Input arrives over stdin (a TAR), output leaves over stdout (one marker-delimited JSON frame). Containers are always removed.
"""
from __future__ import annotations

import json
import logging
import socket
import struct
import threading
import time
from typing import Any

from app.core.config import get_settings
from app.execution.spec import MARKER, JobSpec, SandboxResult

log = logging.getLogger(__name__)
LABEL = "evalforge.sandbox"
UID = 10001


SCRATCH_ALLOWED = frozenset({"/app", "/logs", "/solution", "/tests"})


def build_container_config(spec: JobSpec) -> dict[str, Any]:
    """Pure function: the exact kwargs for containers.create(). Unit-tested; the effective config is also read back from the daemon."""
    tm = f"rw,nosuid,nodev,noexec,size={spec.disk_mb}m,uid={UID},gid={UID},mode=0700"
    if extra := set(spec.scratch_dirs) - SCRATCH_ALLOWED:
        raise ValueError(f"scratch directory not allowed: {sorted(extra)}")
    return dict(
        image=spec.image, command=None, user=f"{UID}:{UID}", working_dir="/work", network_mode="none", network_disabled=True,
        read_only=True, cap_drop=["ALL"], security_opt=["no-new-privileges:true"], privileged=False,
        mem_limit=f"{spec.memory_mb}m", memswap_limit=f"{spec.memory_mb}m", nano_cpus=int(spec.cpus * 1_000_000_000),
        pids_limit=spec.pids, tmpfs={**{d: tm for d in spec.scratch_dirs}, "/work": tm, "/tmp": f"rw,nosuid,nodev,noexec,size=16m,uid={UID},gid={UID},mode=0700"},
        ulimits=[{"Name": "nofile", "Soft": 256, "Hard": 256}, {"Name": "core", "Soft": 0, "Hard": 0},
                 {"Name": "fsize", "Soft": spec.disk_mb * 1024 * 1024, "Hard": spec.disk_mb * 1024 * 1024}],
        init=True, ipc_mode="private", shm_size="8m", oom_score_adj=500, stdin_open=True, tty=False, detach=True,
        environment={"PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1", "HOME": "/tmp"},
        labels={LABEL: "1", "evalforge.job": spec.job_id},
        log_config={"Type": "json-file", "Config": {"max-size": "1m", "max-file": "1"}},
        volumes=None, mounts=None, auto_remove=False,
    )


def effective_hardening(attrs: dict) -> dict:
    """What the daemon actually applied (audit evidence stored with each job)."""
    hc, cfg = attrs.get("HostConfig", {}), attrs.get("Config", {})
    return {
        "network_mode": hc.get("NetworkMode"), "readonly_rootfs": hc.get("ReadonlyRootfs"), "privileged": hc.get("Privileged"),
        "cap_drop": hc.get("CapDrop"), "cap_add": hc.get("CapAdd"), "security_opt": hc.get("SecurityOpt"),
        "memory_bytes": hc.get("Memory"), "memory_swap_bytes": hc.get("MemorySwap"), "nano_cpus": hc.get("NanoCpus"),
        "pids_limit": hc.get("PidsLimit"), "user": cfg.get("User"), "binds": hc.get("Binds"), "mounts": hc.get("Mounts"),
        "tmpfs": sorted((hc.get("Tmpfs") or {}).keys()), "ipc_mode": hc.get("IpcMode"), "init": hc.get("Init"),
        "ulimits": [f"{u['Name']}={u['Soft']}" for u in (hc.get("Ulimits") or [])],
    }


def parse_frame(logs: bytes) -> dict | None:
    text = logs.decode("utf-8", "replace")
    i = text.rfind(MARKER)
    if i < 0:
        return None
    line = text[i + len(MARKER):].split("\n", 1)[0]
    try:
        f = json.loads(line)
    except ValueError:
        return None
    return f if isinstance(f, dict) else None


def _client():
    import docker
    host = get_settings().exec_docker_host
    return docker.DockerClient(base_url=host, timeout=60) if host else docker.from_env(timeout=60)


class DockerSandboxRunner:
    name = "docker"

    def __init__(self, client=None):
        self._client_obj = client

    @property
    def client(self):
        if self._client_obj is None:
            self._client_obj = _client()
        return self._client_obj

    def ping(self) -> bool:
        try:
            return bool(self.client.ping())
        except Exception:  # noqa: BLE001
            return False

    def run(self, spec: JobSpec) -> SandboxResult:
        res = SandboxResult()
        c = None
        t0 = time.monotonic()
        try:
            try:
                img = self.client.images.get(spec.image)  # never pulled: must already exist locally
                res.image_id = img.id
            except Exception as e:  # noqa: BLE001
                res.infra_error = f"runtime image unavailable: {type(e).__name__}: {e}"
                return res
            cfg = build_container_config(spec)
            c = self.client.containers.create(**{k: v for k, v in cfg.items() if v is not None and k not in ("command",)})
            res.container_id = c.id
            c.reload()
            res.effective_host_config = effective_hardening(c.attrs)
            sock = c.attach_socket(params={"stdin": 1, "stream": 1}, ws=False)
            raw = getattr(sock, "_sock", sock)
            c.start()
            payload = struct.pack(">Q", len(spec.payload)) + spec.payload
            sender = threading.Thread(target=self._send, args=(raw, payload), daemon=True)
            sender.start()
            deadline = spec.timeout_s + 30  # entrypoint enforces timeout_s itself; this is the host-side watchdog
            try:
                st = c.wait(timeout=deadline)
                res.exit_code = st.get("StatusCode")
            except Exception:  # noqa: BLE001 - includes read timeouts
                res.wall_timed_out = True
                try:
                    c.kill()
                except Exception:  # noqa: BLE001
                    pass
            sender.join(timeout=2)
            logs = c.logs(stdout=True, stderr=True, tail=2000)[-(spec.max_log_bytes * 8 + 65536):]
            c.reload()
            res.oom_killed = bool(c.attrs.get("State", {}).get("OOMKilled"))
            if res.exit_code is None:
                res.exit_code = c.attrs.get("State", {}).get("ExitCode")
            res.frame = parse_frame(logs)
            res.raw_log_tail = logs[-2000:].decode("utf-8", "replace")
        except Exception as e:  # noqa: BLE001
            res.infra_error = f"{type(e).__name__}: {e}"[:500]
        finally:
            res.duration_ms = int((time.monotonic() - t0) * 1000)
            if c is not None:
                self._destroy(c)
        return res

    @staticmethod
    def _send(sock, data: bytes) -> None:
        try:
            sock.sendall(data)
            try:
                sock.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        except OSError:
            pass

    @staticmethod
    def _destroy(c) -> None:
        for _ in range(3):
            try:
                c.remove(force=True, v=True)
                return
            except Exception as e:  # noqa: BLE001
                if "No such container" in str(e) or getattr(e, "status_code", None) == 404:
                    return
                time.sleep(0.5)
        log.error("could not remove sandbox container %s (janitor will retry)", c.id)
