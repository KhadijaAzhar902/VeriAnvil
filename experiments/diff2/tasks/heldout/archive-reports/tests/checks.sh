test "$(cat /app/archive/a.report)" = alpha
test "$(cat /app/archive/b.report)" = beta
test ! -e /app/a.report
test ! -e /app/b.report
test "$(cat /app/notes.txt)" = "keep me"
