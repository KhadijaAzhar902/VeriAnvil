#!/bin/bash
set -e
cd /app
python3 - <<'PY'
import json
items = open("items.txt").read().split()
json.dump({"total": len(items), "items": items}, open("summary.json", "w"), separators=(",", ":"))
PY
