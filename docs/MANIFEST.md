# Benchmark package format (manifest schema v1.0)

A benchmark package is a `.zip` with a `manifest.json` at its root. The machine-readable JSON Schema is served at
`GET /api/v1/schema/manifest` and is generated from the same Pydantic models the QC engine uses.

```json
{
  "schema_version": "1.0",
  "benchmark": {"id": "my-benchmark", "name": "My Benchmark", "version": "1.0.0",
                "description": "", "license": "CC0-1.0", "authors": ["…"]},
  "defaults": {"environment": {"image": "python:3.12.7-slim", "timeout_s": 60, "memory_mb": 256, "cpus": 1, "network": "none"}},
  "tasks": [{
    "id": "fizzbuzz",
    "title": "FizzBuzz list",
    "difficulty": "easy",
    "tags": ["strings"],
    "instructions": "tasks/fizzbuzz/instructions.md",
    "reference_solution": "tasks/fizzbuzz/solution.py",
    "tests": ["tasks/fizzbuzz/tests/test_fizzbuzz.py"],
    "verifier": {"type": "pytest", "timeout_s": 30},
    "rubric": "tasks/fizzbuzz/rubric.json",
    "dependencies": {"python": ["pyyaml==6.0.2"], "files": [], "system": []},
    "environment": {"timeout_s": 60},
    "requirements": [{"id": "R1", "text": "Multiples of 3 map to Fizz"}]
  }]
}
```

## Identity and versioning
- `benchmark.id` (lowercase slug) is the stable identity; `benchmark.version` (semver) names the immutable version.
- Uploading identical bytes again is idempotent (returns the existing version). The same `id@version` with
  different bytes is rejected with **409**: bump the version.
- Each version stores its SHA-256, size, file count, task count and the parsed manifest.

## Required to ingest
`manifest.json` must be valid UTF-8 JSON with `benchmark.id` and `benchmark.version` so the package can be versioned.
Everything else is validated by QC and reported as findings rather than rejecting the upload, so a broken manifest
still yields a full report.

## Fields
| Field | Notes |
|---|---|
| `tasks[].id` | slug, unique (case-insensitive) |
| `tasks[].instructions` | path to the instructions file (required) |
| `tasks[].reference_solution` | path; QC requires it (oracle validation needs it) |
| `tasks[].tests` | paths; required for `pytest` verifiers |
| `tasks[].verifier` | `type`: `pytest` \| `script` \| `exact_match`; non-pytest needs `entrypoint` or `command` |
| `tasks[].rubric` | path to a rubric JSON file (below) |
| `tasks[].dependencies` | `python` (PEP 508, **exact `==` pins required**), `files` (e.g. requirements files in the package), `system` |
| `tasks[].environment` / `defaults.environment` | `image` (pinned tag or digest), `timeout_s`, `memory_mb`, `cpus`, `network` (`none` \| `allowlist`), `network_allowlist` |
| `tasks[].requirements` | `{id, text}`; tests declare coverage with a `# covers: R1, R2` comment |

All paths are package-relative, use `/`, and must not escape the package root.

## Rubric file
```json
{"name": "…", "max_score": 10,
 "criteria": [{"id": "c1", "description": "…", "weight": 0.5, "kind": "automated", "verifier_ref": "tests/test_x.py"},
              {"id": "c2", "description": "…", "weight": 0.5, "kind": "manual"}]}
```
Weights must be finite, positive and sum to 1.0 (±1e-6); ids unique; automated criteria need a `verifier_ref` that exists.

Unknown fields are rejected (`extra: forbid`) so typos are caught. Schema evolution adds a new `schema_version`.

## `tasks[].negative_controls` (Phase 3, optional)

`[{"id": "no-buzz", "path": "tasks/x/controls/no_buzz.py", "description": "...", "expected_failures": ["test_buzz"]}]` — a known-incorrect
variant that **replaces** `reference_solution` during runtime validation. `expected_failures` are substrings of pytest node ids that must
fail for the control to count as rejected for the right reason. Static QC treats the `path` as a referenced file (existence, size, path safety).
