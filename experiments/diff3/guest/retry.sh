#!/bin/bash
# Waits for prep.sh, then retries any image that did not build (network failures happen), then lists what exists.
while pgrep -f 'bash prep\.sh' >/dev/null; do sleep 30; done
for v in v40 v41; do
  for d in ~/bundle/$v/tasks/*/; do
    t=$(basename "$d")
    for part in environment tests; do
      tag="va/$t-$part:$v"
      for attempt in 1 2 3; do
        sudo docker image inspect "$tag" >/dev/null 2>&1 && break
        start=$(date +%s)
        if sudo timeout 2400 docker build -q -t "$tag" "$d$part" > "/tmp/build-$t-$part-$v.log" 2>&1; then r=ok; else r=FAILED; fi
        echo "$tag $r $(( $(date +%s) - start ))s retry-$attempt" >> ~/builds.txt
      done
    done
  done
done
sudo docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' | grep '^va/' > ~/images.txt
touch ~/retry.done
