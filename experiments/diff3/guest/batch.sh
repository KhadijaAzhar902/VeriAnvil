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
    python3 run.py baseline "$t" >> out/batch.out 2>&1
    log "baseline $t exit $?"
    touch out/baseline-$t.done
  fi
  if [ ! -s out/stress-$t.json ]; then
    log "stress $t start"
    python3 run.py stress "$t" >> out/batch.out 2>&1
    log "stress $t exit $?"
  fi
done
log "batch done"
touch out/batch.done
