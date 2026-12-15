#!/bin/bash
# Resumable batch: for each task run the Harbor baseline, then the stress run.
# A task whose result files already exist is skipped, so the batch can be restarted.
# Usage: batch.sh task1 task2 ...   (progress in ~/out/batch.log)
cd "$HOME" || exit 1
mkdir -p out
log() { echo "$(date -u +%FT%TZ) $*" >> out/batch.log; }
rm -f out/batch.done
for t in "$@"; do
  if [ ! -s out/baseline-$t.done ]; then
    log "baseline $t start"
    timeout 3000 python3 run.py baseline "$t" >> out/batch.out 2>&1
    rc=$?; log "baseline $t exit $rc"; [ $rc = 124 ] && log "INCONCLUSIVE baseline $t budget 3000s exceeded"
    touch out/baseline-$t.done
  fi
  if [ ! -s out/stress-$t.json ]; then
    log "stress $t start"
    timeout 2400 python3 run.py stress "$t" >> out/batch.out 2>&1
    rc=$?; log "stress $t exit $rc"; if [ $rc = 124 ]; then log "INCONCLUSIVE stress $t budget 2400s exceeded"; echo "{\"inconclusive\":\"budget\"}" > out/stress-$t.json; fi
  fi
done
log "batch done"
touch out/batch.done
