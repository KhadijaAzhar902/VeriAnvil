# Attempt log (infrastructure and reliability)

Every attempt is listed, including interrupted ones. Defect scoring uses the latest complete attempt only.

| time (UTC, 2026-12-15) | task | phase | outcome | cause |
|---|---|---|---|---|
| 10:03-10:14 | session-window-debug | Harbor baseline | complete | |
| 10:14-10:22 | session-window-debug | stress | complete | |
| 10:22-~10:50 | wal-recovery-ordering | Harbor baseline | INTERRUPTED (v40 oracle 0 = 1.0, 834 s; oracle 1 in progress) | QEMU process disappeared on the host; guest disk intact. Infrastructure, not a benchmark defect |
| 14:42-15:32 | wal-recovery-ordering | Harbor baseline (rerun, 3000 s budget) | INCONCLUSIVE, budget exceeded | v41 oracle run takes ~1380 s each, so 8 runs do not fit; v40 pair done |
| 15:32-16:23 | wal-recovery-ordering | stress | recorded inconclusive marker (budget) | follows the baseline overrun |
| 16:23 | music-harmony | baseline + stress | complete but INCONCLUSIVE | oracle solve.sh needs network (pip); sealed mode |
| 16:23-17:05 | photonic-waveguide-routing | baseline + stress | complete but INCONCLUSIVE for v4.1 | VM CPU lacks x86-64-v2 (numpy); 4 Harbor errors |
| 17:05-17:26 | production-planning | baseline + stress | complete | |

Note: the QEMU process death between 10:22 and 14:42 left partial wal rows in baseline.json; score.py keeps the latest row per run key.

## Experiment 3B probe runs (2026-12-15, evening)

| task | phase | outcome | cause |
|---|---|---|---|
| session-window-debug | P-S3 (text probe) | complete | |
| cargo / session-window | P-C1..P-C4, P-S1, P-S2 first run | 5 complete; P-C1 INVALID (tool bug: `from __future__` must come first) | probe construction error, not a verifier result; kept in probes-attempt1.* |
| cargo | P-C1 rerun | complete | |
| wal-recovery-ordering | P-W1 | complete (4.0 judge 780 s, 2400 s budget) | |
Sealed isolation re-checked before the probes: 10 of 10 blocked (isolation-sealed-3.txt). The repo was found public and made private before pushing; see EXPERIMENT_3B.md.
