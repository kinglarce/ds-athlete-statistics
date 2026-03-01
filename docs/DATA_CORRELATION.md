# Data Correlation: Previous Race ↔ Gym Benchmarks

## How the datasets join

| Source | Key | Example |
|--------|-----|---------|
| **Previous race** | `EMAIL` | athlete@example.com |
| **Gym benchmarks** | `email` | Any `*_athlete_benchmarks.csv` in data/sources/ |

**File layout:** Source files live in `data/sources/`. Processed output (`{race}_unified.csv`, `athlete_cleaned.csv`) is written to `data/processed/`.

**Race-agnostic:** Set `RACE_NAME` (default: osaka) for file discovery. Participants: `Participants in Workout {race} Day 1-3.xlsx`. Flag: `{race} - Flag Mailing List.xlsx`.

**Gym-agnostic:** Gym benchmark files are auto-discovered via `BENCHMARK_GLOB` (default: `*_athlete_benchmarks.csv`). Add `mygym_athlete_benchmarks.csv` to support a new gym – no code changes.

**Improving correlation:** Run `python scripts/update_osaka_emails.py` (or `RACE_NAME=bangkok python scripts/update_osaka_emails.py`) to replace Flag entries that don't match benchmarks with sample emails from the benchmark pool.

**Join:** `email` (normalized, lowercased) – correlates training benchmarks to athletes.

## Flow

1. **Previous race** (Participants Day 1-3 or Flag Mailing List)
   - Bib = `START_NO_TEXT`
   - Email = `EMAIL`
   - Finish time = `FINISHNET`
   - Division = sheet name

2. **Gym benchmarks** (`*_athlete_benchmarks.csv`)
   - Required: `email`, `1rm_deadlift_kg`, `5k_run_time_min`
   - Optional: `max_burpees_60s`, `2k_row_time_min`, `wall_ball_unbroken`, `experience_level`, station-specific columns

3. **Ingest** merges previous race with all discovered gym files on `email`
   - Adds `gym` column for comparison
   - If no match → extends with round-robin from combined benchmarks

## Adding a new gym

Create `data/sources/{gym_name}_athlete_benchmarks.csv`:

```csv
email,1rm_deadlift_kg,5k_run_time_min,max_burpees_60s,2k_row_time_min,wall_ball_unbroken,experience_level,wall_ball_weight_kg,barbell_weight_kg
athlete@example.com,150,22:30,25,08:00,45,Advanced,9,20
```

The `email` column must match the previous race `EMAIL` (case-insensitive).
