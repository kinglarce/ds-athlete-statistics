# Data Correlation: Previous Race ↔ Gym Benchmarks

## How the datasets join

| Source | Key | Example |
|--------|-----|---------|
| **Previous race (Osaka)** | `EMAIL` | athlete@example.com, athlete2@example.com |
| **arcanys_athlete_benchmarks.csv** | `email` | Arcanys gym athletes |
| **subtero_athlete_benchmarks.csv** | `email` | Subtero gym athletes |
| **subtero_underground_athlete_benchmarks.csv** | `email` | Subtero Underground gym athletes (includes station-specific columns) |
| **ethos_athlete_benchmarks.csv** | `email` | Ethos gym athletes |
| **lokal_active_athlete_benchmarks.csv** | `email` | Lokal Active gym athletes |

**File layout:** Source files (benchmarks, Osaka Excel/CSV) live in `data/sources/`. Processed output (osaka_unified.csv, athlete_cleaned.csv) is written to `data/processed/`.

**Improving correlation:** Run `python scripts/update_osaka_emails.py` to replace Osaka Flag Mailing List entries that don't match benchmarks with sample emails from the benchmark pool. This ensures more athletes get gym attribution and realistic readiness scores.

**Join:** `email` (normalized, lowercased) – correlates training benchmarks to athletes. Each athlete is attributed to one gym (Arcanys or Subtero) for comparison.

## Flow

1. **Previous race (Osaka)** (`Osaka - Flag Mailing List.xlsx`): Per-athlete race data
   - Bib = `START_NO_TEXT` (e.g. 90001)
   - Email = `EMAIL` (e.g. athlete@example.com)
   - Finish time = `FINISHNET` (e.g. 01:02:56)
   - Division = sheet name (e.g. DOUBLES WOMEN)

2. **Gym benchmarks**
   - **arcanys_athlete_benchmarks.csv**: Arcanys gym athletes
   - **subtero_athlete_benchmarks.csv**: Subtero gym athletes
   - Both: `email`, `1rm_deadlift_kg`, `5k_run_time_min`, `max_burpees_60s`, `2k_row_time_min`, `wall_ball_unbroken`, `experience_level`
   - Optional: `wall_ball_weight_kg` (9 men, 6 women), `barbell_weight_kg` (20), `wall_ball_race_reps` (reps completed)

3. **Ingest** merges previous race with both gym files on `email`
   - Adds `gym` column (arcanys or subtero) for Arcanys vs Subtero comparison
   - If no match in either file → extends with round-robin from combined benchmarks

## Adding new athletes

Add a row to the appropriate gym file:

```csv
email,1rm_deadlift_kg,5k_run_time_min,max_burpees_60s,2k_row_time_min,wall_ball_unbroken,experience_level,wall_ball_weight_kg,barbell_weight_kg
athlete@example.com,150,22:30,25,08:00,45,Advanced,9,20
```

The `email` column must match the previous race `EMAIL` (case-insensitive). Use sample addresses like `athlete@example.com` in examples.
