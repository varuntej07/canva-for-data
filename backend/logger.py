import json
import os
from datetime import datetime, timezone

LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
LOG_FILE = os.path.join(LOG_DIR, "llm_calls.jsonl")


def log_llm_call(
    call_type: str,
    user_question: str,
    system_prompt: str,
    user_prompt: str,
    model: str,
    response: str,
    sql_generated: str | None = None,
    rows_returned: int | None = None,
    latency_ms: float | None = None,
    error: str | None = None,
):
    """
    Governance log: every LLM call is recorded here.
    In production, ship these entries to a structured log store (Langfuse, Datadog, etc.).
    """
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "call_type": call_type,
        "user_question": user_question,
        "model": model,
        "system_prompt_length": len(system_prompt),
        "system_prompt": system_prompt,
        "user_prompt": user_prompt,
        "response": response,
        "sql_generated": sql_generated,
        "rows_returned": rows_returned,
        "latency_ms": round(latency_ms, 1) if latency_ms is not None else None,
        "error": error,
    }

    os.makedirs(LOG_DIR, exist_ok=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
