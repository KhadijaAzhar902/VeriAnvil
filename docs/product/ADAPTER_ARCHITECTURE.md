# Adapter architecture

Date: 2026-12-12. Says what is coupled to Python, what was built for shell tasks, and what is still only a proposal.

## Where Python and pytest are baked in

| Component | Coupled to | Needed? |
|---|---|---|
| `execution/spec.py`, `execution/sandbox.py` | nothing | - |
| `runtime/py312/entry.py`, `evalforge_plugin.py` | pytest: it is the only thing the image can run | Convenient, not necessary |
| `execution/outcomes.py` | pytest exit status and per-test records | Only for pytest verifiers |
| `audit/harbor.py` | one Python solution file, pytest files, no absolute paths | Unnecessary for ingestion |
| `audit/variants.py` | Python syntax tree for every mutant and alternative | Necessary for *code* mutation |
| `audit/engine.py` | probes import the solution as a module | Necessary for behaviour probes |
| `qc/rules/` (structure, deps, verifier) | Python syntax tree | Necessary for those rules |
| `audit/report.py`, `# covers:` tags | nothing | - |

## Stages

| Stage | Responsibility | Python adapter (Experiment 1) | Shell-state adapter (Experiment 2) |
|---|---|---|---|
| Ingestion | directory to task, with blockers | `harbor.load_task` | `state.load` |
| Verifier invocation | run one scenario, return an observation | `Auditor.execute` | `state.execute` + `driver.py` |
| Mutation | what to try, and what a sound verifier should say | `variants.*` | `step_scenarios`, `state_scenarios` |
| Evidence | enough to run it again | witness source + digest | script + file operations + digest |
| Verdict | observations to findings | `audit_task` | `state.audit` |

**Honest status:** the two adapters share the sandbox, payload packing, outcome classification, tree-hash allow-list and
finding vocabulary. They do *not* share a Python interface; there is no plugin registry, and the Python engine was left
untouched so Experiment 1 stays reproducible. The shell report format is separate and `reproduce` does not read it yet.

## Proposed common shape (not implemented)

```text
Task        id, instruction, requirements, limits, blockers          (format-neutral)
Scenario    id, candidate (files or script), state operations, expectation, confidence
Observation reward, state manifest or test records, error, digest
Adapter     load(dir) -> Task
            execute(Task, Scenario) -> Observation
Strategy    scenarios(Task, reference Observation) -> [Scenario]
Verdict     pure function: [(Scenario, Observation)] -> [Finding]
```

Worth doing only when a third adapter, or a user of both, exists.

## Auditing by state instead of source mutation

The shell-state adapter never parses the solution's language. It:

1. runs nothing (does the verifier pass on an untouched environment?);
2. runs the reference five times (flaky or broken?);
3. re-runs it with one step removed, keeping only runs whose final files differ;
4. damages the final files: delete, empty, append a line, drop the last line, restore a removed file, damage a file the
   instruction says to leave alone;
5. makes changes that should not matter: re-serialise JSON, reorder lines when "any order" is allowed, toggle the final
   newline.

It works for requirements that are visible in files. It does **not** work for:

* processes, services, users, permissions outside `/app`, databases, network effects;
* code deliverables: damaging a source file mostly breaks it, which any verifier that runs it notices. Weak behavioural
  tests still need language-specific mutation, as in the Python adapter;
* valid solutions that reach a different state in a way not listed in step 5;
* requirements the instruction states but the reference solution does not satisfy;
* instruction-versus-verifier mismatches that need reading comprehension.

## Trust boundary

* Only task trees whose hash is committed (`audit/state/trusted_tasks.json`) execute.
* Same container limits as before: no network, non-root, read-only root filesystem, capabilities dropped, `noexec`.
* The one change: a job may ask for extra `tmpfs` mounts from a fixed set (`/app`, `/logs`, `/solution`, `/tests`).
  Anything else is rejected.
* Solution, verifier and driver share one container, so a hostile task could forge the result line. **This adapter must
  not be used on untrusted tasks** as it stands.
* No Dockerfile is built. `environment/seed/` is an VeriAnvil convention, not part of Harbor.

## What running real tasks would take

Estimates for one developer, not measurements.

| Item | Weeks |
|---|---|
| Disposable VM isolation for third-party images, then use each task's own image | 3-5 |
| Pre-install verifier dependencies so verifiers run without network | 1-2 |
| Read the verdict from outside the task's container | 1 |
| Format-aware damage (JSON values, CSV cells) | 1 |
| Language-specific code mutation for produced programs, per language | 2 |
