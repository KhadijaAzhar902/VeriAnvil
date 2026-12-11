import inspect

import pytest

from tests import exec_cases as ec
from tests.exec_support import attach


@pytest.mark.parametrize("case", [getattr(ec, n) for n in dir(ec) if n.startswith("case_")], ids=lambda c: c.__name__)
def test_exec_workflow(env, monkeypatch, case):
    attach(env, monkeypatch)
    if "monkeypatch" in inspect.signature(case).parameters:
        case(env, monkeypatch)
    else:
        case(env)
