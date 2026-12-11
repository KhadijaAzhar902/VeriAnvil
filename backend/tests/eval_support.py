"""Test harness for the evaluation workflow: scripted sandbox + in-process stand-ins for the eval and exec Celery workers."""
from __future__ import annotations

import re
from types import SimpleNamespace

from app.execution.spec import SandboxResult
from app.llm.mock import variant_source
from tests.exec_support import FakeRunner, TOKEN, attach, frame, result, test_names
from tests.fixtures import exec_builders as eb

BUGGY_FAILS = {"fizzbuzz": ("test_buzz", "test_fizzbuzz"), "ports": ("test_sorted",), "slugify": ("test_punctuation", "test_edges"), "running-total": ("test_basic", "test_negative")}


def eval_script(spec, files):
    key = next((k for k in files if k.endswith("/solution.py")), None)
    task = key.split("/")[2]
    sol = files[key].decode()
    for v in ("correct", "buggy", "runtime_error", "wrongname", "syntax", "slow", "oom"):
        if sol != variant_source(task, v):
            continue
        if v == "correct":
            return result(frame(files))
        if v == "buggy":
            return result(frame(files, failed=BUGGY_FAILS[task]))
        if v == "runtime_error":
            fr = frame(files, failed=tuple(n.split("::")[-1] for n in test_names(files)))
            for t in fr["tests"]:
                t["message"] = "NameError: name 'undefined_name_xyz' is not defined"
            return result(fr)
        if v == "wrongname":
            return result(frame(files, collection_errors=[{"nodeid": "t", "message": "ImportError: cannot import name 'fizzbuzz' from 'solution'", "detail": ""}], tests=[], pytest_exitstatus=2, exit_code=2, collected=0))
        if v == "syntax":
            return result(frame(files, collection_errors=[{"nodeid": "solution.py", "message": "SyntaxError: '(' was never closed", "detail": ""}], tests=[], pytest_exitstatus=2, exit_code=2, collected=0))
        if v == "slow":
            return result(frame(files, tests=[], timed_out=True, exit_code=None, pytest_exitstatus=None))
        if v == "oom":
            return SandboxResult(frame=None, oom_killed=True, exit_code=137, container_id="oom" * 4)
    return result(frame(files))  # unknown text: behave as correct (used only by custom-provider tests)


def attach_eval(env, monkeypatch, provider_overrides: dict | None = None):
    from app.api import evaluation as api_eval
    from app.evaluation import service as ev_service, tasks as ev_tasks
    from app.evaluation.limiter import LocalLimiter
    from app.execution import tasks as ex_tasks
    from app.llm import registry
    from app.worker import celery_app

    attach(env, monkeypatch, runner=FakeRunner(eval_script))
    q = SimpleNamespace(trial=[], judge=[], exec=env.exec.queue)
    limiter = LocalLimiter(100)
    monkeypatch.setattr(ev_service, "SessionLocal", env.Session)
    monkeypatch.setattr(ev_tasks, "_limiter", limiter)
    monkeypatch.setattr(api_eval, "_enqueue", lambda ids: [q.trial.append(str(i)) for i in ids] and len(ids) or 0)
    for pid, prov in (provider_overrides or {}).items():
        monkeypatch.setitem(registry._OVERRIDES, pid, prov)

    def send_task(name, args=None, queue=None, countdown=None, **kw):
        {"evalforge.exec.job": q.exec, "evalforge.eval.trial": q.trial, "evalforge.eval.judge": q.judge}[name].append(args[0])
    monkeypatch.setattr(celery_app, "send_task", send_task)

    def drain(max_steps=2000) -> int:
        n = 0
        while (q.trial or q.judge or q.exec) and n < max_steps:
            for lst, fn in ((q.trial, ev_tasks.eval_trial), (q.judge, ev_tasks.eval_judge), (q.exec, ex_tasks.run_job)):
                while lst:
                    fn.apply(args=[lst.pop(0)])
                    n += 1
        return n

    def post(path, body=None, token=TOKEN, **kw):
        h = {"Authorization": f"Bearer {token}"} if token else {}
        return env.client.post(f"/api/v1/evaluations{path}", json=body, headers=h, **kw)

    def start(models, trials=1, tasks=None, judge=None, drain_now=True, approve=False, **extra):
        data = eb.eval_suite()
        up = env.upload(data, name="eval.zip", auto_qc="false")
        vid = up.json()["version"]["id"]
        cfg = {"models": [{"provider": p, "model": m, **({"params": prm} if prm else {})} for p, m, *rest in models for prm in [rest[0] if rest else None]], "trials": trials, **extra}
        if tasks: cfg["tasks"] = tasks
        if judge: cfg["judge"] = judge
        r = post("/runs", {"version_id": vid, "config": cfg, "approve_billable": approve})
        assert r.status_code == 202, r.text
        if drain_now:
            drain()
        return vid, r.json()["id"]

    env.ev = SimpleNamespace(q=q, drain=drain, post=post, start=start, limiter=limiter, get=lambda p: env.client.get(f"/api/v1/evaluations{p}"),
                             trials=lambda rid, **p: env.client.get(f"/api/v1/evaluations/runs/{rid}/trials", params=p).json()["items"],
                             trial=lambda tid: env.client.get(f"/api/v1/evaluations/trials/{tid}").json(), service=ev_service, tasks=ev_tasks)
    return env
