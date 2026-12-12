# Sandboxed execution & oracle validation (Phase 3)

VeriAnvil can run the **reference solution** ("oracle") of a benchmark task against its tests, and run **known-incorrect
solutions** ("negative controls") against the same tests, inside locked-down Docker containers. The result is a runtime verdict
**PASS / FAIL / INCONCLUSIVE** with evidence, stored *beside* (never merged into) the static QC verdict GO / REVIEW / NO-GO.

> **Scope and honesty.** Only original synthetic fixtures on an explicit allowlist can execute. Uploaded packages are still
> analysed statically and are **never run**. Docker is *not* a sufficient boundary for hostile code (see "Limits of the sandbox").
> A runtime PASS shows that the oracle and its verifier agree and that known-wrong solutions are rejected. It is **not** a
> proof that the tests are complete or the solution is correct.

## Architecture

```
 browser ──► API (FastAPI)  ── no Docker access, no socket ──► Postgres / Redis
               │  POST /api/v1/execution/runs  (operator token, trusted package only)
               │  creates run + one job row per (task × subject × repeat), publishes one Celery message per job
               ▼
        Redis broker ──queue "exec"──► exec-worker (Celery, concurrency N)
                                          │  governor lease (slots / CPU / memory, shared via Redis)
                                          │  re-hash stored zip == version.sha256, re-run validate_archive
                                          │  build payload TAR in memory (declared tests + solution or control)
                                          ▼
                                   docker-proxy (internal network, containers+images only)
                                          ▼
                                   sandbox container (one per job, removed afterwards)
                                     stdin  ◄── 8-byte length + TAR   (the only input)
                                     stdout ──► one JSON result frame (the only output)
```

* **Separation.** The API, the QC worker and the frontend have no Docker access. Only the `exec-worker` can reach the daemon,
  through `tecnativa/docker-socket-proxy` on an `internal: true` network, which allows only container and image calls
  (no exec, volumes, build, networks, swarm, secrets, plugins, system). The socket itself is mounted only into that proxy.
* **Queues.** QC runs use the default `celery` queue; execution uses the separate `exec` queue (`evalforge.exec.job`,
  `evalforge.exec.sweep`). The QC worker cannot receive execution jobs.
* **Remote / cloud workers.** `JobSpec` and `SandboxResult` (`app/execution/spec.py`) are plain JSON-serialisable contracts and
  `Runner` is a two-method protocol. A remote worker only needs the same Redis/Postgres access and a `Runner`; the resource
  governor is Redis-based, so capacity limits are shared across every worker. Nothing assumes a local filesystem except the
  package store, which a remote worker would read from object storage.
* **Parallelism.** `EXEC_WORKER_CONCURRENCY` (Celery processes) × governor limits (`EXEC_MAX_CONCURRENT`, `EXEC_TOTAL_CPUS`,
  `EXEC_TOTAL_MEMORY_MB`, defaults 6 / 6 / 4096 MB on an 8-CPU, 7.7 GB Docker VM). When capacity is unavailable a job is *deferred*
  (re-enqueued after 3 s) — it is not an error and does not consume a retry.

## Trust model (what may execute)

1. The package's sha256 must be on `backend/app/execution/trusted_fixtures.json` (deterministic synthetic fixtures built by
   `tests/fixtures/exec_builders.py`; a test fails if the file and the builders diverge) or in `EXEC_TRUSTED_SHA256`.
2. The caller must send `Authorization: Bearer <OPERATOR_TOKEN>` (constant-time compare). Empty server token ⇒ `503`
   (feature disabled); missing/wrong ⇒ `401`; not allow-listed ⇒ `403`. Read endpoints stay open like the rest of the API.
3. Images named in a package are **never pulled or built**. `python:3.12*` maps onto the predefined `evalforge/runtime-py312:1`
   (pytest 8.3.4, PyYAML 6.0.2). Anything else, or a dependency not preinstalled, is a preflight config error
   (`EF-RUN-011`, INCONCLUSIVE) and starts no container. The sandbox has no network, so dependencies cannot be installed.
4. Before each job the stored archive is re-hashed against `version.sha256` and re-validated with the ingestion rules.

There is deliberately no code path that executes an arbitrary upload. `EXEC_ENABLED=false` disables everything.

## Sandbox controls (defense in depth)

| Control | Setting |
|---|---|
| Network | `network_mode=none` |
| Identity | non-root `10001:10001`, `no-new-privileges`, `cap_drop=[ALL]`, not privileged |
| Filesystem | read-only rootfs; tmpfs `/work` (`EXEC_DISK_MB`) and `/tmp` (16 MB), `noexec,nosuid,nodev`; no bind mounts or volumes |
| Resources | memory = swap limit, CPU quota, `pids_limit`, ulimits (nofile, core=0, fsize), `oom_score_adj`, private IPC, small `/dev/shm` |
| Time | entrypoint timeout + in-container `alarm(timeout+15)` self-destruct + host watchdog (`timeout+30`) |
| Output | child stdout/stderr bounded to a tail (`EXEC_MAX_LOG_BYTES`); host reads a bounded log tail |
| Host exposure | no Docker socket, host credentials, env vars or host paths in the container; minimal env |
| Input validation | entrypoint rejects absolute / `..` / backslash / NUL paths, links, devices, oversize members and payloads |
| Cleanup | `finally: remove(force, v)` after every job (success, failure, timeout, crash); janitor on worker start removes labelled sandboxes that exited or outlived `max timeout + 120 s` |

The daemon-reported effective configuration (`HostConfig`) is stored with every job (`sandbox.hardening`) and shown in the UI.

### Limits of the sandbox (read this)

* **Docker/containers share the host kernel.** A kernel or runtime vulnerability can break out. Containers are *not* a
  sufficient boundary for hostile workloads; that is why only allow-listed original fixtures run and untrusted execution is disabled.
  Running untrusted code would require a VM-grade boundary (gVisor, Kata, Firecracker) on dedicated, disposable hosts — out of scope.
* The docker-socket proxy still holds the Docker socket; whoever controls the proxy controls the daemon. It is only reachable
  from the exec worker over an internal network.
* The result frame is produced by the same container the tests run in. A hostile test could forge it, or tamper with the
  pytest plugin. Acceptable only because fixtures are trusted; a hostile-code design needs a separate verifier process/container.
* Memory accounting: peak RSS is the test process's `getrusage(RUSAGE_CHILDREN)`; it is not a cgroup high-water mark.
  CPU is limited by quota; CPU utilisation is not reported as a limit.
* The tmpfs holding test files counts toward the container memory limit.

## Oracle & negative-control validation

Manifest (additive, schema 1.0): `tasks[].negative_controls: [{id, path, description, expected_failures: [test-id substrings]}]`.
A control **replaces the reference solution file** at the same path; everything else is identical.

Per task, `repeats` runs (default 3) of the oracle and of every control are executed as independent jobs. Each run produces a
*result digest* (hash of the sorted `(test id, outcome)` pairs plus the outcome category — durations excluded); differing digests
mean non-reproducible results.

| Task verdict | When |
|---|---|
| **FAIL** | oracle fails / times out / is OOM-killed / verifier errors / runs no tests; oracle or a control is flaky; a control passes (weak verifier) |
| **INCONCLUSIVE** | preflight/config problem, environment or infrastructure failure, unsupported dependency, invalid or unexpected-failure control, **no valid rejected control** (including none declared) |
| **PASS** | oracle passes in every repeat **and** at least one valid control is rejected for the expected reason, with no flakiness, no environment failures and no accepted controls |

Run verdict: any task FAIL → FAIL; else any INCONCLUSIVE (or no tasks) → INCONCLUSIVE; else PASS.
An environment failure is **never** counted as a successful negative control. Rules are catalogued in `QC_RULES.md` (`EF-RUN-001…014`).

## Job lifecycle, idempotency, recovery

* `execution_results` is the job table (`queued → running → completed | failed | cancelled`); `uq_job_identity` makes each job unique.
* **Claim** is an atomic `UPDATE … WHERE status='queued' OR (running AND stale)`, so duplicate message delivery executes a job once.
* Infra errors (daemon down, image missing) retry with bounded exponential backoff (`EXEC_JOB_MAX_RETRIES`), then the job is
  recorded as `infra_error` and the run becomes INCONCLUSIVE with `EF-RUN-010`.
* **Finalization** is a conditional `UPDATE … WHERE status IN ('queued','running')`; exactly one concurrent finisher wins and writes findings.
* One queued/running runtime run per version (`uq_active_runtime_run`); `POST …/requeue` redispatches lost/stale jobs (the exec worker
  also does this on start); `POST …/cancel` cancels queued jobs. History is preserved: every run, job and finding is kept.

## API

| Endpoint | Auth | |
|---|---|---|
| `POST /api/v1/execution/runs` `{version_id, repeats?}` | operator | create (idempotent) + enqueue |
| `POST /api/v1/execution/runs/{id}/requeue` · `/cancel` | operator | |
| `GET /api/v1/execution/runs` · `/runs/{id}` · `/runs/{id}/jobs` · `/runs/{id}/findings` · `/jobs/{id}` | – | job detail has tests, logs, sandbox |
| `GET /api/v1/execution/runs/{id}/report?download=true` | – | `evalforge.execution-report/1` JSON |
| `GET /api/v1/execution/status` | – | workers, capacity, in-use, limits |

Version payloads gain `runtime_verdict`, `executable`, `execution_block_reason`, `latest_runtime_run_*`; `/rules` gains `runtime_rules`;
`/stats/overview` gains `runtime_verdicts` and `job_outcomes`.

## Running it

```
docker compose --profile build build runtime-py312     # trusted runtime image (once)
docker compose up -d --build                           # backend, worker, exec-worker, docker-proxy, …
# OPERATOR_TOKEN must be set in .env; paste it into the Executions page (stored in the browser only)
python -m tests.fixtures.build_exec_samples            # regenerate samples/exec/*.zip + allowlist (only if fixtures change)
```

Tests: `pytest -q` (unit, FakeRunner workflows on SQLite) · `pytest -m docker` (real containers) · `pytest tests/integration` (PostgreSQL) ·
`EVALFORGE_E2E_URL=http://127.0.0.1:8000 pytest tests/e2e` (live API → exec worker → proxy → containers).
