#!/bin/bash
set -e
cd /app
sort -u signups.txt > unique.txt
