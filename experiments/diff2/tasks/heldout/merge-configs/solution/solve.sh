#!/bin/bash
set -e
cd /app
python3 - <<'PY'
import json
merged = {**json.load(open("defaults.json")), **json.load(open("local.json"))}
json.dump(merged, open("merged.json", "w"))
PY
