# Closure of the Harbor verifier-audit research (milestone 2)

Status: **closed**. Decision: STOP the standalone-product thesis (option D), accepted 2026-12-15. No further experiments or features are planned under this milestone.

## What was and was not shown

| | Count | Notes |
|---|---|---|
| Known-defect reproductions | 8 | Distinct 4.0 verifier gaps, each already repaired by the maintainers in Terminal-Bench 4.1. Reproduced with probes designed **after** reading the change logs. This is recall of known fixes. |
| New defect discoveries (independently confirmed, missed by the Harbor oracle plus nop baseline) | **0** | Bar was five. Not lowered. |
| Generic mutation survivors that were real defects | 0 of 12 | 6 harmless, 3 equivalent, 3 inconclusive (weak leads). |
| Task pairs run end to end | 3 of 6 | The other 3 were inconclusive for infrastructure reasons (time budget, sealed network, VM CPU model), recorded as such and not as benchmark defects. |

Do not cite the eight reproductions as discoveries. They show the probe style works when pointed at a known change; they do not show it finds anything new.

## Evidence (preserved, do not delete)

- Repo: `experiments/diff3/` (scripts, `results/` raw JSON and logs, `attempts.md` listing every interrupted or failed attempt) and `docs/product/EXPERIMENT_3.md`, `EXPERIMENT_3B.md`, `EXECUTION_SECURITY.md`, `BENCHMARK_COMPATIBILITY.md`, `PRIORITIZED_ROADMAP.md`.
- Outside the repo: `D:\verianvil-vm` (disk image, built task images, bundle of v4.0.0 and v4.1.0 task copies, QEMU build). The VM is shut down. Keep the folder until you decide otherwise; it holds a one-off SSH key used only for the VM and is not in Git.

## Reusable components

| Component | Where | Reuse |
|---|---|---|
| Disposable-VM executor with a prep phase (firewalled, internet) and a sealed phase (no network at all, enforced by the hypervisor), plus isolation probes | `experiments/diff3/vm.py`, `guest/isolation.sh`, `docs/product/EXECUTION_SECURITY.md` | Running any third-party benchmark task safely on a Windows laptop without admin install |
| Harbor oracle and nop baseline runner with pre-built images (no builds while sealed) | `guest/run.py baseline` | Baselines for Harbor-layout tasks |
| Two-verifier judge (same candidate, two verifier versions, fresh offline container per run) | `guest/run.py` `judge`, `collect` | Independent adjudication using a maintainers' repair as the judge |
| Resumable batch with per-task time budgets and an attempt log | `guest/batch.sh`, `fetch.py`, `results/attempts.md` | Long runs that survive interruptions; infrastructure failures stay separate from findings |
| Scoring with explicit rules written before results | `score.py` | Per-task flags, witnesses, inconclusives |
| The eight probes and the survivor dump | `guest/probes.py`, `guest/probe_text.py`, `guest/dump_survivors.py` | Regression probes for these tasks; templates for the families below |
| Probe families identified | `EXPERIMENT_3B.md` section 6 | Verifier read-set versus stated fields; hard-coded or input-ignoring output; policy-scan scope (substring or name-suffix exemptions) |
| Earlier engines (pytest and shell-state auditors, QC engine, UI) | `backend/app/audit/`, `backend/app/audit/state/`, backend and frontend | Unchanged; documented limits in `docs/AUDIT.md` |

## Known limitations

- Author-designed probes and a single reviewer; no independent adjudication; hindsight from the change logs.
- Sample of six task pairs, three usable; one Terminal-Bench release pair only.
- Rejection reasons for the probes were not attributed to individual tests (reward only).
- Infrastructure blockers left unfixed on purpose: VM CPU model lacks x86-64-v2 (photonic 4.1), solve-time `pip install` fails sealed (music-harmony), v4.1 wal verifier needs 20+ minutes per run.
- The prep-phase firewall is enforced inside the guest; a build-container escape could remove it. Suitable for reviewed public tasks only.
- The GitHub repo was public for a period before 2026-12-15 and is now private. History was checked for credentials and none were found, but commits that were public should be treated as having been visible.

## Conditions to reopen

Reopen only if **all** hold:
1. You approve a **prospective** study: probes generated from the instruction and verifier text without reading fix history, on tasks outside the six used here (or on a later benchmark release before its fixes are known).
2. A second person adjudicates each finding, using the task requirements and verifier logic.
3. Success is judged against the unchanged bar: at least five independently confirmed **new** defects that the oracle plus nop baseline misses, with a false-alarm rate under 20 percent of adjudicated flags.
4. Any paid service (for example an LLM for requirement matching) is approved first, and the VM blockers above are fixed within a stated time cap.
Otherwise this thesis stays closed.
