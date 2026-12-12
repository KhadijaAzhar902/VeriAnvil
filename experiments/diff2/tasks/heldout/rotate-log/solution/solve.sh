#!/bin/bash
set -e
cd /app
cp app.log app.log.1
: > app.log
