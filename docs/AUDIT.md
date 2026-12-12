# Verifier audit (prototype)

`python -m app.audit` checks whether a task's verifier is too lenient, too strict or unstable, and keeps the evidence.
It reads Harbor-layout task directories. It is an experiment, not a finished product: see
[product/EXPERIMENT_1.md](product/EXPERIMENT_1.md) for what it did and did not find.

## Commands

Run from `backend/` (needs Docker and the `evalforge/runtime-py312:1` image).

```
python -m app.audit import    TASKS_DIR                  # compatibility check only, runs nothing
python -m app.audit run       TASKS_DIR --out OUT        # writes OUT/report.json and OUT/report.md
python -m app.audit run       TASKS_DIR --out OUT --no-probes
python -m app.audit reproduce OUT/report.json FINDING_ID # re-runs a finding and compares result digests (--tasks-dir if the tasks moved)
```

`run` exits 1 when there is at least one confirmed finding.

## What it does per task

1. Runs the reference solution five times, each with a different `PYTHONHASHSEED`. Different results: `flaky`. A failure: `broken_reference`.
2. Runs do-nothing stubs. If one passes: `weak_verifier`.
3. Runs up to 40 AST mutants of the reference. A mutant that passes the tests **and** behaves differently from the reference on the probe inputs is a confirmed `weak_verifier`. Without probe inputs the finding is only heuristic, because the mutant may be equivalent.
4. Runs mechanical alternative solutions (renamed private helpers, different exception message, different result order, float within tolerance). If one is rejected: `overly_strict`. The last two rely on a phrase in the instruction, so they are heuristic.
5. Flags requirement ids with no `# covers:` annotation (heuristic).

## Supported input

* `solution/solve.sh` that writes one Python file to `/app/`, by `cp` of a sibling file or a quoted heredoc.
* pytest files under `tests/` that import the module by name (no absolute `/app` or `/tests` paths).
* Optional `audit.json` sidecar: `{"probes": [[args...]], "requirements": [{"id", "text"}]}`. Probes are inputs to the first public function and must be valid under the instruction.

Anything else is reported as not audited. Task Dockerfiles are never built.

## Execution safety

Nothing from a task runs on the host. Candidates run in the same locked-down containers as oracle validation
([EXECUTION.md](EXECUTION.md)), and only for task trees whose hash is listed in `backend/app/audit/trusted_tasks.json`.
Editing any file in a task revokes that trust. There is no flag to run unlisted tasks, so today this audits only the
bundled synthetic corpus. Containers are not a sufficient boundary for hostile code.

## Known gaps

* Under-specification (tests require something the instruction never says) is not detected.
* No check with the solution removed entirely (Harbor's `nop`), so a test that silently skips on `ImportError` is missed.
* Alternative solutions that need a different algorithm are not generated.
* Python only; no environment or dependency linting (use `harbor lint` for that).

## Shell tasks (experimental)

`python -m app.audit.state TASKS_DIR --out report.json`, run from `backend/`, judges a shell-task verifier by the file
states it accepts. It runs only the synthetic fixtures in `app/audit/state/trusted_tasks.json` and is not safe for
untrusted tasks. Scope and limits: [ADAPTER_ARCHITECTURE.md](product/ADAPTER_ARCHITECTURE.md).
