printf 'boot ok\nrequest 1\nrequest 2\n' | cmp - /app/app.log.1
test -f /app/app.log
test ! -s /app/app.log
