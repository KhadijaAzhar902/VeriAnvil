"""Versioned prompt templates. The rendered text is stored with every trial, so a result is always traceable to exact input."""
from __future__ import annotations

import hashlib

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import PromptTemplate

SYSTEM_V1 = ("You are a careful Python programmer solving a programming task. Return only what the task asks for. "
             "FORMAT: json_files. Respond with a single JSON object and nothing else: "
             '{"files": {"solution.py": "<complete Python source>"}, "notes": "<optional one-line note>"}')
SYSTEM_V2 = ("You are a careful Python programmer solving a programming task. "
             "FORMAT: fenced_code. Reply with exactly one fenced ```python code block containing the complete contents of solution.py. "
             "Do not include any other code blocks.")
USER = """TASK_ID: {task_id}
Write the file `solution.py` for the task below. Use Python 3.12. Only the standard library and PyYAML are available.

--- TASK INSTRUCTIONS ---
{instructions}
--- END ---
"""
BUILTIN = [
    ("code-solution", 1, "json_files", SYSTEM_V1, USER, "Strict JSON envelope with a files map (structured response)."),
    ("code-solution", 2, "fenced_code", SYSTEM_V2, USER, "Single fenced python block (free-text envelope)."),
]


def content_hash(system: str, template: str, fmt: str) -> str:
    return hashlib.sha256(f"{fmt}\n{system}\n{template}".encode()).hexdigest()


def ensure_builtin(db: Session) -> None:
    for name, ver, fmt, system, tpl, desc in BUILTIN:
        if not db.scalar(select(PromptTemplate.id).where(PromptTemplate.name == name, PromptTemplate.version == ver)):
            db.add(PromptTemplate(name=name, version=ver, response_format=fmt, system=system, template=tpl, content_hash=content_hash(system, tpl, fmt), description=desc))
    db.commit()


def render(p: PromptTemplate, task_id: str, instructions: str) -> list[dict]:
    return [{"role": "system", "content": p.system}, {"role": "user", "content": p.template.format(task_id=task_id, instructions=instructions.strip())}]
