# HYROX Pipeline – Step-by-Step Guide

End-to-end workflow: file setup → ingest → clean → compare → visualize.

---

## Prerequisites

- Docker & Docker Compose
- `.env` file (copy from `.env.example` and set `POSTGRES_PASSWORD` for production)
- Data files in `data/sources/`:
  - `Participants in Workout Osaka Day 1.xlsx` (or Day 2, 3)
  - `Osaka - Flag Mailing List.xlsx` (used when Participants have no per-athlete data)
  - Gym benchmark CSVs (arcanys, subtero, ethos, etc.)

---

## Step 1: Start Infrastructure

```bash
docker compose up -d
```

Starts:

- **PostgreSQL** (port 5432)
- **Redis** (port 6379)
- **API** (port 8000)
- **Streamlit** (port 8501)
- **pgweb** (port 8081)
- **redis-commander** (port 8082)

Check containers:

```bash
docker ps
```

**Verify API & docs:**

- Health: `curl http://localhost:8000/health`
- Swagger UI: http://localhost:8000/docs (interactive API docs)
- ReDoc: http://localhost:8000/redoc

If `/docs` is blank or endpoints return 404, rebuild: `docker compose build api && docker compose up -d api`

---

## Step 2: Verify Data Files

Ensure source files exist in `data/sources/`:

```bash
ls -la data/sources/
# Osaka: Participants in Workout Osaka Day 1.xlsx (or 2, 3), Osaka - Flag Mailing List.xlsx
# Gym benchmarks: arcanys, subtero, subtero_underground, ethos, lokal_active
```

**Gym benchmark files** must include:

- `email` (correlates to previous race; use athlete@example.com in samples)
- `1rm_deadlift_kg`
- `5k_run_time_min` (or `5k_run_time`)
- `wall_ball_unbroken` (optional)

**HYROX station benchmarks** (optional; used for per-station scoring, 12.5 pts each, 100 total):

| Station | Column(s) | Good threshold |
|---------|-----------|----------------|
| Ski Erg | `ski_erg_sec`, `ski_erg_1000m_time` | < 4:30 |
| Sled Push | `sled_push_sec` | < 3:00 |
| Sled Pull | `sled_pull_sec` | < 3:00 |
| Burpees Broad Jump | `burpees_broad_jump_sec`, or `max_burpees_60s` as proxy | < 4:00 or > 25 reps |
| Row | `row_1000m_sec`, or `2k_row_time_min` scaled | < 4:20 |
| Farmers Carry | `farmers_carry_sec` | < 2:00 |
| Lunges | `lunges_sec` | < 3:00 |
| Wall Ball | `wall_ball_unbroken` | > 40 reps |

Race Ready if total station score > 75.

**Scoring details:** See [docs/SCORING.md](docs/SCORING.md) for full explanation of the scoring system and basis.

---

## Step 3: Check Ingest Status

```bash
curl "http://localhost:8000/sync/ingest/status"
```

Or use `hyrox.http` → `GET /sync/ingest/status`.

- `"status": "pending"` → no processed data yet
- `"status": "ready"` → processed data exists

---

## Step 4: Clean Up (Reset) Before Re-ingesting

If you want a fresh run:

```bash
curl -X POST "http://localhost:8000/sync/reset"
```

Or use `hyrox.http` → `POST /sync/reset`.

This removes:

- `data/processed/osaka_unified.csv`
- `data/processed/athlete_cleaned.csv`
- In-memory readiness cache

---

## Step 5: Run Ingest (Load & Clean)

**Option A – Local**

```bash
python scripts/ingest_data.py
```

**Option B – Docker**

```bash
docker compose --profile tools run ingest
```

**Option C – API**

```bash
# Full pipeline (process + db):
curl -X POST "http://localhost:8000/sync/ingest"

# Or step-by-step:
curl -X POST "http://localhost:8000/sync/process"   # 1. Clean → data/processed
curl -X POST "http://localhost:8000/sync/db"       # 2. Sync to DB + Redis
```

Or use `hyrox.http` → `POST /sync/ingest` (or `POST /sync/process`, `POST /sync/db`).

What happens:

1. Loads Osaka Day 1–3 (Excel or CSV)
2. Loads Kaggle_Benchmarks.csv
3. Anonymizes names (Athlete_ID from bib)
4. Converts times to seconds
5. Joins Osaka + Kaggle
6. Computes sled push
7. Writes `data/processed/osaka_unified.csv` and `athlete_cleaned.csv`

When done:

**200 OK** → ingest finished

**500** → check logs (e.g. `docker logs hyrox_api`)

---

## Step 6: Verify Ingest Status

```bash
curl "http://localhost:8000/sync/ingest/status"
```

Expect `"status": "ready"`.

---

## Step 7: Compare & Query Readiness

**Single athlete**

```bash
curl "http://localhost:8000/readiness/90001"
```

Or use `hyrox.http` → `GET /readiness/90001`.

**Top 10 Strength Transfer**

```bash
curl "http://localhost:8000/readiness/top10"
```

**Scatter data** (for Deadlift vs Sled Push chart)

```bash
curl "http://localhost:8000/readiness/scatter-data"
```

Returns JSON with `athlete_id`, `deadlift_1rm_kg`, `sled_push_seconds`, `day` for each athlete. Used by the Streamlit scatter plot: X-axis = deadlift strength (kg), Y-axis = sled push time (sec). Lower-right points = stronger + faster sled = better strength transfer.

---

## Step 8: Visualize

### 8a. Streamlit UI (Deadlift vs Sled Push)

Open: **http://localhost:8501**

- Tabs: Scatter, Readiness Lookup, Top 10
- Enter bib to see verdict
- Scatter plot: Deadlift vs Sled Push across Osaka Day 1–3

### 8b. pgweb (PostgreSQL)

Open: **http://localhost:8081**

- Connect to: `postgres` (host: postgres, port: 5432)

If pgweb connects manually, use values from `.env` (copy from `.env.example`):

- Host: `postgres`
- Port: `5432`
- User: from `POSTGRES_USER`
- Password: from `POSTGRES_PASSWORD`
- Database: from `POSTGRES_DB`

Use pgweb to browse tables (e.g. `athletes` if you use POST /sync).

### 8c. redis-commander (Redis)

Open: **http://localhost:8082**

Browse Redis keys (e.g. `hyrox:osaka_day1:leaderboard`, `hyrox:top10_strength_transfer`, `hyrox:athletes:staged`). Keys are populated after `POST /sync/ingest`.

### 8d. API Docs

Open: **http://localhost:8000/docs**

FastAPI Swagger UI for all endpoints.

---

## Step 9: Generate PDF Report

```bash
curl -O -J "http://localhost:8000/generate-report/90001"
```

Or use `hyrox.http` → `GET /generate-report/90001`.

PDF saved in `reports/`.

---

## Quick Reference Cheat Sheet

| Step | Command | URL |
|------|---------|-----|
| Start all | `docker compose up -d` | — |
| Check ingest status | `curl localhost:8000/sync/ingest/status` | http://localhost:8000/sync/ingest/status |
| Reset data | `curl -X POST localhost:8000/sync/reset` | — |
| Run ingest | `curl -X POST localhost:8000/sync/ingest` | — |
| Readiness lookup | `curl localhost:8000/readiness/90001` | http://localhost:8000/readiness/90001 |
| Streamlit | — | http://localhost:8501 |
| pgweb | — | http://localhost:8081 |
| redis-commander | — | http://localhost:8082 |
| API docs | — | http://localhost:8000/docs |

---

## Stop & Clean Up

```bash
docker compose down
```

To remove volumes:

```bash
docker compose down -v
```
