# WA Spending Explorer

A natural-language interface for exploring Washington State vendor payment data (FY 2022, 451K records). A non-technical user types a plain-English question, gets a direct answer with supporting data and charts — no SQL, no BI tool, no training required.

**Target persona:** A city councilmember, journalist, or policy analyst who knows what they want to ask but has never written a query to get the results. 

## Quick Start

```bash
# Backend
pip install -r requirements.txt
# Create a .env file in the project root and add: ANTHROPIC_API_KEY=api_key_here
.\start.ps1   # starts uvicorn on port 8000
# Or: cd backend && uvicorn main:app --reload --port 8000

# Frontend — plain HTML/CSS/JS, served by FastAPI as static files. No build step.
```

Open `http://localhost:8000`.

## How It Works

```
User question (plain English)
        │
        ▼
   Claude API  ──→  SQL (DuckDB)
        │                 │
        │            Execute query
        │                 │
        ▼                 ▼
   Narration ◄──── Query results
        │
        ▼
  Plain-English answer + data table + chart + follow-up suggestions
```

1. **NL -> SQL** — Claude translates the question into a DuckDB query using a schema context prompt that includes column docs, sample rows, and all valid enum values (categories, agencies). This eliminates hallucinated column names.
2. **Execute** — DuckDB runs the query in-process. No database server. If the query fails, the LLM gets the error and retries once with a corrected query.
3. **Narrate** — A second LLM call turns the raw results into 2-4 plain-English sentences with dollar amounts and names from the actual data.
4. **Follow-ups** — A third LLM call suggests 4 natural next questions based on what the user just explored, guiding deeper investigation.

SQL is hidden by default. A "Show SQL" toggle exists for power users who want transparency, but the primary experience is entirely non-technical.

## Architecture Decisions & Trade-offs

**DuckDB over SQLite/Postgres** — Chose DuckDB because it handles analytical queries (aggregations, window functions) natively, runs in-process with zero setup, and scales to datasets much larger than this 451K-row file without configuration. Trade-off: no concurrent write support, which is fine for a read-only analytics tool.

**Three separate LLM calls per question vs. one** — SQL generation, narration, and follow-ups are separate calls with distinct system prompts tuned for each task. A single call would be faster but produces worse SQL (narration instructions dilute the SQL generation focus) and less natural follow-ups. Trade-off: ~3x latency per question (~3-5s total), acceptable for an exploratory tool where users read results between questions.

**Schema context with full enum values** — The system prompt includes every unique Category, SubCategory, and a sample of Agency values. This prevents the LLM from guessing filter values that don't exist in the data. Trade-off: larger system prompt (~2K tokens), but it eliminates an entire class of query failures.

**No RAG** — Considered and rejected. RAG is designed for semantic similarity search over unstructured text. This is structured tabular data where users need exact aggregate answers (sums, counts, rankings). Text-to-SQL is the correct pattern here.

**Static frontend served by FastAPI** — The frontend (HTML, CSS, vanilla JS) is served as static files directly by FastAPI. No build step, no Node.js dependency. No separate frontend server in production. Simplifies deployment to a single process.

## UX Decisions for Non-Technical Users

**Welcome screen with starter questions** — New users see 6 concrete example questions ("Which agencies spent the most?", "Top 10 vendors by total payments"). This solves the blank-prompt problem — non-technical users often don't know what's possible to ask. Each suggestion is a one-click action.

**Follow-up suggestions after every answer** — After each response, the system suggests 4 natural next questions. This turns exploration into a guided conversation rather than requiring the user to formulate queries from scratch. A councilmember asking "Where did the money go?" gets led toward "Which vendors in that category?" without needing to know the data schema.

**Plain-English narration over raw tables** — The primary response is always a narrative sentence ("The Department of Transportation spent $2.1B, followed by..."), not a data dump. Tables and charts appear below as supporting evidence. This matches how non-technical users consume information — conclusion first, data second.

**SQL hidden by default** — SQL exists behind a toggle for transparency and trust ("Show SQL"), but it never appears unless explicitly requested. This satisfies the constraint that SQL must not be visible to the default user.

**Error messages in plain English** — When a query fails, the LLM explains what went wrong in non-technical language and suggests how to rephrase, rather than showing a stack trace.

## What Would Break Before Production

**Security** — The current text-to-SQL pipeline sends user input directly to the LLM for SQL generation. In production: parameterized query validation, SQL injection guardrails (allowlisted operations, row-level security), and rate limiting per user.

**Multi-tenancy** — Single DuckDB instance, no auth, no user isolation. Production needs authentication, per-tenant data isolation, and connection pooling (likely Postgres + read replicas instead of DuckDB).

**Cost & latency** — Three LLM calls per question at ~$0.01-0.03 each. At scale: response caching for common questions, streaming responses, and potentially a fine-tuned smaller model for SQL generation to reduce cost and latency.

**Observability** — The JSONL logger captures every LLM call (input, output, latency, model, errors) for governance compliance. In production, this ships to a structured log store (Langfuse, Datadog) with alerting on error rates, latency p95, and SQL failure rates.

**Data freshness** — Currently loads a static CSV at startup. Production needs an ingestion pipeline (scheduled ETL or CDC) and handles schema evolution when columns change between fiscal years.

**Testing** — No test suite. Production needs: unit tests for SQL generation edge cases, integration tests against known question→answer pairs, and regression tests for LLM prompt changes.

## AI Governance & Logging

Every LLM interaction is logged to `logs/llm_calls.jsonl` with:
- Timestamp, call type (sql_generation | result_narration | followup_generation | error_explanation)
- Full user question, full system prompt, user prompt sent to the model
- Model response, generated SQL, row count, latency
- Any errors encountered

This satisfies the enterprise B2B governance requirement. In production, these logs would feed into an observability platform for audit trails, cost tracking, and prompt regression detection.

## AI usage

**1. Architeture Desicion**
  
  Asked Claude to decide the best architecture for this. It returned DuckDB, which aligned with what I already had in
  mind as the right fit for in-process analytical queries on a flat CSV as I have experience doing this before.

  **2. Three LLM calls vs. one**
  Asked Claude to generate SQL, narrate results, and suggest follow-ups in a single call. Output quality dropped as the
   narration instructions bled into the SQL focus. Rejected the single-call approach and split into three calls with
  separate, task-specific system prompts. Is slower but produces noticeably better SQL and more natural follow-ups.

  **3. Confidence metadata on SQL generation**
  Claude initially returned plain SQL. I asked it to also return confidence level and active filters so the UI could
  surface transparency cues. It gave a verbose JSON response. I tightened the schema to exactly four fields (`sql`,
  `confidence`, `confidence_reason`, `filters`) with a strict format instruction, and added a fallback parser so plain
   SQL still works if JSON parsing fails.

## Stack

| Layer | Technology | Why |
|-------|-----------|-----|
| Data | DuckDB | In-process OLAP, zero config, handles large CSVs natively |
| Backend | FastAPI + Python | Async, fast, minimal boilerplate for an API layer |
| LLM | Claude (Anthropic API) | Strong SQL generation, good instruction following for narration |
| Frontend | HTML + CSS + JavaScript | Zero build step, no toolchain, served directly by FastAPI |
| Charts | Chart.js (CDN) | Lightweight, auto-renders bar charts for numeric results |

## File Structure

```
backend/
  main.py        — FastAPI app, query endpoint, serves frontend
  llm.py         — All LLM calls (SQL gen, narration, follow-ups, error explanation)
  schema.py      — Builds the schema context prompt from the actual data
  logger.py      — Governance logging for every LLM interaction
frontend/
  index.html   — App shell, welcome screen, input bar
  app.js       — Chat logic, API calls, DOM rendering, Chart.js integration
  style.css    — All styles (dark theme, glassmorphism, responsive)
```
