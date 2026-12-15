# Attempt log (infrastructure and reliability)

Every attempt is listed, including interrupted ones. Defect scoring uses the latest complete attempt only.

| time (UTC, 2026-12-15) | task | phase | outcome | cause |
|---|---|---|---|---|
| 10:03-10:14 | session-window-debug | Harbor baseline | complete | |
| 10:14-10:22 | session-window-debug | stress | complete | |
| 10:22-~10:50 | wal-recovery-ordering | Harbor baseline | INTERRUPTED (v40 oracle 0 = 1.0, 834 s; oracle 1 in progress) | QEMU process disappeared on the host; guest disk intact. Infrastructure, not a benchmark defect |
| 14:42-15:32 | wal-recovery-ordering | Harbor baseline (rerun, 3000 s budget) | INCONCLUSIVE, budget exceeded | v41 oracle run takes ~1380 s each, so 8 runs do not fit; v40 pair done |
