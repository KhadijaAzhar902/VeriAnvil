import inspect

import pytest

from tests import intel_cases as ic
from tests.eval_support import attach_eval


@pytest.mark.parametrize("case", [getattr(ic, n) for n in dir(ic) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_intel_workflow(env, monkeypatch, case):
    attach_eval(env, monkeypatch)
    case(env, monkeypatch)
