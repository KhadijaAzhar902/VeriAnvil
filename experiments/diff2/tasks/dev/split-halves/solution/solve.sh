#!/bin/bash
set -e
cd /app
cat > left.txt <<'END'
L
END
for n in right; do
  echo R > "$n.txt"
done
