# HYROX Data Science Pipeline

A data pipeline for HYROX APAC that turns raw event logs into professional athlete insights. Demo for APAC Manager: predict race readiness for Bangkok.

## Architecture

| Component | Purpose |
|-----------|---------|
| **FastAPI** | API for readiness lookup and data sync |
| **PostgreSQL** | Store cleaned athlete data (optional) |
| **Redis** | Cache leaderboard, top 10 Strength Transfer, and staged athletes for low latency |
| **Streamlit** | Scatter plot: Deadlift vs Sled Push (`ui.py`) |

### Technology Stack — What Each Is Used For

| Technology | Role in This Project |
|------------|----------------------|
| **FastAPI** | Backend API that serves all data. Handles ingest (`POST /sync/ingest`), readiness lookup (`GET /readiness/{bib}`), leaderboard, top 10, scatter data, PDF reports. Reads from CSV files, PostgreSQL, and Redis. |
| **PostgreSQL** | Persistent database for athlete records. After ingest, cleaned data is synced into the `athletes` table. Used as a fallback when Redis is empty and for staged-athlete data. Optional: the pipeline can run with CSV-only if DB is unavailable. |
| **Redis** | In-memory cache for hot data (leaderboard, top 10, staged athletes). After ingest, the API warms Redis so GET requests are fast without recomputing or querying the DB. Keys expire after 1 hour (TTL). |
| **Streamlit** | Web UI at `http://localhost:8501`. Renders charts (readiness breakdown, strength scatter, endurance, running, etc.) and calls the FastAPI backend for data. No direct DB/Redis access — everything goes through the API. |
| **pgweb** | Browser-based PostgreSQL client at `http://localhost:8081`. Lets you inspect tables (e.g. `athletes`) without a local DB tool. |
| **redis-commander** | Browser-based Redis client at `http://localhost:8082`. Lets you browse keys and values (e.g. `hyrox:osaka_day1:leaderboard`) without redis-cli. |
| **ingest** | One-off job (run via `docker compose --profile tools run ingest`). Loads Excel/CSV files, cleans data, writes to `data/processed/`. Not part of the main `docker compose up -d` stack. |

### Redis Cache Flow

Redis is used as a **read-through cache** so the API can serve readiness data without recomputing or querying the DB on every request.

**Cache keys:**

| Key | Purpose | TTL |
|-----|---------|-----|
| `hyrox:osaka_day1:leaderboard` | Full readiness leaderboard (athlete_id, score, verdict, gym) | 1 hour |
| `hyrox:top10_strength_transfer` | Top 10 athletes by strength transfer score | 1 hour |
| `hyrox:athletes:staged` | All athletes from DB (fallback when processed data is empty) | 1 hour |

**Data flow:**

```
                    POST /sync/ingest
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│  Ingest → DB Sync → warm_redis_cache()                   │
└─────────────────────────────────────────────────────────┘
                            │
            ┌───────────────┼───────────────┐
            ▼               ▼               ▼
      ┌──────────┐   ┌──────────┐   ┌──────────────┐
      │ Leader-  │   │  Top 10  │   │   Staged     │
      │ board    │   │ Strength │   │   Athletes   │
      └──────────┘   └──────────┘   └──────────────┘
            │               │               │
            └───────────────┼───────────────┘
                            │
                            ▼
                    Redis (in-memory)
                            │
            ┌───────────────┼───────────────┐
            ▼               ▼               ▼
      GET /breakdown   GET /top10    GET /athletes/staged
      GET /leaderboard
```

**Data flow: retrieving data from Streamlit**

```
  User opens http://localhost:8501
              │
              ▼
  ┌─────────────────────────────────────────────────────────┐
  │  Streamlit (ui.py)                                       │
  │  Tabs: Readiness, Strength, Endurance, Running, etc.      │
  └─────────────────────────────────────────────────────────┘
              │
              │  HTTP GET (API_BASE = http://api:8000)
              │
    ┌─────────┼─────────┬─────────────┬──────────────────┐
    ▼         ▼         ▼             ▼                  ▼
/breakdown  /scatter   /top10   /readiness/{bib}   /station-by-gym
/debug/cache
    │         │         │             │                  │
    └─────────┴─────────┴─────────────┴──────────────────┘
              │
              ▼
  ┌─────────────────────────────────────────────────────────┐
  │  FastAPI (api:8000)                                      │
  │  Resolves from: processed CSV → Redis → PostgreSQL       │
  └─────────────────────────────────────────────────────────┘
              │
    ┌─────────┼─────────┐
    ▼         ▼         ▼
  CSV      Redis    PostgreSQL
(data/     (cache)   (athletes)
processed)
```

| Streamlit tab / action | API endpoint | Data source |
|------------------------|--------------|-------------|
| Readiness Breakdown | `GET /readiness/breakdown` | Processed → Redis leaderboard → DB |
| Strength scatter | `GET /readiness/scatter-data` | Processed CSV |
| Top 10 | `GET /readiness/top10` | Redis → processed |
| Lookup by bib | `GET /readiness/{bib}` | Processed → Redis → DB |
| Station by gym | `GET /readiness/station-by-gym` | Processed |
| Cache tab | `GET /debug/cache` | Redis |

**Cache population:** After `POST /sync/ingest`, `warm_redis_cache()` fills all three keys from processed data and the DB.

**Redis commands**
`docker exec -it hyrox_redis redis-cli`
```
KEYS hyrox:*
GET hyrox:osaka_day1:leaderboard
TTL hyrox:osaka_day1:leaderboard
```

**Cache reads:**

| Endpoint | Behavior |
|----------|----------|
| `GET /readiness/breakdown` | Uses processed data if available; otherwise Redis leaderboard → staged → DB |
| `GET /readiness/top10` | Reads from Redis first; falls back to compute from processed data |
| `GET /athletes/staged` | Returns staged athletes from Redis |
| `GET /leaderboard` | Returns leaderboard from Redis |

**Cache invalidation:** `POST /sync/reset` clears all keys; entries also expire via TTL.

**Viewing the cache:**

| Method | How |
|--------|-----|
| **Streamlit** | Open the **Cache** tab at `http://localhost:8501` — shows keys, counts, TTLs, and sample data |
| **API** | `GET /debug/cache` — returns JSON with all keys, counts, TTLs, and sample entries |
| **Redis CLI** | `docker exec -it hyrox_redis redis-cli` then `KEYS hyrox:*` and `GET hyrox:osaka_day1:leaderboard` |
| **Redis Commander** | Web UI at `http://localhost:8082` (included in `docker compose up -d`) |
| **Redis GUI** | Connect RedisInsight or Another Redis Desktop Manager to `localhost:6379` |

## Data Loaders

**Correlation:** Osaka race data joins with gym benchmarks on the `email` column. To improve correlation (so more athletes get gym attribution), run:

```bash
python scripts/update_osaka_emails.py
```

This updates `Osaka - Flag Mailing List.xlsx` so entries match gym benchmark files. Use sample addresses (e.g. `athlete@example.com`) in benchmark CSVs. A backup is saved as `Osaka - Flag Mailing List.backup.xlsx`.

Source files live in `data/sources/`. Create the folder and place:

| Source | Format |
|--------|--------|
| Participants in Workout Osaka Day 1.xlsx | Excel or `-SQL.csv` |
| Participants in Workout Osaka Day 2.xlsx | Excel or `-SQL.csv` |
| Participants in Workout Osaka Day 3.xlsx | Excel or `-SQL.csv` |
| Osaka - Flag Mailing List.xlsx | Excel (fallback when Day files lack per-athlete data) |
| Kaggle_Benchmarks.csv | CSV |
| arcanys_athlete_benchmarks.csv | CSV |
| subtero_athlete_benchmarks.csv | CSV |
| subtero_underground_athlete_benchmarks.csv | CSV (includes ski_erg, sled_push, sled_pull, burpees_broad_jump, row_1000m) |
| ethos_athlete_benchmarks.csv | CSV |
| lokal_active_athlete_benchmarks.csv | CSV |

## Cleaning & Anonymization

- **Mask names** using `Athlete_ID` derived from bib number (e.g. `ATHLETE_090001`)
- **Convert timing columns** to total seconds (HH:MM:SS, MM:SS, etc.)

## Strength Transfer Engine

- **Join** Osaka race logs with Kaggle benchmarks on `athlete_id` (bib)
- **Strength_Transfer_Score** = (Osaka Sled Push Time) / (Kaggle 1RM Deadlift)
- Lower score = more efficient strength transfer

## Readiness Logic

**Race Ready** if:
1. Strength Transfer score < 0.8
2. Running pace consistent across Osaka Day 1, 2, 3 (CV < 5%)

## Quick Start

### 1. Start Infrastructure

```bash
docker compose up -d postgres redis
```

### 2. Run the API

**Option A: Local** (requires .venv and deps)

```bash
python -m venv .venv && source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

**Option B: Docker** (API + Streamlit)

```bash
docker compose up -d
```

This starts: API (port 8000), Streamlit (port 8501), PostgreSQL, Redis, pgweb (port 8081), redis-commander (port 8082).

**Option C: Run ingest in Docker** (one-off)

```bash
docker compose --profile tools run ingest
```

**Option D: Run Streamlit only** (when API is already running)

```bash
docker compose up -d streamlit
```

### 3. Run Ingest

**Local:**
```bash
python scripts/ingest_data.py
```

**Docker:**
```bash
docker compose --profile tools run ingest
```

**Via API** (when API is running):

Full pipeline (process + db):
```bash
curl -X POST "http://localhost:8000/sync/ingest"
```

Or step by step:
```bash
curl -X POST "http://localhost:8000/sync/process"   # 1. Clean data → data/processed
curl -X POST "http://localhost:8000/sync/db"       # 2. Sync to DB + warm Redis
```

### 4. Readiness Lookup

```bash
curl "http://localhost:8000/readiness/90001"
```

### 5. Streamlit UI

**Local:**
```bash
streamlit run ui.py
```

**Docker:** (included when you run `docker compose up -d`)
```bash
docker compose up -d streamlit
```

Open `http://localhost:8501` for scatter plot (Deadlift vs Sled Push) and readiness lookup.

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/sync/process` | Step 1: Clean source data → data/processed (osaka_unified.csv, athlete_cleaned.csv) |
| POST | `/sync/db` | Step 2: Sync processed to PostgreSQL + warm Redis |
| POST | `/sync/ingest` | Full pipeline: process + db (backward compatible) |
| POST | `/sync/reset` | Clear processed data and Redis cache |
| GET | `/readiness/{bib}` | Return Race Ready verdict |
| GET | `/readiness/breakdown` | Full readiness metrics for all athletes (Redis) |
| GET | `/readiness/scatter-data` | Deadlift vs Sled Push for scatter plot |
| GET | `/readiness/top10` | Top 10 Strength Transfer athletes (Redis cache) |
| GET | `/leaderboard` | Osaka Day 1 leaderboard (Redis) |
| GET | `/athletes/staged` | Staged athletes from DB (Redis) |
| GET | `/debug/cache` | Inspect Redis cache (keys, TTLs, counts, sample data) |
| GET | `/generate-report/{bib}` | Generate PDF report, save to /reports |
| POST | `/sync` | Legacy: upload files for DB sync |
| GET | `/athlete/{id}` | Legacy: athlete gaps from DB |

## Scaling to 18,000 Athletes in Bangkok

This pipeline helps HYROX APAC scale to Bangkok by:

1. **Automated Ingestion** – Bulk upload race results and training benchmarks via `/sync`
2. **Anonymization** – GDPR-friendly athlete handling for analytics
3. **Low-Latency Leaderboards** – Redis caching for real-time Osaka Day 1 rankings
4. **Readiness Scoring** – Objective metrics (Aerobic Efficiency, Strength Transfer) to prioritize athlete support
5. **Visualization** – Streamlit charts for coaches and operations to identify gaps and trends

## Data File Formats

### Osaka (Excel or CSV)

| Column | Example |
|--------|---------|
| Athlete ID | 1 |
| Name | Alice Smith |
| Finish Time | 1:15:30 or 75:30 |
| Sled Push (sec) | 95 |

### Kaggle Benchmarks (CSV)

| Column | Example |
|--------|---------|
| athlete_id | **90001** (must match Osaka bib) |
| 1rm_deadlift_kg | 185 |
| 5k_run_time | 19:45 or 22.5 |
| wall_ball_unbroken | 60 |

**Correlation:** `athlete_id` = bib from Osaka (`START_NO_TEXT`). See `docs/DATA_CORRELATION.md`.

## Environment Variables

Copy `.env.example` to `.env` before first run:

```bash
cp .env.example .env
```

Edit `.env` and set `POSTGRES_PASSWORD` (and optionally `POSTGRES_USER`, `POSTGRES_DB`). Docker Compose loads `.env` for variable substitution. For local `uvicorn`, the app reads `DATABASE_URL` and `REDIS_URL` from `.env`.

- `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` – PostgreSQL credentials
- `DATABASE_URL` – Full connection string (for local runs)
- `REDIS_URL` – Redis connection string

## Project Structure

```
ds-fitness-analysis/
├── app/
│   ├── main.py              # FastAPI app & endpoints
│   ├── strength_transfer.py # Strength Transfer Engine
│   ├── readiness_service.py # Readiness verdict & cache
│   ├── redis_client.py      # Redis cache (top 10)
│   └── ...
├── scripts/
│   └── ingest_data.py      # Data loaders (Osaka Day 1-3, Kaggle)
├── ui.py                    # Streamlit scatter plot
├── data/
│   ├── processed/           # osaka_unified.csv, athlete_cleaned.csv
│   └── ...
├── docker-compose.yml
└── requirements.txt
```
