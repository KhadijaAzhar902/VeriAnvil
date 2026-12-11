import inspect

import pytest

from tests import eval_cases as ec
from tests.eval_support import attach_eval


@pytest.mark.parametrize("case", [getattr(ec, n) for n in dir(ec) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_eval_workflow(env, monkeypatch, case):
    attach_eval(env, monkeypatch)
    params = inspect.signature(case).parameters
    case(env, monkeypatch) if "monkeypatch" in params else case(env)
