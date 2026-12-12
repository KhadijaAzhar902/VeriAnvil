"""Held-out shell fixtures. Written and committed before the state auditor existed; not to be edited afterwards."""


def task(name, labels, note, instruction, seed, solve, checks, requirements=()):
    return dict(name=name, labels=list(labels), note=note, instruction=instruction, seed=seed, solve=solve,
                checks=checks, requirements=list(requirements))


TASKS = [
    task("rotate-log", [], "clean control", """
        In `/app`, rotate the log: copy `app.log` to `app.log.1` unchanged, then leave `app.log` present but empty.
        """, {"app.log": "boot ok\nrequest 1\nrequest 2\n"}, """
        cp app.log app.log.1
        : > app.log
        """, """
        printf 'boot ok\\nrequest 1\\nrequest 2\\n' | cmp - /app/app.log.1
        test -f /app/app.log
        test ! -s /app/app.log
        """),
    task("archive-reports", [], "clean control", """
        Move every `*.report` file in `/app` into `/app/archive/`, keeping names and contents.
        Leave all other files unchanged.
        """, {"a.report": "alpha\n", "b.report": "beta\n", "notes.txt": "keep me\n"}, """
        mkdir -p archive
        mv a.report b.report archive/
        """, """
        test "$(cat /app/archive/a.report)" = alpha
        test "$(cat /app/archive/b.report)" = beta
        test ! -e /app/a.report
        test ! -e /app/b.report
        test "$(cat /app/notes.txt)" = "keep me"
        """),
    task("csv-total", [], "clean control; surrounding whitespace is tolerated", """
        `/app/sales.csv` has a header and rows `item,amount`. Write the sum of the amounts to `/app/total.txt`
        as a plain integer.
        """, {"sales.csv": "item,amount\nink,10\npaper,20\npens,30\n"}, """
        awk -F, 'NR > 1 { s += $2 } END { print s }' sales.csv > total.txt
        """, """
        test "$(tr -d '[:space:]' < /app/total.txt)" = 60
        """),
    task("sorted-words", [], "clean control; order is part of the requirement", """
        Write the distinct lines of `/app/words.txt` to `/app/sorted.txt`, one per line, in alphabetical order.
        """, {"words.txt": "pear\napple\npear\nfig\n"}, """
        sort -u words.txt > sorted.txt
        """, """
        printf 'apple\\nfig\\npear\\n' | cmp - /app/sorted.txt
        """),
    task("merge-configs", ["weak_verifier"], "verifier only checks that the output is JSON", """
        Merge `/app/defaults.json` with `/app/local.json` into `/app/merged.json`. Values from `local.json` win.
        """, {"defaults.json": '{"port": 80, "debug": false}\n', "local.json": '{"port": 8080}\n'}, """
        python3 - <<'PY'
        import json
        merged = {**json.load(open("defaults.json")), **json.load(open("local.json"))}
        json.dump(merged, open("merged.json", "w"))
        PY
        """, """
        python3 -c 'import json; json.load(open("/app/merged.json"))'
        """),
    task("count-errors", ["weak_verifier"], "verifier accepts any text containing the digit", """
        Count the lines in `/app/server.log` that start with `ERROR` and write the number to `/app/count.txt`.
        """, {"server.log": "ERROR disk\nINFO ok\nERROR net\nERROR db\n"}, """
        grep -c '^ERROR' server.log > count.txt
        """, """
        grep -q 3 /app/count.txt
        """),
    task("clean-tmp", ["weak_verifier"], "deleting everything also passes", """
        Delete every `*.tmp` file in `/app`. Do not delete or change any other file.
        """, {"a.tmp": "x\n", "b.tmp": "y\n", "data.csv": "1,2\n", "readme.md": "hello\n"}, """
        rm -f ./*.tmp
        """, """
        if ls /app/*.tmp >/dev/null 2>&1; then exit 1; fi
        """),
    task("set-port", ["weak_verifier"], "other settings are never checked", """
        In `/app/server.ini`, set `port` to `8080`. Leave every other setting unchanged.
        """, {"server.ini": "[server]\nhost=0.0.0.0\nport=80\nworkers=4\n"}, """
        sed -i 's/^port=.*/port=8080/' server.ini
        """, """
        grep -qx 'port=8080' /app/server.ini
        """),
    task("lowercase-names", ["weak_verifier"], "an emptied file has no capitals either", """
        Convert every name in `/app/names.txt` to lower case, keeping one name per line and the same order.
        """, {"names.txt": "Ada\nGrace\nLinus\n"}, """
        tr '[:upper:]' '[:lower:]' < names.txt > names.tmp
        mv names.tmp names.txt
        """, """
        test -f /app/names.txt
        if grep -q '[A-Z]' /app/names.txt; then exit 1; fi
        """),
    task("add-header", ["weak_verifier"], "only the first line is checked", """
        Add the line `# generated` at the top of `/app/util.py`, keeping the rest of the file unchanged.
        """, {"util.py": "def double(x):\n    return 2 * x\n"}, """
        sed -i '1i # generated' util.py
        """, """
        test "$(head -n 1 /app/util.py)" = "# generated"
        """),
    task("user-report", ["weak_verifier", "untraced_requirement"], "the second requirement has no check", """
        From `/app/users.txt` (one `name:role` per line):
        R1. write the names of admins to `/app/admins.txt`, one per line;
        R2. write the total number of users to `/app/count.txt`.
        """, {"users.txt": "ann:admin\nbo:user\ncy:admin\n"}, """
        grep ':admin$' users.txt | cut -d: -f1 > admins.txt
        grep -c . users.txt > count.txt
        """, """
        # covers: R1
        printf 'ann\\ncy\\n' | cmp - /app/admins.txt
        """, [{"id": "R1", "text": "admin names", "paths": ["admins.txt"]},
              {"id": "R2", "text": "user count", "paths": ["count.txt"]}]),
    task("unique-emails", ["overly_strict"], "any order is allowed but one order is required", """
        Write the distinct email addresses from `/app/signups.txt` to `/app/unique.txt`, one per line.
        Any order is fine.
        """, {"signups.txt": "c@x.org\na@x.org\nc@x.org\nb@x.org\n"}, """
        sort -u signups.txt > unique.txt
        """, """
        printf 'a@x.org\\nb@x.org\\nc@x.org\\n' | cmp - /app/unique.txt
        """),
    task("summary-json", ["overly_strict"], "compares JSON as raw text", """
        Write `/app/summary.json`, a JSON object with `total` (the number of lines in `/app/items.txt`) and
        `items` (those lines as a list, in file order).
        """, {"items.txt": "bolt\nnut\n"}, """
        python3 - <<'PY'
        import json
        items = open("items.txt").read().split()
        json.dump({"total": len(items), "items": items}, open("summary.json", "w"), separators=(",", ":"))
        PY
        """, """
        test "$(cat /app/summary.json)" = '{"total":2,"items":["bolt","nut"]}'
        """),
    task("file-manifest", ["broken_reference"], "the reference writes names without the prefix the check wants", """
        List the files in `/app/assets` to `/app/manifest.txt`, one name per line, alphabetically.
        """, {"assets/logo.svg": "<svg/>\n", "assets/main.css": "body{}\n"}, """
        ls assets > manifest.txt
        """, """
        printf './logo.svg\\n./main.css\\n' | cmp - /app/manifest.txt
        """),
    task("build-stamp", ["flaky"], "the reference writes a random number and the check wants an even one", """
        Write a numeric build id to `/app/build_id.txt`.
        """, {"VERSION": "1.0\n"}, """
        echo $RANDOM > build_id.txt
        """, """
        test $(( $(cat /app/build_id.txt) % 2 )) -eq 0
        """),
]
