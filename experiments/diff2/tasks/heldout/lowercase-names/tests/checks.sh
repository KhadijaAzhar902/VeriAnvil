test -f /app/names.txt
if grep -q '[A-Z]' /app/names.txt; then exit 1; fi
