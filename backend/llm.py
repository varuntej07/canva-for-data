import os
import json
import time
import anthropic
from anthropic.types import TextBlock
from dotenv import load_dotenv
from logger import log_llm_call

_env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".env")
load_dotenv(_env_path, override=True)

MODEL = "claude-sonnet-4-6"

_client: anthropic.Anthropic | None = None


def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")
        if not api_key:
            raise RuntimeError(f"ANTHROPIC_API_KEY not found. Checked .env at: {_env_path}")
        _client = anthropic.Anthropic(api_key=api_key)
    return _client


_JSON_INSTRUCTION = (
    "\n\nReturn a JSON object (no markdown fences) with exactly these four fields:\n"
    '{"sql": "<valid DuckDB SQL>", "confidence": "<high|medium|low>", '
    '"confidence_reason": "<one sentence>", '
    '"filters": [{"field": "<column name>", "value": "<filtered value>", "display": "<Label: value>"}]}\n'
    "confidence: high=question maps cleanly to schema, medium=some interpretation needed, low=ambiguous or partial match.\n"
    "filters: list only WHERE-clause conditions applied, not GROUP BY or ORDER BY. Use [] if no filters."
)


def generate_sql(user_question: str, schema_context: str) -> tuple[str, float, str, str, list[dict]]:
    """Translate a natural-language question into a DuckDB SQL query with confidence metadata."""
    client = get_client()
    augmented_system = schema_context + _JSON_INSTRUCTION
    user_prompt = f"User question: {user_question}\n\nGenerate a SQL query to answer this question."

    t0 = time.time()
    response = client.messages.create(
        model=MODEL,
        max_tokens=700,
        system=augmented_system,
        messages=[{"role": "user", "content": user_prompt}],
    )
    latency_ms = (time.time() - t0) * 1000

    block = response.content[0]
    raw = block.text.strip() if isinstance(block, TextBlock) else ""

    # Strip any accidental markdown fences the model adds
    if raw.startswith("```"):
        raw = raw.split("\n", 1)[1]
    if raw.endswith("```"):
        raw = raw.rsplit("```", 1)[0]
    raw = raw.strip()

    sql = raw
    confidence = "unknown"
    confidence_reason = ""
    filters: list[dict] = []

    try:
        parsed = json.loads(raw)
        sql = parsed.get("sql", raw).strip()
        confidence = parsed.get("confidence", "unknown")
        confidence_reason = parsed.get("confidence_reason", "")
        filters = parsed.get("filters", [])
    except (json.JSONDecodeError, AttributeError):
        pass  # raw is plain SQL; leave confidence defaults

    log_llm_call(
        call_type="sql_generation",
        user_question=user_question,
        system_prompt=schema_context,
        user_prompt=user_prompt,
        model=MODEL,
        response=raw,
        sql_generated=sql,
        latency_ms=latency_ms,
    )

    return sql, latency_ms, confidence, confidence_reason, filters


def narrate_results(
    user_question: str,
    sql: str,
    results_json: str,
    schema_context: str,
    row_count: int,
) -> tuple[str, float]:
    """Turn raw query results into a plain-English answer for a non-technical user."""
    client = get_client()

    narration_system = (
        "You are a expert data analyst explaining government spending data to a non-technical user. "
        "Write 2-4 clear sentences in plain English. No jargon. No SQL. "
        "Include accurate dollar amounts and names from the results. "
        "If the numbers are large, express them in millions or billions for clarity"
        "Be direct and 100 percent factually accurate."
    )

    user_prompt = (
        f"The user asked: \"{user_question}\"\n\n"
        f"SQL used: {sql}\n\n"
        f"Results ({row_count} rows):\n{results_json}\n\n"
        "Write a plain-English answer."
    )

    t0 = time.time()
    response = get_client().messages.create(
        model=MODEL,
        max_tokens=300,
        system=narration_system,
        messages=[{"role": "user", "content": user_prompt}],
    )
    latency_ms = (time.time() - t0) * 1000

    nb = response.content[0]
    narrative = nb.text.strip() if isinstance(nb, TextBlock) else ""

    log_llm_call(
        call_type="result_narration",
        user_question=user_question,
        system_prompt=narration_system,
        user_prompt=user_prompt,
        model=MODEL,
        response=narrative,
        sql_generated=sql,
        rows_returned=row_count,
        latency_ms=latency_ms,
    )

    return narrative, latency_ms


def generate_followups(
    user_question: str,
    sql: str,
    results_json: str,
    row_count: int,
    schema_context: str,
) -> tuple[list[str], float]:
    """Generate 4 follow-up questions a non-technical user might ask next."""
    client = get_client()

    followup_system = (
        "You are helping a non-technical user explore data. "
        "Based on the question they just asked and the results they got, suggest exactly 4 short follow-up questions "
        "they might want to ask next. Each question should be a natural next step that deepens their understanding. "
        "Keep questions under 60 characters. No numbering, no bullets. Return exactly 4 lines, one question per line."
    )

    user_prompt = (
        f"User asked: \"{user_question}\"\n"
        f"SQL: {sql}\n"
        f"Results ({row_count} rows): {results_json}\n\n"
        "Suggest 4 follow-up questions."
    )

    t0 = time.time()
    response = client.messages.create(
        model=MODEL,
        max_tokens=200,
        system=followup_system,
        messages=[{"role": "user", "content": user_prompt}],
    )
    latency_ms = (time.time() - t0) * 1000

    block = response.content[0]
    raw = block.text.strip() if isinstance(block, TextBlock) else ""
    followups = [line.strip() for line in raw.split("\n") if line.strip()][:4]

    log_llm_call(
        call_type="followup_generation",
        user_question=user_question,
        system_prompt=followup_system,
        user_prompt=user_prompt,
        model=MODEL,
        response=raw,
        latency_ms=latency_ms,
    )

    return followups, latency_ms


def explain_error(user_question: str, error_msg: str, schema_context: str) -> str:
    """Generate a friendly message when a query fails."""
    client = get_client()

    user_prompt = (
        f"The user asked: \"{user_question}\"\n"
        f"The query failed with: {error_msg}\n\n"
        "In 1-2 sentences, explain to a non-technical user that we couldn't answer their question and suggest how to rephrase it."
    )

    response = client.messages.create(
        model=MODEL,
        max_tokens=150,
        system="You help non-technical users understand data query failures in plain English.",
        messages=[{"role": "user", "content": user_prompt}],
    )

    fb = response.content[0]
    friendly = fb.text.strip() if isinstance(fb, TextBlock) else "Unable to process your request."

    log_llm_call(
        call_type="error_explanation",
        user_question=user_question,
        system_prompt="",
        user_prompt=user_prompt,
        model=MODEL,
        response=friendly,
        error=error_msg,
    )

    return friendly
