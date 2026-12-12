"""Deterministic generation of solution variants. Pure: parses source with `ast`, never executes it.

mutants      small behaviour changes; a verifier that accepts one that observably differs is too permissive
stubs        do-nothing solutions; a verifier must reject all of them
alternatives changes that keep the solution valid under the instruction; a verifier must accept all of them
"""
from __future__ import annotations

import ast
import copy
import re
from dataclasses import dataclass

MAX_MUTANTS = 40


@dataclass
class Variant:
    id: str
    kind: str  # mutant | stub | alternative
    operator: str
    description: str
    source: str
    licence: str = ""  # alternatives only: why the variant is still a valid solution
    by_construction: bool = True  # False when validity rests on reading a phrase in the instruction


_CMP = {ast.Lt: [ast.LtE, ast.GtE], ast.LtE: [ast.Lt], ast.Gt: [ast.GtE, ast.LtE], ast.GtE: [ast.Gt],
        ast.Eq: [ast.NotEq], ast.NotEq: [ast.Eq], ast.In: [ast.NotIn], ast.NotIn: [ast.In], ast.Is: [ast.IsNot], ast.IsNot: [ast.Is]}
_BIN = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.FloorDiv, ast.Div: ast.Mult, ast.FloorDiv: ast.Mult, ast.Mod: ast.FloorDiv}
_DROPPABLE_METHODS = {"lower", "upper", "strip", "title", "lstrip", "rstrip"}


def _exception_strings(tree: ast.AST) -> set[int]:
    return {id(c) for n in ast.walk(tree) if isinstance(n, ast.Raise) and n.exc for c in ast.walk(n.exc) if isinstance(c, ast.Constant)}


def _docstrings(tree: ast.AST) -> set[int]:
    out = set()
    for n in ast.walk(tree):
        body = getattr(n, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            out.add(id(body[0].value))
    return out


def _sites(tree: ast.AST):
    """Yield (operator, description, edit) where edit(node) returns the replacement; node is identified by walk index."""
    skip = _exception_strings(tree) | _docstrings(tree)
    for idx, n in enumerate(ast.walk(tree)):
        line = getattr(n, "lineno", 0)
        if isinstance(n, ast.Compare):
            for i, op in enumerate(n.ops):
                for new in _CMP.get(type(op), []):
                    yield idx, "compare", f"line {line}: {type(op).__name__} -> {new.__name__}", lambda m, i=i, new=new: m.ops.__setitem__(i, new())
        elif isinstance(n, ast.BoolOp):
            new = ast.Or if isinstance(n.op, ast.And) else ast.And
            yield idx, "boolean", f"line {line}: {type(n.op).__name__} -> {new.__name__}", lambda m, new=new: setattr(m, "op", new())
        elif isinstance(n, (ast.BinOp, ast.AugAssign)) and type(n.op) in _BIN:
            new = _BIN[type(n.op)]
            yield idx, "arithmetic", f"line {line}: {type(n.op).__name__} -> {new.__name__}", lambda m, new=new: setattr(m, "op", new())
        elif isinstance(n, ast.Constant) and id(n) not in skip:
            if type(n.value) is int:
                for d in (1, -1):
                    yield idx, "constant", f"line {line}: {n.value} -> {n.value + d}", lambda m, d=d: setattr(m, "value", m.value + d)
            elif isinstance(n.value, str) and n.value:
                yield idx, "string", f"line {line}: {n.value!r} -> ''", lambda m: setattr(m, "value", "")
        elif isinstance(n, ast.If):
            for v in (True, False):
                yield idx, "condition", f"line {line}: if-condition -> {v}", lambda m, v=v: setattr(m, "test", ast.Constant(v))
        elif isinstance(n, ast.Return) and n.value is not None:
            yield idx, "return", f"line {line}: return None", lambda m: setattr(m, "value", ast.Constant(None))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in _DROPPABLE_METHODS:
            yield idx, "method", f"line {line}: drop .{n.func.attr}()", "DROP"


def _replace(tree: ast.AST, target: ast.AST, new: ast.AST) -> None:
    for parent in ast.walk(tree):
        for name, value in ast.iter_fields(parent):
            if value is target:
                setattr(parent, name, new)
                return
            if isinstance(value, list):
                for i, item in enumerate(value):
                    if item is target:
                        value[i] = new
                        return


def mutants(source: str) -> list[Variant]:
    base = ast.parse(source)
    seen = {ast.unparse(base)}
    out: list[Variant] = []
    for idx, op, desc, edit in _sites(base):
        tree = copy.deepcopy(base)
        node = list(ast.walk(tree))[idx]
        if edit == "DROP":
            _replace(tree, node, node.func.value)
        else:
            edit(node)
        text = ast.unparse(tree)
        if text not in seen:
            seen.add(text)
            out.append(Variant(f"mutant-{len(out) + 1:02d}", "mutant", op, desc, text + "\n"))
    if len(out) > MAX_MUTANTS:  # deterministic, spread across the file rather than truncated at the top
        step = len(out) / MAX_MUTANTS
        out = [out[int(i * step)] for i in range(MAX_MUTANTS)]
    return out


def public_functions(source: str) -> list[str]:
    return [n.name for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and not n.name.startswith("_")]


def stubs(source: str) -> list[Variant]:
    out = []
    for name, body, desc in (
        ("stub-none", "return None", "every public function returns None"),
        ("stub-echo", "return a[0] if a else None", "every public function returns its first argument"),
        ("stub-raise", "raise ValueError('stub')", "every public function raises ValueError"),
    ):
        fns = public_functions(source)
        if fns:
            out.append(Variant(name, "stub", name, desc, "".join(f"def {f}(*a, **k):\n    {body}\n\n" for f in fns)))
    return out


class _Refactor(ast.NodeTransformer):
    def __init__(self, names: dict[str, str]):
        self.names = names

    def visit_FunctionDef(self, n):
        n.name = self.names.get(n.name, n.name)
        if len(n.body) > 1 and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            n.body = n.body[1:]
        self.generic_visit(n)
        return n

    def visit_Name(self, n):
        n.id = self.names.get(n.id, n.id)
        return n


def _wrapped(source: str, helper: str) -> str:
    wraps = "".join(f"{f} = _ef_wrap({f})\n" for f in public_functions(source))
    return (source.rstrip() + "\n\n\n" + helper + "\n\ndef _ef_wrap(fn):\n    def inner(*a, **k):\n"
            "        return _ef_change(fn(*a, **k))\n    return inner\n\n\n" + wraps)


ORDER_PHRASE = re.compile(r"\b(in any order|any order|order does not matter|order is not important|unordered)\b", re.I)
TOLERANCE_PHRASE = re.compile(r"\bwithin\s+(\d+(?:\.\d+)?(?:e-?\d+)?)\b", re.I)


def alternatives(source: str, instruction: str) -> list[Variant]:
    out: list[Variant] = []
    tree = ast.parse(source)
    private = {n.name: f"{n.name}_impl" for n in tree.body
               if isinstance(n, ast.FunctionDef) and n.name.startswith("_") and not n.name.startswith("__") and n.name not in instruction}
    refactored = ast.unparse(_Refactor(private).visit(ast.parse(source))) + "\n"
    out.append(Variant("alt-refactor", "alternative", "refactor",
                       "reformatted, docstrings removed" + (f", private helpers renamed: {sorted(private)}" if private else ""),
                       refactored, "private names and formatting are not part of the instructed interface"))

    msg_tree = ast.parse(source)
    changed = []
    for n in ast.walk(msg_tree):
        if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
            first = n.exc.args[0]
            literal = [c.value for c in ast.walk(first) if isinstance(c, ast.Constant) and isinstance(c.value, str)]
            if literal and not any(s.strip() and s.strip() in instruction for s in literal):
                n.exc.args = [ast.Constant("rejected input")]
                changed += literal
    if changed:
        out.append(Variant("alt-error-message", "alternative", "exception-message",
                           "same exception types, different message text", ast.unparse(msg_tree) + "\n",
                           f"the instruction does not specify the message(s) {changed}"))

    if m := ORDER_PHRASE.search(instruction):
        helper = "def _ef_change(v):\n    return type(v)(reversed(v)) if isinstance(v, (list, tuple)) else v"
        out.append(Variant("alt-order", "alternative", "result-order", "sequence results returned in reverse order",
                           _wrapped(source, helper), f"instruction says {m.group(0)!r}", by_construction=False))

    if m := TOLERANCE_PHRASE.search(instruction):
        tol = float(m.group(1))
        helper = f"def _ef_change(v):\n    return v + {tol / 4!r} if isinstance(v, float) else v"
        out.append(Variant("alt-tolerance", "alternative", "float-tolerance", f"float results offset by {tol / 4:g}",
                           _wrapped(source, helper), f"instruction says {m.group(0)!r}", by_construction=False))
    return out
