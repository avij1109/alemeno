# AI-Powered Transaction Processing Pipeline

A backend system that accepts a CSV of raw financial transactions, processes it
asynchronously through a job queue, uses an LLM to classify transactions and flag
anomalies, and generates a structured summary report retrievable via a polling API.

## Stack

- **API:** FastAPI
- **Database:** PostgreSQL (via SQLAlchemy)
- **Job Queue:** Celery + Redis
- **LLM:** Groq (`llama-3.3-70b-versatile`, free tier) via the `groq` SDK
- **Containerisation:** Docker + Docker Compose

## Architecture

```
            ┌─────────────┐
  client ── │   FastAPI   │──▶ saves file, creates Job row, enqueues task
            │   (api)     │◀── polls /status and /results from Postgres
            └──────┬──────┘
                   │ enqueue (Redis)
                   ▼
            ┌─────────────┐
            │   Celery    │──▶ runs the full pipeline:
            │  (worker)   │     clean → anomaly-detect → LLM classify →
            └──────┬──────┘     LLM narrative summary → persist
                   │
                   ▼
            ┌─────────────┐
            │ PostgreSQL  │  Job / Transaction / JobSummary tables
            └─────────────┘
```

`POST /jobs/upload` returns a `job_id` immediately. The actual processing
(cleaning, anomaly detection, two LLM calls) happens in a separate Celery
worker process, so the HTTP request never blocks on the LLM.

## Setup

This requires only Docker and Docker Compose — no manual installation of
Python, Postgres, or Redis.

1. Clone the repo and `cd` into it.
2. Create a `.env` file in the project root with your free Groq API key
   (get one at [console.groq.com/keys](https://console.groq.com/keys), no card required):

   ```
   GROQ_API_KEY=your-key-here
   ```

3. Start everything with one command:

   ```bash
   docker compose up --build
   ```

   First run takes a couple of minutes (pulling base images, installing
   dependencies). Postgres and Redis start first; the API and worker wait
   for both to be healthy before starting.

The API is then available at `http://localhost:8000`. Interactive API docs
(Swagger UI) are at `http://localhost:8000/docs`.

## API Endpoints

### `POST /jobs/upload`
Upload a CSV file. Returns a `job_id` immediately; processing happens
in the background.

```bash
curl -X POST http://localhost:8000/jobs/upload \
  -F "file=@transactions.csv"
```
```json
{"job_id": 1}
```

### `GET /jobs/{job_id}/status`
Check job status: `queued`, `processing`, `completed`, or `failed`.

```bash
curl http://localhost:8000/jobs/1/status
```
```json
{
  "job_id": 1,
  "status": "completed",
  "row_count_raw": 95,
  "row_count_clean": 85,
  "error_message": null,
  "created_at": "2026-06-25T13:17:28"
}
```

### `GET /jobs/{job_id}/results`
Full structured output once the job is completed: cleaned transactions,
flagged anomalies, and the LLM-generated narrative summary.

```bash
curl http://localhost:8000/jobs/1/results
```

### `GET /jobs`
List all jobs.

```bash
curl http://localhost:8000/jobs
```

## Processing Pipeline

Each uploaded CSV goes through, in order:

1. **Data cleaning** — normalises dates to ISO 8601 (handles `DD-MM-YYYY`,
   `YYYY/MM/DD`, and already-ISO formats), strips `$` from amounts, uppercases
   currency/status, fills missing categories with `Uncategorised`, generates
   IDs for blank `txn_id` rows, and removes exact duplicate rows.
2. **Anomaly detection** — flags transactions where `amount` exceeds 3x the
   account's median amount, and flags USD transactions on domestic-only
   merchants (Swiggy, Ola, IRCTC).
3. **LLM classification** — batches all `Uncategorised` rows into a single
   Groq call (not one call per row) to assign a category.
4. **LLM narrative summary** — Python computes the real numbers (totals by
   currency, top 3 merchants, anomaly count); a single Groq call writes a
   short narrative and assesses `risk_level` from those numbers, so the LLM
   never has to (and can't) hallucinate the statistics.
5. **Retry logic** — both LLM calls are wrapped in exponential-backoff retry
   (up to 3 attempts). If all retries fail, that step is marked `llm_failed`
   and the job still completes rather than crashing entirely.

> **Note on LLM provider:** development started against Gemini
> (`gemini-2.5-flash`), and the retry/`llm_failed` logic above was verified
> live against real `429` quota-exhaustion errors from Gemini's free tier.
> The final build uses Groq instead, purely because its free tier has more
> headroom for iterative testing — the integration code (prompting, batching,
> JSON parsing, retry wrapper) is provider-agnostic and required only a
> two-function swap (`app/llm.py`, `app/summary.py`) to switch.

## Local Development (without Docker)

For iterating on individual pieces without rebuilding containers, each
pipeline stage is also a standalone, importable module under `app/`
(`clean.py`, `anomaly.py`, `llm.py`, `summary.py`, `retry.py`), runnable
directly against a local Postgres instance via:

```bash
python -m app.pipeline
```

`DATABASE_URL` and `REDIS_URL` both fall back to `localhost` defaults if
not set, so this works against a locally running Postgres/Redis without
any code changes.