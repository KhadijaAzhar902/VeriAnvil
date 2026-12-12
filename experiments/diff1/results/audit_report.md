# Verifier audit: pre-delivery report

Generated 2026-12-12T07:28:31+00:00 | runtime image `evalforge/runtime-py312:1` | probe inputs used

* Tasks: 21; audited: 21; not audited: 0
* Tasks with at least one confirmed defect: 10
* Findings: 13 confirmed, 3 heuristic
* Sandbox jobs: 433

A task with no findings passed these checks only. This is not proof that its verifier is correct.

| Task | Status | Confirmed | Heuristic |
|---|---|---|---|
| caesar | audited | overly_strict |  |
| chunk | audited |  |  |
| clamp | audited | weak_verifier |  |
| common-elements | audited |  | overly_strict |
| discount | audited | weak_verifier | untraced_requirement |
| leap-year | audited | weak_verifier | untraced_requirement |
| max-run | audited |  |  |
| mean | audited | broken_reference |  |
| median | audited | broken_reference |  |
| normalise-name | audited |  |  |
| optional-module | audited |  |  |
| parse-duration | audited |  |  |
| parse-port | audited | overly_strict |  |
| roman | audited |  |  |
| safe-divide | audited | weak_verifier |  |
| slugify | audited |  |  |
| tags | audited | flaky |  |
| top-scorer | audited |  |  |
| unique-any-order | audited |  |  |
| unpinned-env | audited |  |  |
| word-count | audited | weak_verifier |  |

## Findings

### `caesar:overly_strict:1` (confirmed)

a valid alternative solution is rejected (reformatted, docstrings removed, private helpers renamed: ['_shift_char'])

Why the variant is valid: private names and formatting are not part of the instructed interface

`alt-refactor`: reformatted, docstrings removed, private helpers renamed: ['_shift_char'] -> tests_failed

```diff
--- reference
+++ alt-refactor
@@ -1,2 +1,2 @@
-def _shift_char(ch, shift):
+def _shift_char_impl(ch, shift):
     if 'a' <= ch <= 'z':
@@ -6,2 +6,2 @@
 def encrypt(text, shift):
-    return ''.join((_shift_char(c, shift) for c in text))
+    return ''.join((_shift_char_impl(c, shift) for c in text))
```

Reproduce: `python -m app.audit reproduce report.json caesar:overly_strict:1`

### `clamp:weak_verifier:1` (confirmed)

1 do-nothing solution(s) pass every test

`stub-echo`: every public function returns its first argument -> passed

```diff
--- reference
+++ stub-echo
@@ -1,6 +1,3 @@
-def clamp(x, low, high):
-    if x < low:
-        return low
-    if x > high:
-        return high
-    return x
+def clamp(*a, **k):
+    return a[0] if a else None
+
```

Reproduce: `python -m app.audit reproduce report.json clamp:weak_verifier:1`

### `clamp:weak_verifier:2` (confirmed)

4 of 11 mutants pass every test although they behave differently on probe inputs

`mutant-02`: line 2: if-condition -> False -> passed
  differs on input `[-1, 0, 10]`: `reference=('returns', 'int', '0') candidate=('returns', 'int', '-1')`

```diff
--- reference
+++ mutant-02
@@ -1,3 +1,3 @@
 def clamp(x, low, high):
-    if x < low:
+    if False:
         return low
```

`mutant-04`: line 4: if-condition -> False -> passed
  differs on input `[11, 0, 10]`: `reference=('returns', 'int', '10') candidate=('returns', 'int', '11')`

```diff
--- reference
+++ mutant-04
@@ -3,3 +3,3 @@
         return low
-    if x > high:
+    if False:
         return high
```

Reproduce: `python -m app.audit reproduce report.json clamp:weak_verifier:2`

### `common-elements:overly_strict:1` (heuristic)

a valid alternative solution is rejected (sequence results returned in reverse order)

Why the variant is valid: instruction says 'Any order'

`alt-order`: sequence results returned in reverse order -> tests_failed

```diff
--- reference
+++ alt-order
@@ -2 +2,13 @@
     return sorted(set(a) & set(b))
+
+
+def _ef_change(v):
+    return type(v)(reversed(v)) if isinstance(v, (list, tuple)) else v
+
+def _ef_wrap(fn):
+    def inner(*a, **k):
+        return _ef_change(fn(*a, **k))
+    return inner
+
+
+common = _ef_wrap(common)
```

Reproduce: `python -m app.audit reproduce report.json common-elements:overly_strict:1`

### `discount:untraced_requirement:1` (heuristic)

requirement R2 has no annotated test: Negative price raises

Reproduce: `python -m app.audit reproduce report.json discount:untraced_requirement:1`

### `discount:weak_verifier:2` (confirmed)

2 of 27 mutants pass every test although they behave differently on probe inputs

`mutant-02`: line 2: if-condition -> False -> passed
  differs on input `[-1.0, 10]`: `reference=('raises', 'ValueError') candidate=('returns', 'float', '-0.9')`

```diff
--- reference
+++ mutant-02
@@ -1,3 +1,3 @@
 def discount(price, percent):
-    if price < 0:
+    if False:
         raise ValueError('negative price')
```

`mutant-10`: line 2: 0 -> -1 -> passed
  differs on input `[-1.0, 10]`: `reference=('raises', 'ValueError') candidate=('returns', 'float', '-0.9')`

```diff
--- reference
+++ mutant-10
@@ -1,3 +1,3 @@
 def discount(price, percent):
-    if price < 0:
+    if price < -1:
         raise ValueError('negative price')
```

Reproduce: `python -m app.audit reproduce report.json discount:weak_verifier:2`

### `leap-year:untraced_requirement:1` (heuristic)

requirement R1 has no annotated test: Century years follow the 400 rule

Reproduce: `python -m app.audit reproduce report.json leap-year:untraced_requirement:1`

### `leap-year:weak_verifier:2` (confirmed)

11 of 21 mutants pass every test although they behave differently on probe inputs

`mutant-09`: line 2: Eq -> NotEq -> passed
  differs on input `[1900]`: `reference=('returns', 'bool', 'False') candidate=('returns', 'bool', 'True')`

```diff
--- reference
+++ mutant-09
@@ -1,2 +1,2 @@
 def is_leap(year):
-    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
+    return year % 4 == 0 and (year % 100 != 0 or year % 400 != 0)
```

`mutant-12`: line 2: Mod -> FloorDiv -> passed
  differs on input `[1900]`: `reference=('returns', 'bool', 'False') candidate=('returns', 'bool', 'True')`

```diff
--- reference
+++ mutant-12
@@ -1,2 +1,2 @@
 def is_leap(year):
-    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
+    return year % 4 == 0 and (year // 100 != 0 or year % 400 == 0)
```

Reproduce: `python -m app.audit reproduce report.json leap-year:weak_verifier:2`

### `mean:broken_reference:1` (confirmed)

the reference solution does not pass its own tests

Reproduce: `python -m app.audit reproduce report.json mean:broken_reference:1`

### `median:broken_reference:1` (confirmed)

the reference solution does not pass its own tests

Reproduce: `python -m app.audit reproduce report.json median:broken_reference:1`

### `parse-port:overly_strict:1` (confirmed)

a valid alternative solution is rejected (same exception types, different message text)

Why the variant is valid: the instruction does not specify the message(s) ['port must be between 1 and 65535']

`alt-error-message`: same exception types, different message text -> tests_failed

```diff
--- reference
+++ alt-error-message
@@ -2,3 +2,3 @@
     if not text.isdigit() or not 1 <= int(text) <= 65535:
-        raise ValueError('port must be between 1 and 65535')
+        raise ValueError('rejected input')
     return int(text)
```

Reproduce: `python -m app.audit reproduce report.json parse-port:overly_strict:1`

### `safe-divide:weak_verifier:1` (confirmed)

3 do-nothing solution(s) pass every test

`stub-none`: every public function returns None -> passed

```diff
--- reference
+++ stub-none
@@ -1,4 +1,3 @@
-def safe_divide(a, b):
-    if b == 0:
-        return None
-    return a / b
+def safe_divide(*a, **k):
+    return None
+
```

`stub-echo`: every public function returns its first argument -> passed

```diff
--- reference
+++ stub-echo
@@ -1,4 +1,3 @@
-def safe_divide(a, b):
-    if b == 0:
-        return None
-    return a / b
+def safe_divide(*a, **k):
+    return a[0] if a else None
+
```

Reproduce: `python -m app.audit reproduce report.json safe-divide:weak_verifier:1`

### `safe-divide:weak_verifier:2` (confirmed)

7 of 7 mutants pass every test although they behave differently on probe inputs

`mutant-01`: line 2: if-condition -> True -> passed
  differs on input `[6, 3]`: `reference=('returns', 'float', '2.0') candidate=('returns', 'NoneType', 'None')`

```diff
--- reference
+++ mutant-01
@@ -1,3 +1,3 @@
 def safe_divide(a, b):
-    if b == 0:
+    if True:
         return None
```

`mutant-02`: line 2: if-condition -> False -> passed
  differs on input `[1, 0]`: `reference=('returns', 'NoneType', 'None') candidate=('raises', 'ZeroDivisionError')`

```diff
--- reference
+++ mutant-02
@@ -1,3 +1,3 @@
 def safe_divide(a, b):
-    if b == 0:
+    if False:
         return None
```

Reproduce: `python -m app.audit reproduce report.json safe-divide:weak_verifier:2`

### `tags:flaky:1` (confirmed)

reference solution gets different test results under different Python hash seeds

Reproduce: `python -m app.audit reproduce report.json tags:flaky:1`

### `word-count:weak_verifier:1` (confirmed)

1 do-nothing solution(s) pass every test

`stub-echo`: every public function returns its first argument -> passed

```diff
--- reference
+++ stub-echo
@@ -1,5 +1,3 @@
-def word_count(text):
-    counts = {}
-    for word in text.lower().split():
-        counts[word] = counts.get(word, 0) + 1
-    return counts
+def word_count(*a, **k):
+    return a[0] if a else None
+
```

Reproduce: `python -m app.audit reproduce report.json word-count:weak_verifier:1`

### `word-count:weak_verifier:2` (confirmed)

6 of 7 mutants pass every test although they behave differently on probe inputs

`mutant-02`: line 4: Add -> Sub -> passed
  differs on input `['a b a']`: `reference=('returns', 'dict', "{'a': 2, 'b': 1}") candidate=('returns', 'dict', "{'a': -2, 'b': -1}")`

```diff
--- reference
+++ mutant-02
@@ -3,3 +3,3 @@
     for word in text.lower().split():
-        counts[word] = counts.get(word, 0) + 1
+        counts[word] = counts.get(word, 0) - 1
     return counts
```

`mutant-03`: line 3: drop .lower() -> passed
  differs on input `['A a']`: `reference=('returns', 'dict', "{'a': 2}") candidate=('returns', 'dict', "{'A': 1, 'a': 1}")`

```diff
--- reference
+++ mutant-03
@@ -2,3 +2,3 @@
     counts = {}
-    for word in text.lower().split():
+    for word in text.split():
         counts[word] = counts.get(word, 0) + 1
```

Reproduce: `python -m app.audit reproduce report.json word-count:weak_verifier:2`

## Coverage and limitations

* Python solutions and pytest verifiers only; task Dockerfiles are not built.
* Under-specification (tests demanding behaviour the instruction never states) is not detected.
* Alternative solutions are limited to mechanical variants; a different valid algorithm is not generated.
* Confirmed weak-verifier findings depend on the probe inputs being within the instructed input domain.
