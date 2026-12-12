#!/bin/bash
set -e
cd /app
sed -i '1i # generated' util.py
