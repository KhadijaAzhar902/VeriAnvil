#!/bin/bash
set -e
cd /app
awk -F, 'NR > 1 { s += $2 } END { print s }' sales.csv > total.txt
