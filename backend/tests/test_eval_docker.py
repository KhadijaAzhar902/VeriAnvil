"""Model-generated code through the REAL sandbox: scripted-sandbox assumptions are checked against actual pytest-in-container evidence."""
import pytest

from app.execution.sandbox import DockerSandboxRunner
from tests.eval_support import attach_eval
from tests.test_exec_docker import _client, leftovers

pytestmark = pytest.mark.docker


@pytest.fixture(scope="module")
def runner():
    return DockerSandboxRunner(_client())


def test_mock_models_scored_through_real_containers(env, monkeypatch, runner):
    attach_eval(env, monkeypatch)
    env.exec.runner = runner
    from app.execution import tasks as ex_tasks
    monkeypatch.setattr(ex_tasks, "_runner", runner)
    models = [("mock", "mock-expert"), ("mock", "mock-average"), ("mock", "mock-sloppy"), ("mock", "mock-syntax"), ("mock", "mock-slowcode"), ("mock", "mock-oomcode"), ("mock", "mock-chatty")]
    _, rid = env.ev.start(models, trials=1)
    run = env.ev.get(f"/runs/{rid}").json()
    assert run["status"] == "completed"
    m = {x["model"]: x for x in env.ev.get(f"/runs/{rid}/summary").json()["models"]}
    assert m["mock-expert"]["mean_score"] == 1.0 and m["mock-expert"]["failure_distribution"] == {"passed": 4}
    assert m["mock-syntax"]["failure_distribution"] == {"implementation_failure": 4}
    assert m["mock-slowcode"]["failure_distribution"] == {"timeout": 4}
    assert m["mock-oomcode"]["failure_distribution"] == {"resource_limit": 4}
    assert m["mock-chatty"]["failure_distribution"] == {"invalid_format": 4}
    assert "assertion_failure" in m["mock-average"]["failure_distribution"] and 0 < m["mock-average"]["mean_score"] < 1
    sl = m["mock-sloppy"]["failure_distribution"]
    assert "instruction_following" in sl and "implementation_failure" in sl  # wrong function name / NameError, as observed by real pytest
    t = env.ev.trials(rid, model_key="mock/mock-expert#0", task="ports")[0]
    d = env.ev.trial(t["id"])
    assert d["score"]["execution"]["outcome"] == "passed" and d["score"]["execution"]["peak_memory_mb"] and d["classification"]["evidence"]
    assert not leftovers(runner.client)
