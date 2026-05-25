import os
import time
import duckdb
from pandas import DataFrame
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel

from schema import build_schema_context, CSV_PATH
from llm import generate_sql, narrate_results, explain_error, generate_followups

# ── State ──────────────────────────────────────────────────────────────────────

_schema_context: str = ""
_db: duckdb.DuckDBPyConnection | None = None

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")
MAX_DISPLAY_ROWS = 50  # cap rows returned to UI


# ── Startup / shutdown ─────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _schema_context, _db

    print("Loading dataset into DuckDB…")
    _db = duckdb.connect()
    # Register CSV as a persistent view so all queries use `FROM payments`
    _db.execute(
        f"CREATE VIEW payments AS SELECT * FROM read_csv_auto('{CSV_PATH}', header=true)"
    )
    row_count = _db.execute("SELECT COUNT(*) FROM payments").fetchone()
    print(f"  {row_count[0]:,} rows loaded.")  # type: ignore[index]

    print("Building schema context (one LLM call)…")
    _schema_context = build_schema_context()
    print("  Done. App ready.")

    yield

    _db.close()


app = FastAPI(lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request / response models ──────────────────────────────────────────────────

class QueryRequest(BaseModel):
    question: str


class QueryResponse(BaseModel):
    answer: str
    sql: str
    columns: list[str]
    rows: list[list]
    total_rows: int
    latency_sql_ms: float
    latency_narrate_ms: float
    followups: list[str] = []
    confidence: str = "unknown"
    confidence_reason: str = ""
    filters: list[dict] = []


# ── Core query endpoint ────────────────────────────────────────────────────────

@app.post("/api/query", response_model=QueryResponse)
async def query(req: QueryRequest):
    question = req.question.strip()
    if not question:
        return QueryResponse(
            answer="Please ask a question.",
            sql="", columns=[], rows=[], total_rows=0,
            latency_sql_ms=0, latency_narrate_ms=0,
        )

    # Step 1: LLM → SQL
    sql, latency_sql, confidence, confidence_reason, filters = generate_sql(question, _schema_context)

    # Step 2: Execute SQL (one retry on failure)
    result: DataFrame | None = None
    for attempt in range(2):
        try:
            result = _db.execute(sql).fetchdf()  # type: ignore[union-attr]
            break
        except Exception as exc:
            if attempt == 0:
                fix_prompt = (
                    f"{_schema_context}\n\n"
                    f"The previous SQL failed: {sql}\nError: {exc}\n"
                    f"User question: {question}\n"
                    "Generate a corrected SQL query."
                )
                sql, latency_sql, confidence, confidence_reason, filters = generate_sql(question, fix_prompt)
            else:
                friendly = explain_error(question, str(exc), _schema_context)
                return QueryResponse(
                    answer=friendly,
                    sql=sql, columns=[], rows=[], total_rows=0,
                    latency_sql_ms=latency_sql, latency_narrate_ms=0,
                )

    if result is None:
        return QueryResponse(
            answer="Something went wrong. Please try rephrasing your question.",
            sql=sql, columns=[], rows=[], total_rows=0,
            latency_sql_ms=latency_sql, latency_narrate_ms=0,
        )

    total_rows = len(result)
    display = result.head(MAX_DISPLAY_ROWS)
    columns = list(display.columns)
    rows = display.values.tolist()

    # Serialize a compact sample for narration context
    results_json = result.head(20).to_json(orient="records", double_precision=2)

    # Step 3: LLM narrates results
    answer, latency_narrate = narrate_results(
        question, sql, results_json, _schema_context, total_rows
    )

    # Step 4: Generate follow-up suggestions
    followups, _ = generate_followups(
        question, sql, results_json, total_rows, _schema_context
    )

    return QueryResponse(
        answer=answer,
        sql=sql,
        columns=columns,
        rows=rows,
        total_rows=total_rows,
        latency_sql_ms=round(latency_sql, 1),
        latency_narrate_ms=round(latency_narrate, 1),
        followups=followups,
        confidence=confidence,
        confidence_reason=confidence_reason,
        filters=filters,
    )


# ── Health check ───────────────────────────────────────────────────────────────

@app.get("/api/health")
def health():
    return {"status": "ok"}


# ── Serve frontend ─────────────────────────────────────────────────────────────

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
def root():
    return FileResponse(os.path.join(FRONTEND_DIR, "index.html"))
