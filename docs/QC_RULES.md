# QC rules and verdict policy

> Generated from the rule registry by `python -m app.qc.docgen`. Do not edit by hand (a test enforces this).

Ruleset version: `qc-1.33f3512d` · verdict policy: `verdict-1`

## Confirmed vs heuristic

| Confidence | Meaning | Severity ceiling |
|---|---|---|
| **confirmed** | An objectively present condition (a file is missing, weights do not sum to 1, a manifest field has the wrong type, a policy such as exact pinning is violated). | critical |
| **heuristic** | A static pattern that usually, but not always, indicates a problem (e.g. a possible lookup-table solution). Needs human judgement; may be a false positive. | **high** (never critical) |

## Verdict policy (`verdict-1`)

```
NO-GO   any confirmed finding with severity critical or high
REVIEW  otherwise, if any confirmed medium finding, any heuristic finding with severity medium or high,
        or the analysis was incomplete (a rule crashed, or a file was too large to analyse)
GO      otherwise
```

The verdict is a pure function of the findings, so the same package and ruleset always give the same verdict.
**GO does not mean the benchmark is correct.** QC is static: nothing is executed, so it cannot show that tasks are
solvable, tests are meaningful or the reference solution is right. Oracle validation (Phase 3) addresses that.
Heuristic findings alone can never produce NO-GO.

Every finding carries: stable rule id, severity, category, confidence, message, affected file (and task), structured
evidence, recommended remediation and a stable fingerprint (same condition => same fingerprint across runs/versions).

## Rule catalogue (53 rules)

| Rule | Title | Category | Severity | Confidence |
|---|---|---|---|---|
| `EF-CFG-001` | Container image is not pinned | configuration | medium | confirmed |
| `EF-CFG-002` | No execution image configured | configuration | high | confirmed |
| `EF-CFG-003` | Network configuration is inconsistent | configuration | medium | confirmed |
| `EF-CFG-004` | Verifier timeout exceeds task timeout | configuration | medium | confirmed |
| `EF-CFG-005` | Unusually large resource request | configuration | low | heuristic |
| `EF-CON-001` | Instructions and image disagree on the Python version | consistency | medium | heuristic |
| `EF-CON-002` | Instructions promise more time than the harness allows | consistency | medium | heuristic |
| `EF-COV-001` | Requirement not traced to any test | coverage | medium | heuristic |
| `EF-COV-002` | Test annotation references an unknown requirement | coverage | medium | confirmed |
| `EF-DEP-001` | Python dependency is not exactly pinned | dependency | medium | confirmed |
| `EF-DEP-002` | Conflicting pins for the same package | dependency | high | confirmed |
| `EF-DEP-003` | Imported package is not a declared dependency | dependency | medium | heuristic |
| `EF-DEP-004` | Unparseable dependency specifier | dependency | high | confirmed |
| `EF-ENG-001` | QC rule crashed | engine | medium | confirmed |
| `EF-ENG-002` | File too large to analyse | engine | medium | confirmed |
| `EF-MAN-001` | Manifest declares no tasks | manifest | critical | confirmed |
| `EF-MAN-002` | Duplicate task identifiers | manifest | high | confirmed |
| `EF-PKG-001` | Manifest is not a JSON object | manifest | critical | confirmed |
| `EF-PKG-002` | Manifest schema violation | manifest | high | confirmed |
| `EF-PKG-003` | Unsupported manifest schema_version | manifest | critical | confirmed |
| `EF-PKG-004` | Referenced file is empty | completeness | high | confirmed |
| `EF-PKG-005` | Referenced text file is not valid UTF-8 | structure | medium | confirmed |
| `EF-PKG-006` | Packaging hygiene: files that should not ship | structure | medium | confirmed |
| `EF-PKG-007` | Opaque binary or nested archive | security | medium | heuristic |
| `EF-PKG-009` | Python syntax error | structure | high | confirmed |
| `EF-REF-001` | Referenced file does not exist | reference | high | confirmed |
| `EF-REF-002` | Unsafe reference path | reference | high | confirmed |
| `EF-REF-003` | Files not referenced by any task | reference | info | heuristic |
| `EF-RUB-001` | Rubric is not valid JSON | rubric | high | confirmed |
| `EF-RUB-002` | Rubric schema violation | rubric | high | confirmed |
| `EF-RUB-003` | Rubric weights do not sum to 1 | rubric | high | confirmed |
| `EF-RUB-004` | Non-positive or non-finite criterion weight | rubric | high | confirmed |
| `EF-RUB-005` | Duplicate criterion ids | rubric | medium | confirmed |
| `EF-RUB-006` | Rubric has no criteria | rubric | high | confirmed |
| `EF-RUB-007` | Rubric verifier_ref points to a missing file | rubric | high | confirmed |
| `EF-RUB-008` | Automated criterion has no verifier_ref | rubric | medium | confirmed |
| `EF-SEC-001` | Possible hardcoded secret | security | high | heuristic |
| `EF-SEC-002` | Dangerous construct in package code | security | medium | heuristic |
| `EF-TASK-001` | Task has no reference solution | completeness | high | confirmed |
| `EF-TASK-002` | Task has no tests | completeness | high | confirmed |
| `EF-TASK-003` | Task has no executable verifier | completeness | high | confirmed |
| `EF-TASK-004` | Task has no rubric | completeness | medium | confirmed |
| `EF-TASK-005` | Instructions look incomplete | completeness | medium | heuristic |
| `EF-TASK-006` | No requirements declared | coverage | info | heuristic |
| `EF-VER-001` | Test file contains no assertions or no test functions | verifier | high | heuristic |
| `EF-VER-002` | Tautological assertion | verifier | high | confirmed |
| `EF-VER-003` | Tests are skipped or expected to fail | verifier | medium | confirmed |
| `EF-VER-004` | Exceptions swallowed inside tests | verifier | medium | heuristic |
| `EF-VER-005` | Reference solution may hardcode expected outputs | verifier | high | heuristic |
| `EF-VER-006` | Verifier can succeed unconditionally | verifier | high | heuristic |
| `EF-VER-007` | Verifier accesses network or environment | verifier | medium | heuristic |
| `EF-VER-008` | Reference solution leaks into instructions | verifier | high | heuristic |
| `EF-VER-009` | Thin test suite | verifier | low | heuristic |

## Details

### `EF-CFG-001` — Container image is not pinned

Policy: images need an explicit non-`latest` tag or a digest so runs are reproducible.

**Remediation:** Use e.g. `python:3.12.7-slim` or `image@sha256:<digest>`.

### `EF-CFG-002` — No execution image configured

Neither the task nor `defaults.environment` names an image, so the task cannot be executed.

**Remediation:** Set environment.image on the task or in defaults.

### `EF-CFG-003` — Network configuration is inconsistent

`network: allowlist` needs hosts; hosts with `network: none` are contradictory. Default is no network.

**Remediation:** Align network mode and network_allowlist.

### `EF-CFG-004` — Verifier timeout exceeds task timeout

The verifier can never use more time than the task's overall timeout.

**Remediation:** Lower verifier.timeout_s or raise environment.timeout_s.

### `EF-CFG-005` — Unusually large resource request

Timeouts above 30 minutes or memory above 8 GiB are unusual for a benchmark task.

**Remediation:** Confirm the request is intentional.

### `EF-CON-001` — Instructions and image disagree on the Python version

Instructions mention a Python minor version that differs from the one in the configured image tag.

**Remediation:** Align the instructions with the image (or the image with the instructions).

### `EF-CON-002` — Instructions promise more time than the harness allows

Instructions state a time limit larger than the configured task timeout; the run would be killed first.

**Remediation:** Make the stated limit consistent with environment.timeout_s.

### `EF-COV-001` — Requirement not traced to any test

No test file carries a `# covers: <id>` annotation for this requirement.

**Remediation:** Add a test for the requirement and annotate it, or remove the requirement if it is not verifiable.

### `EF-COV-002` — Test annotation references an unknown requirement

A `# covers:` annotation names a requirement id the task does not declare.

**Remediation:** Fix the id or declare the requirement.

### `EF-DEP-001` — Python dependency is not exactly pinned

Policy: Python dependencies must be pinned with '==' so benchmark results are reproducible.

**Remediation:** Pin the dependency to an exact version, e.g. `requests==2.32.3`.

### `EF-DEP-002` — Conflicting pins for the same package

The same package is pinned to different versions across the manifest and dependency files.

**Remediation:** Keep exactly one pin per package.

### `EF-DEP-003` — Imported package is not a declared dependency

Static import analysis found a third-party module that is neither in the standard library, part of the package, nor declared in dependencies. The task may fail at runtime (no network in sandbox).

**Remediation:** Declare the package (pinned) in dependencies.python or a dependency file.

### `EF-DEP-004` — Unparseable dependency specifier

A dependency line does not match the PEP 508 name/operator/version form.

**Remediation:** Correct the specifier, e.g. `numpy==1.26.4`.

### `EF-ENG-001` — QC rule crashed

A rule raised an unexpected exception; its results are missing, so the analysis is incomplete.

**Remediation:** Report the rule id and package to the VeriAnvil maintainers; the verdict is held at REVIEW.

### `EF-ENG-002` — File too large to analyse

Files above 1 MiB are not read by static rules, so they are unanalysed.

**Remediation:** Split or shrink the file, or review it manually.

### `EF-MAN-001` — Manifest declares no tasks

A benchmark must contain at least one task.

**Remediation:** Add at least one task to manifest.tasks.

### `EF-MAN-002` — Duplicate task identifiers

Task ids must be unique (case-insensitively) within a benchmark.

**Remediation:** Give every task a unique id.

### `EF-PKG-001` — Manifest is not a JSON object

manifest.json must contain a JSON object at its root.

**Remediation:** Make manifest.json a JSON object following the v1.0 schema (GET /api/v1/schema/manifest).

### `EF-PKG-002` — Manifest schema violation

A field of manifest.json violates the v1.0 schema (wrong type, bad pattern, unknown field, missing field).

**Remediation:** Fix the field named in the evidence so the manifest validates against the published JSON Schema.

### `EF-PKG-003` — Unsupported manifest schema_version

schema_version must be one of the supported versions (currently 1.0).

**Remediation:** Set schema_version to "1.0".

### `EF-PKG-004` — Referenced file is empty

A file declared by a task exists but has no content.

**Remediation:** Provide the real content for the file or remove the reference.

### `EF-PKG-005` — Referenced text file is not valid UTF-8

Instructions, code, rubrics and dependency files must be UTF-8 text.

**Remediation:** Re-encode the file as UTF-8.

### `EF-PKG-006` — Packaging hygiene: files that should not ship

Environment files, VCS metadata, key material and build caches must not be shipped inside a benchmark package.

**Remediation:** Remove the file from the archive (and rotate any credential it may have contained).

### `EF-PKG-007` — Opaque binary or nested archive

Executables and nested archives cannot be statically reviewed by QC.

**Remediation:** Ship source files instead, or justify and review the binary manually before execution.

### `EF-PKG-009` — Python syntax error

A declared Python file does not parse (CPython 3.12 grammar), so it cannot run.

**Remediation:** Fix the syntax error.

### `EF-REF-001` — Referenced file does not exist

A path declared in the manifest is not present in the archive.

**Remediation:** Add the file at the declared path or correct the path (paths are case-sensitive and relative to the package root).

### `EF-REF-002` — Unsafe reference path

Manifest paths must be relative, use '/' and stay inside the package root.

**Remediation:** Use a package-relative path without '..', drive letters or backslashes.

### `EF-REF-003` — Files not referenced by any task

Files that no task declares (directly, via rubric verifier_ref, or via local imports). May be dead weight or a forgotten reference.

**Remediation:** Reference the files from the manifest or remove them.

### `EF-RUB-001` — Rubric is not valid JSON

Rubric files must be UTF-8 JSON.

**Remediation:** Fix the JSON syntax of the rubric file.

### `EF-RUB-002` — Rubric schema violation

Rubric must be {name, max_score?, criteria:[{id, description, weight, kind?, verifier_ref?}]} with no unknown fields.

**Remediation:** Fix the rubric structure; see docs/MANIFEST.md.

### `EF-RUB-003` — Rubric weights do not sum to 1

Criterion weights are fractions of the total score and must sum to 1.0 (tolerance 1e-6).

**Remediation:** Rescale the weights so they sum to exactly 1.0.

### `EF-RUB-004` — Non-positive or non-finite criterion weight

Weights must be finite and > 0; negative weights let failures raise the score.

**Remediation:** Use positive weights, or remove the criterion.

### `EF-RUB-005` — Duplicate criterion ids

Criterion ids identify scores in reports and must be unique.

**Remediation:** Rename duplicate criterion ids.

### `EF-RUB-006` — Rubric has no criteria

An empty rubric cannot score anything.

**Remediation:** Add criteria.

### `EF-RUB-007` — Rubric verifier_ref points to a missing file

An automated criterion references a verifier file that is not in the package.

**Remediation:** Point verifier_ref at an existing package file.

### `EF-RUB-008` — Automated criterion has no verifier_ref

kind=automated criteria must say which package file scores them.

**Remediation:** Add verifier_ref, or set kind to 'manual'.

### `EF-SEC-001` — Possible hardcoded secret

Pattern match for credentials/keys. Values are masked in evidence. Placeholder-looking values are ignored.

**Remediation:** Remove the secret from the package and rotate it if it was real.

### `EF-SEC-002` — Dangerous construct in package code

Static pattern match for code that can escape or abuse a sandbox. The code was NOT executed; execution in Phase 3 happens in an isolated, network-less, resource-limited container.

**Remediation:** Remove the construct or justify it in review; the sandbox must still treat the file as hostile.

### `EF-TASK-001` — Task has no reference solution

Every task needs a reference solution so oracle validation can prove the task is solvable.

**Remediation:** Add `reference_solution` pointing to a file in the package.

### `EF-TASK-002` — Task has no tests

pytest-type verification needs at least one test file.

**Remediation:** Add test files to `tests`, or use a script/exact_match verifier with an entrypoint.

### `EF-TASK-003` — Task has no executable verifier

The platform must know how to decide pass/fail: a `verifier` block (script/exact_match need an entrypoint or command).

**Remediation:** Add a `verifier` with `type` and, for non-pytest types, an `entrypoint` or `command`.

### `EF-TASK-004` — Task has no rubric

Without a rubric the scoring criteria are undefined.

**Remediation:** Add a rubric JSON file and reference it as `rubric`.

### `EF-TASK-005` — Instructions look incomplete

Instructions that are very short or contain placeholder markers are probably unfinished.

**Remediation:** Write complete, unambiguous instructions that state inputs, outputs and constraints.

### `EF-TASK-006` — No requirements declared

Without `requirements` entries, test-to-requirement coverage cannot be assessed.

**Remediation:** List requirements (id + text) and annotate tests with `# covers: <id>`.

### `EF-VER-001` — Test file contains no assertions or no test functions

A declared test file with no assertion-like constructs (assert, assert* calls, pytest.raises, pytest.fail) or no `test*` functions cannot fail meaningfully; the verifier would pass vacuously or collect nothing.

**Remediation:** Add assertions that check the task's observable behaviour.

### `EF-VER-002` — Tautological assertion

An assertion that is always true (e.g. `assert True`, `assert x == x`) can never fail.

**Remediation:** Replace it with an assertion on the solution's actual output.

### `EF-VER-003` — Tests are skipped or expected to fail

skip/xfail markers and skip calls disable tests so they cannot fail.

**Remediation:** Remove the marker or delete the test.

### `EF-VER-004` — Exceptions swallowed inside tests

A broad `except` whose body does nothing inside a test turns failures into passes.

**Remediation:** Let the exception propagate or assert on it with pytest.raises.

### `EF-VER-005` — Reference solution may hardcode expected outputs

The reference solution embeds a literal collection that equals an expected value asserted by the tests, or contains a function that ignores its arguments and returns a literal. Such solutions pass without implementing the task, which signals the verifier can be reward-hacked the same way.

**Remediation:** Make the tests exercise varied/held-out inputs so that a lookup table cannot pass.

### `EF-VER-006` — Verifier can succeed unconditionally

The verifier command/script contains constructs that force a zero exit status (`|| true`, `exit 0`, `set +e`, bare `true`), or a Python verifier calls sys.exit(0) with no assertions.

**Remediation:** Propagate the real test exit status.

### `EF-VER-007` — Verifier accesses network or environment

Tests that import network libraries or read environment variables are non-hermetic and can be influenced by (or leak to) the solution under test.

**Remediation:** Make tests hermetic: no network, no host environment dependence.

### `EF-VER-008` — Reference solution leaks into instructions

Three or more substantial lines of the reference solution appear verbatim in the instructions, handing the answer to the model.

**Remediation:** Describe behaviour, not implementation; remove solution code from the instructions.

### `EF-VER-009` — Thin test suite

Fewer than 2 test functions or fewer than 3 assertions in total gives little protection against partial or lucky solutions.

**Remediation:** Add tests for edge cases and varied inputs.

## Runtime validation rules (14 rules, Phase 3)

Produced by sandboxed oracle validation, separate from the static ruleset above (the static ruleset version is unaffected).
The runtime verdict is **PASS / FAIL / INCONCLUSIVE** and is stored beside, never merged into, the static GO / REVIEW / NO-GO verdict.

```
per task   FAIL          oracle fails / times out / is OOM-killed / verifier errors / no tests; flaky oracle or control;
                         a negative control passes (weak verifier)
           INCONCLUSIVE  preflight or environment failure, unsupported config, or no valid rejected negative control
           PASS          oracle passes consistently across repeats AND at least one valid negative control is rejected
                         (for the expected reason), with no flakiness, environment failures or accepted controls
run        FAIL if any task FAIL; else INCONCLUSIVE if any task INCONCLUSIVE (or no tasks); else PASS
```

PASS shows that the reference solution and its verifier agree and that known-incorrect solutions are rejected. It is not a proof of correctness.
An environment failure is never counted as a successful negative control.

| Rule | Title | Category | Severity |
|---|---|---|---|
| `EF-RUN-001` | Reference solution fails its tests | runtime | critical |
| `EF-RUN-002` | Oracle run timed out | runtime | high |
| `EF-RUN-003` | Oracle run exceeded memory limit | runtime | high |
| `EF-RUN-004` | Verifier error | runtime | high |
| `EF-RUN-005` | Flaky / non-deterministic result | runtime | high |
| `EF-RUN-006` | Negative control accepted (weak verifier) | runtime | critical |
| `EF-RUN-007` | Invalid negative control | runtime | medium |
| `EF-RUN-008` | Negative control failed for an unexpected reason | runtime | medium |
| `EF-RUN-009` | No negative controls declared | runtime | low |
| `EF-RUN-010` | Environment or infrastructure failure | infrastructure | medium |
| `EF-RUN-011` | Unsupported runtime configuration | infrastructure | medium |
| `EF-RUN-012` | Oracle tests partially skipped | runtime | low |
| `EF-RUN-013` | No tests executed | runtime | high |
| `EF-RUN-014` | Negative control identical to oracle | runtime | high |

### Runtime rule details

#### `EF-RUN-001` — Reference solution fails its tests

The oracle run executed the tests against the reference solution and at least one failed.

**Remediation:** Fix the reference solution or the incorrect test.

#### `EF-RUN-002` — Oracle run timed out

The oracle exceeded the task timeout.

**Remediation:** Make the solution/tests faster or raise the declared timeout within the platform maximum.

#### `EF-RUN-003` — Oracle run exceeded memory limit

The oracle was OOM-killed.

**Remediation:** Reduce memory use or declare a larger limit within the platform maximum.

#### `EF-RUN-004` — Verifier error

Test collection or a fixture/import failed with the reference solution, so no verdict about behaviour is possible.

**Remediation:** Fix the import/collection error in the tests.

#### `EF-RUN-005` — Flaky / non-deterministic result

Repeated runs produced different results.

**Remediation:** Remove time, randomness, ordering or environment dependence from the tests.

#### `EF-RUN-006` — Negative control accepted (weak verifier)

A known-incorrect solution passed every test.

**Remediation:** Add tests that detect the defect in the control.

#### `EF-RUN-007` — Invalid negative control

The control failed by timeout, crash, or verifier error instead of by wrong behaviour.

**Remediation:** Make the control a syntactically valid, terminating but incorrect solution.

#### `EF-RUN-008` — Negative control failed for an unexpected reason

The control failed, but none of its declared expected_failures tests failed.

**Remediation:** Align expected_failures with the tests that should catch the defect.

#### `EF-RUN-009` — No negative controls declared

Verifier strength cannot be measured without incorrect solutions.

**Remediation:** Declare negative_controls in the manifest.

#### `EF-RUN-010` — Environment or infrastructure failure

The sandbox could not produce a package-attributable result (daemon, image, harness, or killed).

**Remediation:** Check execution infrastructure and re-run; this is not a verdict on the package.

#### `EF-RUN-011` — Unsupported runtime configuration

Declared image, dependencies or limits cannot be satisfied by the trusted offline runtime.

**Remediation:** Use a supported python:3.12 image, preinstalled pinned dependencies and limits within platform maximums.

#### `EF-RUN-012` — Oracle tests partially skipped

Some tests were skipped on the oracle run and verified nothing.

**Remediation:** Remove skips or make them conditional on nothing.

#### `EF-RUN-013` — No tests executed

Test execution ran but no tests were collected.

**Remediation:** Check the declared test paths and test function names.

#### `EF-RUN-014` — Negative control identical to oracle

The control produced exactly the oracle's results, so it does not exercise the verifier.

**Remediation:** Provide a control that differs in behaviour.
