#!/bin/bash
set -e
cd /app
tr '[:upper:]' '[:lower:]' < names.txt > names.tmp
mv names.tmp names.txt
