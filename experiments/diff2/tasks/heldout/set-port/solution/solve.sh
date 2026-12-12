#!/bin/bash
set -e
cd /app
sed -i 's/^port=.*/port=8080/' server.ini
