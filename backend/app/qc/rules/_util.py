import ast
import posixpath

from app.qc.engine import QCContext, TaskCtx


def dotted(node: ast.AST) -> str:
    """'a.b.c' for Name/Attribute chains, '' otherwise."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        return ".".join(reversed(parts))
    return ""


def task_py(ctx: QCContext, t: TaskCtx, roles=("test", "verifier")) -> list[str]:
    """Existing, safely-referenced .py files the task declares under the given roles."""
    out = []
    for role, p in ctx.task_refs(t):
        n = ctx.ref(p)
        if role in roles and n and ctx.pkg.has(n) and posixpath.splitext(n)[1] == ".py" and n not in out:
            out.append(n)
    return out


def solution_path(ctx: QCContext, t: TaskCtx) -> str | None:
    n = ctx.ref(t.spec.reference_solution)
    return n if n and ctx.pkg.has(n) else None


def test_functions(tree: ast.AST) -> list[ast.AST]:
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith("test")]


ASSERT_METHODS = ("assert",)


def is_assertion(n: ast.AST) -> bool:
    if isinstance(n, ast.Assert):
        return True
    if isinstance(n, ast.Call):
        d = dotted(n.func)
        last = d.rsplit(".", 1)[-1]
        if last.startswith("assert") or d in ("pytest.raises", "pytest.fail", "pytest.warns", "self.fail", "sys.exit"):
            return True
    return False


def count_assertions(tree: ast.AST) -> int:
    return sum(1 for n in ast.walk(tree) if is_assertion(n))
