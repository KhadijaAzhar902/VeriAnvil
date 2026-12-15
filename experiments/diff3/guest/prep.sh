#!/bin/bash
# Runs inside the VM while it has internet: installs tools and builds task images. No task solution is executed here.
# Usage: prep.sh   (expects ~/bundle/{v40,v41}/tasks/<name>)
set -uo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo -E apt-get update -qq
sudo -E apt-get install -y -qq docker.io docker-buildx docker-compose-v2 python3-venv > /tmp/apt.log 2>&1 || { tail -20 /tmp/apt.log; exit 1; }
sudo usermod -aG docker runner
sudo /usr/local/sbin/vm-firewall
python3 -m venv ~/harbor && ~/harbor/bin/pip install -q harbor==0.28.0 || exit 1
for v in v40 v41; do
  for d in ~/bundle/$v/tasks/*/; do
    t=$(basename "$d")
    for part in environment tests; do
      tag="va/$t-$part:$v"
      start=$(date +%s)
      if sudo timeout 1500 docker build -q -t "$tag" "$d$part" > "/tmp/build-$t-$part-$v.log" 2>&1; then r=ok; else r=FAILED; fi
      echo "$tag $r $(( $(date +%s) - start ))s" | tee -a ~/builds.txt
    done
  done
done
sudo docker images --format '{{.Repository}}:{{.Tag}} {{.ID}} {{.Size}}' | grep '^va/' > ~/images.txt
df -h / | tail -1
