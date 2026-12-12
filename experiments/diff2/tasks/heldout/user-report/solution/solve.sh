#!/bin/bash
set -e
cd /app
grep ':admin$' users.txt | cut -d: -f1 > admins.txt
grep -c . users.txt > count.txt
