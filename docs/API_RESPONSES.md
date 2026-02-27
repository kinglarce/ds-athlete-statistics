# HYROX API – Endpoints and Expected Responses

Base URL: `http://localhost:8000` (or your deployed host)

---

## Health & Verification


| Method | Path      | Status | Response                                        |
| ------ | --------- | ------ | ----------------------------------------------- |
| GET    | `/`       | 200    | `{"status":"ok","message":"HYROX API running"}` |
| GET    | `/health` | 200    | Same as above                                   |


Use these to confirm the API is running before calling other endpoints.

---

## Sync & Ingest


| Method | Path                  | Status | Response                                                                                                                                                                     |
| ------ | --------------------- | ------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/sync/ingest/status` | 200    | `{"status":"ready"|"pending","osaka_unified_exists":bool,"athlete_cleaned_exists":bool,"message":"..."}`                                                                     |
| POST   | `/sync/process`      | 200    | Step 1: Clean data → data/processed (osaka_unified.csv, athlete_cleaned.csv)                                                                                                 |
| POST   | `/sync/db`            | 200    | Step 2: Sync processed to PostgreSQL + warm Redis                                                                                                                            |
| POST   | `/sync/ingest`       | 200    | Full pipeline: process + db (backward compatible)                                                                                                                            |
| POST   | `/sync/ingest`        | 500    | `{"detail":"<stderr if ingest fails>"}`                                                                                                                                      |
| POST   | `/sync/reset`         | 200    | `{"status":"ok","confirmed":true,"removed":["osaka_unified.csv","athlete_cleaned.csv"],"removed_count":2,"message":"Data reset complete. Run POST /sync/ingest to reload."}` |
| POST   | `/sync`               | 200    | File upload (osaka_file + kaggle_file multipart). Use `/docs` to test.                                                                                                       |


**Important:** `POST /sync/reset` must use **POST**, not GET. Using GET returns 405 Method Not Allowed. A 404 usually means the path is wrong or the server is running old code.

---

## Readiness


| Method | Path                      | Status | Response                                                                                                                                                                                      |
| ------ | ------------------------- | ------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| GET    | `/readiness/{bib}`        | 200    | `{"bib":"90001","athlete_id":"90001","race_readiness_score":100,"verdict":"Race Ready","station_readiness_by_athlete":{...},...}` — includes `station_readiness_by_athlete` (per-station pts) |
| GET    | `/readiness/{bib}`        | 404    | `{"detail":"Athlete not found"}`                                                                                                                                                              |
| GET    | `/readiness/scatter-data` | 200    | `{"data":[{"athlete_id":"...","deadlift_1rm_kg":185,"sled_push_seconds":72,...}]}`                                                                                                            |
| GET    | `/readiness/breakdown`    | 200    | `{"data":[{...}]}` – full metrics for all athletes                                                                                                                                            |
| GET    | `/readiness/top10`        | 200    | `{"athletes":[{...}]}` – top 10 strength transfer                                                                                                                                             |


---

## Reports & Other


| Method | Path                     | Status | Response                                                                         |
| ------ | ------------------------ | ------ | -------------------------------------------------------------------------------- |
| GET    | `/generate-report/{bib}` | 200    | PDF file download                                                                |
| GET    | `/generate-report/{bib}` | 404    | `{"detail":"Athlete not found"}`                                                 |
| GET    | `/leaderboard`           | 200    | `{"leaderboard":[...]}` or `{"leaderboard":[],"message":"Run POST /sync first"}` |
| GET    | `/correlation-data`      | 200    | `{"data":[...]}`                                                                 |
| GET    | `/athlete/{athlete_id}`  | 200    | Athlete gaps data                                                                |
| GET    | `/athlete/{athlete_id}`  | 404    | `{"detail":"Athlete not found"}`                                                 |


---

## Interactive Docs

- **Swagger UI:** `http://localhost:8000/docs` – try all endpoints interactively
- **ReDoc:** `http://localhost:8000/redoc` – alternative API documentation
- **OpenAPI JSON:** `http://localhost:8000/openapi.json`

## Common Errors


| Status                    | Cause                                                                                                                                            |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| 404 Not Found             | Wrong path (e.g. typo in `/sync/reset`), or server running outdated code. Rebuild Docker: `docker compose build api && docker compose up -d api` |
| 405 Method Not Allowed    | Wrong HTTP method (e.g. GET instead of POST for `/sync/reset`)                                                                                   |
| 500 Internal Server Error | Ingest script failure, or missing dependencies                                                                                                   |
| Docs blank / not loading  | API failed to start (check container logs: `docker compose logs api`). Ensure PostgreSQL and Redis are running.                                  |


