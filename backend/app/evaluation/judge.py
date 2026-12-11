"""Optional LLM-as-a-judge. Its output is SUBJECTIVE and advisory: it is stored apart from the deterministic score, labelled as such,
and never contributes to `final_score`."""
from __future__ import annotations

import json
import re

from app.llm.base import LLMRequest, Message
from app.llm.redact import redact

JUDGE_SYSTEM = ("You are a strict reviewer. Judge the RESPONSE against each criterion on a 0..1 scale and give a one-sentence rationale. "
                'Reply with JSON only: {"criteria": [{"id": "...", "score": 0.0, "rationale": "..."}]}')


def build_request(model: str, task_id: str, instructions: str, criteria: list[dict], response_text: str, timeout_s: float, trial_key: str) -> LLMRequest:
    crit = "\n".join(f"- CRITERION {c['id']}: {c.get('description', '')}" for c in criteria)
    user = f"JUDGE_TASK for {task_id}\n\nTASK:\n{instructions.strip()}\n\nCRITERIA:\n{crit}\n\nRESPONSE_UNDER_REVIEW\n{response_text[:20000]}"
    return LLMRequest(model=model, messages=[Message("system", JUDGE_SYSTEM), Message("user", user)], temperature=0.0, max_tokens=800, json_mode=True,
                      timeout_s=timeout_s, trial_key=trial_key + ":judge")


def parse_judgment(text: str, criteria: list[dict]) -> dict:
    ids = {c["id"] for c in criteria}
    try:
        m = re.search(r"\{.*\}", text, re.S)
        obj = json.loads(m.group(0) if m else text)
        rows = []
        for r in obj["criteria"]:
            s = float(r["score"])
            if r["id"] in ids and 0.0 <= s <= 1.0:
                rows.append({"id": r["id"], "score": round(s, 3), "rationale": redact(str(r.get("rationale", "")))[:400]})
    except (ValueError, KeyError, TypeError):
        return {"status": "invalid", "error": "judge response was not valid structured JSON"}
    if not rows:
        return {"status": "invalid", "error": "judge returned no valid criterion scores"}
    w = {c["id"]: float(c.get("weight", 1)) for c in criteria}
    tot = sum(w[r["id"]] for r in rows)
    return {"status": "done", "criteria": rows, "score": round(sum(w[r["id"]] * r["score"] for r in rows) / tot, 4) if tot else None}
