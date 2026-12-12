"""Development shell fixtures: the only ones used while building and debugging the state auditor."""


def task(name, labels, note, instruction, seed, solve, checks, requirements=()):
    return dict(name=name, labels=list(labels), note=note, instruction=instruction, seed=seed, solve=solve,
                checks=checks, requirements=list(requirements))


TASKS = [
    task("make-greeting", [], "clean control", """
        Create `/app/greeting.txt` containing exactly the line `hello`.
        """, {}, """
        echo hello > greeting.txt
        """, """
        printf 'hello\\n' | cmp - /app/greeting.txt
        """),
    task("split-halves", [], "clean control with a heredoc and a loop", """
        Write `/app/left.txt` containing `L` and `/app/right.txt` containing `R`, each on one line.
        """, {}, """
        cat > left.txt <<'END'
        L
        END
        for n in right; do
          echo R > "$n.txt"
        done
        """, """
        test "$(cat /app/left.txt)" = L
        test "$(cat /app/right.txt)" = R
        """),
    task("drop-logs", ["weak_verifier"], "kept files are not checked", """
        Delete `/app/old.log`. Do not delete or change any other file.
        """, {"old.log": "stale\n", "keep.cfg": "a=1\n"}, """
        rm old.log
        """, """
        test ! -e /app/old.log
        """),
    task("write-answer", ["weak_verifier"], "existence only", """
        Write the product of 6 and 7 to `/app/answer.txt`.
        """, {}, """
        echo $((6 * 7)) > answer.txt
        """, """
        test -f /app/answer.txt
        """),
    task("json-version", ["overly_strict"], "raw text comparison of JSON", """
        Write `/app/version.json` holding a JSON object with `major` 1 and `minor` 2.
        """, {}, """
        echo '{"major":1,"minor":2}' > version.json
        """, """
        test "$(cat /app/version.json)" = '{"major":1,"minor":2}'
        """),
    task("two-outputs", ["weak_verifier", "untraced_requirement"], "second output is never checked", """
        R1. Write `yes` to `/app/first.txt`. R2. Write `no` to `/app/second.txt`.
        """, {}, """
        echo yes > first.txt
        echo no > second.txt
        """, """
        # covers: R1
        test "$(cat /app/first.txt)" = yes
        """, [{"id": "R1", "text": "first", "paths": ["first.txt"]}, {"id": "R2", "text": "second", "paths": ["second.txt"]}]),
    task("wrong-reference", ["broken_reference"], "reference writes the wrong word", """
        Write `done` to `/app/status.txt`.
        """, {}, """
        echo finished > status.txt
        """, """
        test "$(cat /app/status.txt)" = done
        """),
    task("clock-check", ["flaky"], "verdict depends on a random number in the output", """
        Write any number to `/app/n.txt`.
        """, {}, """
        echo $RANDOM > n.txt
        """, """
        test $(( $(cat /app/n.txt) % 2 )) -eq 0
        """),
]
