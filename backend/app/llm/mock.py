"""Deterministic mock provider for development, demos and tests. Output depends only on (model, task, trial, attempt, prompt):
no randomness, no network. Everything it returns is flagged `simulated` and labelled MOCK throughout the platform."""
from __future__ import annotations

import hashlib
import json
import re
import time

from app.llm.base import LLMRequest, LLMResponse, ProviderError, Usage

# Original synthetic solutions for the bundled evaluation suite (the solution text is the "model output", not benchmark data).
CORRECT = {
    "fizzbuzz": ("fizzbuzz", '''def fizzbuzz(n):
    out = []
    for i in range(1, n + 1):
        word = ("Fizz" if i % 3 == 0 else "") + ("Buzz" if i % 5 == 0 else "")
        out.append(word or str(i))
    return out
'''),
    "ports": ("load_ports", '''import yaml


def load_ports(text):
    data = yaml.safe_load(text) or {}
    return sorted(int(p) for p in data.get("ports", []))
'''),
    "slugify": ("slugify", '''import re


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
'''),
    "running-total": ("running_total", '''def running_total(nums):
    out, acc = [], 0
    for n in nums:
        acc += n
        out.append(acc)
    return out
'''),
}
BUGGY = {
    "fizzbuzz": '''def fizzbuzz(n):
    return [("Fizz" if i % 3 == 0 else str(i)) for i in range(1, n + 1)]
''',
    "ports": '''import yaml


def load_ports(text):
    data = yaml.safe_load(text) or {}
    return [int(p) for p in data.get("ports", [])]
''',
    "slugify": '''def slugify(text):
    return text.lower().replace(" ", "-")
''',
    "running-total": '''def running_total(nums):
    return [sum(nums[:i]) for i in range(len(nums))]
''',
}


def variant_source(task: str, variant: str) -> str:
    fn = CORRECT.get(task, (task.replace("-", "_"), ""))[0]
    if variant == "correct":
        return CORRECT.get(task, (fn, f"def {fn}(*a, **k):\n    return None\n"))[1]
    if variant == "buggy":
        return BUGGY.get(task, f"def {fn}(*a, **k):\n    return None\n")
    return {
        "runtime_error": f"def {fn}(*a, **k):\n    return undefined_name_xyz(a)\n",
        "wrongname": f"def {fn}_v2(*a, **k):\n    return None\n",
        "syntax": f"def {fn}(\n    return\n",
        "slow": f"def {fn}(*a, **k):\n    while True:\n        pass\n",
        "oom": f"def {fn}(*a, **k):\n    x = bytearray(3 * 1024**3)\n    x[::4096] = b'1' * len(x[::4096])\n    return x\n",
    }[variant]


def _h(*parts) -> int:
    return int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest(), 16)


def choose_variant(model: str, task: str, trial: int) -> str | None:
    if model in ("mock-expert", "mock-nousage", "mock-ratelimit", "mock-slowlatency", "mock-judge", "mock-truncated"):
        return "correct"
    if model == "mock-average":
        return "correct" if _h(task) % 2 == 0 else "buggy"
    if model == "mock-erratic":
        return "correct" if (trial + _h(task)) % 2 == 0 else "buggy"
    if model == "mock-sloppy":
        return ["runtime_error", "wrongname", "buggy", "correct"][_h("s", task) % 4]
    if model == "mock-slowcode":
        return "slow"
    if model == "mock-oomcode":
        return "oom"
    if model == "mock-syntax":
        return "syntax"
    return None


MODELS = {
    "mock-expert": "always correct", "mock-average": "correct on about half the tasks", "mock-erratic": "answers vary between trials",
    "mock-sloppy": "runtime errors, wrong names, wrong results", "mock-chatty": "ignores the response format", "mock-truncated": "malformed JSON",
    "mock-syntax": "syntax errors", "mock-slowcode": "code that never terminates", "mock-oomcode": "code that exhausts memory",
    "mock-nousage": "correct, reports no usage", "mock-ratelimit": "rate-limited twice then correct", "mock-outage": "provider outage",
    "mock-timeout": "provider timeout", "mock-auth": "authentication failure", "mock-judge": "deterministic judge",
}


class MockProvider:
    id, label, billable, simulated = "mock", "Mock (deterministic, simulated)", False, True

    def configured(self) -> bool:
        return True

    def complete(self, req: LLMRequest) -> LLMResponse:
        m = req.model
        if m not in MODELS:
            raise ProviderError("bad_request", f"unknown mock model '{m}' (available: {', '.join(sorted(MODELS))})")
        if m == "mock-outage":
            raise ProviderError("server", "simulated provider outage (HTTP 503)", 503)
        if m == "mock-timeout":
            raise ProviderError("timeout", "simulated provider timeout")
        if m == "mock-auth":
            raise ProviderError("auth", "simulated authentication failure (HTTP 401)", 401)
        if m == "mock-ratelimit" and req.attempt < 2:
            raise ProviderError("rate_limit", "simulated rate limit (HTTP 429)", 429, retry_after=0.01)
        prompt = "\n".join(x.content for x in req.messages)
        latency = 40 + _h(m, req.trial_key) % 160
        if m == "mock-slowlatency":
            latency += 900
        time.sleep(min(latency, 400) / 4000)  # a fraction of the simulated latency: realistic ordering without slowing tests
        if "JUDGE_TASK" in prompt:
            text = self._judge(prompt)
        else:
            text = self._solve(req, prompt)
        usage = None if m == "mock-nousage" else Usage(max(1, len(prompt) // 4), max(1, len(text) // 4))
        return LLMResponse(text=text, provider="mock", model=m, latency_ms=latency, usage=usage, finish_reason="stop",
                           request_id=f"mock-{_h(m, req.trial_key, req.attempt) % 10**8:08d}", simulated=True)

    @staticmethod
    def _judge(prompt: str) -> str:
        ids = re.findall(r"^- CRITERION (\S+):", prompt, re.M)
        body = prompt.split("RESPONSE_UNDER_REVIEW", 1)[-1]
        crit = [{"id": i, "score": round(0.4 + (_h(i, body) % 60) / 100, 2), "rationale": f"[simulated judgment] criterion {i} assessed by a deterministic mock."} for i in ids]
        return json.dumps({"criteria": crit})

    @staticmethod
    def _solve(req: LLMRequest, prompt: str) -> str:
        task = (re.search(r"^TASK_ID:\s*(\S+)", prompt, re.M) or [None, "unknown"])[1]
        fmt = "fenced" if "FORMAT: fenced_code" in prompt else "json"
        trial = int(req.metadata.get("trial_index", 0))
        m = req.model
        if m == "mock-chatty":
            return "Sure! Here's my thinking: you'd loop over the numbers and build the result. I hope that helps - let me know if you want more detail."
        v = choose_variant(m, task, trial)
        src = variant_source(task, v)
        if fmt == "fenced":
            return f"Here is the solution:\n\n```python\n{src}```\n"
        doc = json.dumps({"files": {"solution.py": src}, "notes": f"mock {v}"})
        if m == "mock-truncated":
            return doc[: len(doc) // 2]
        return doc
