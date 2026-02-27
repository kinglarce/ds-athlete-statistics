# HYROX Readiness Scoring

This document explains how athlete readiness is scored for the upcoming race (e.g. Bangkok), and the basis for each component.

---

## Overview

**Race Readiness Score** is a 0–100 composite. Athletes with **score > 75** are classified as **RACE_READY**; otherwise **TRAINING_REQUIRED**.

Scoring uses two systems; the **minimum** of the two is used to avoid over-scoring when station data relies on proxies or derived values:

1. **Legacy scoring** – based on strength transfer, endurance (run pace), wall balls, burpees, and 2k row
2. **Station scoring** – per-HYROX-station benchmarks when available (ski erg, sled push, sled pull, burpees broad jump, row, farmers carry, lunges, wall ball)

---

## Legacy Scoring (100 points total)

| Component | Points | Condition | Basis |
|-----------|--------|-----------|-------|
| **Strength** | 35 | Strength Transfer Score < 0.75 | Sled push efficiency relative to deadlift strength |
| **Endurance** | 35 | Race run pace within 15% of 5k PB pace | Running consistency under fatigue |
| **Wall Balls** | 15 | Unbroken reps > 40 | Gymnastic capacity for 75-rep station |
| **Burpees** | 8 | max_burpees_60s > 25 | Power-endurance for burpee broad jump |
| **2k Row** | 7 | 2k_row_min < 8.5 min | Rowing endurance for 1000m station |

### Strength Transfer Score

```
Strength Transfer = Sled Push Time (sec) / 1RM Deadlift (kg)
```

- **Lower is better** – stronger deadlift and/or faster sled push
- **< 0.75** = ready (+35 pts)
- Based on HYROX sled push (152kg men / 102kg women) and leg strength

### Endurance (Run Pace)

- **Race run pace** ≈ 65% of total finish time over 8 km (8 × 1 km segments)
- **5k PB pace** = 5k_run_min / 5 (min/km)
- **1km pace** = 1km_run_min (optional; derived from 5k/5 when not provided)
- **Ready** if race pace ≤ 5k pace × 1.15 (within 15%)
- Reflects ability to hold run pace across 8 km under station fatigue

### Wall Balls

- **wall_ball_unbroken** = max unbroken reps in training
- **> 40** = ready (+15 pts)
- HYROX station is 75 reps; 40+ unbroken indicates good capacity

### Burpees

- **max_burpees_60s** = max burpees in 60 seconds → **> 25** = ready (+8 pts)
- **burpees_broad_jump_sec** = 80 m time (seconds) → **≤ 240** (4 min) = ready (+8 pts)
- Either metric counts; legacy and station scoring are aligned

### 2k Row

- **2k_row_min** = 2k row time in minutes
- **< 8.5 min** = ready (+7 pts)
- Scaled to 1000 m row station; sub-8:30 2k ≈ sub-4:15 1k

---

## Station Scoring (100 points total)

When benchmark columns exist, each of 8 HYROX stations is scored (12.5 pts each):

| Station | Benchmark Column | Good Threshold | Basis |
|---------|------------------|----------------|-------|
| Ski Erg | ski_erg_sec or 2k_row_min (proxy) | < 4:30 (270s) | 1000 m target; 2k row scaled to 1k used if no ski data |
| Sled Push | sled_push_seconds (race) | < 3:00 (180s) | 50 m at race weight; from Osaka race data |
| Sled Pull | sled_pull_sec or sled_push (proxy) | < 3:00 (180s) | 50 m; sled push used as proxy when pull missing |
| Burpees Broad Jump | burpees_broad_jump_sec or max_burpees_60s | < 4:00 or > 25 reps | 80 m target |
| Row | row_1000m_sec or 2k_row_min | < 4:20 (260s) | 1000 m target |
| Farmers Carry | farmers_carry_sec | < 2:00 (120s) | 200 m target |
| Lunges | lunges_sec | < 3:00 (180s) | 100 m target |
| Wall Ball | wall_ball_unbroken | > 40 reps | 75-rep station capacity |

Thresholds are based on HYROXDataLab and typical 1:20–1:30 finisher profiles.

---

## Data Sources

- **Previous race**: Osaka (Participants Day 1–3, Flag Mailing List) – finish times, bibs, emails
- **Benchmarks**: `arcanys_athlete_benchmarks.csv`, `subtero_athlete_benchmarks.csv`, `subtero_underground_athlete_benchmarks.csv`, `ethos_athlete_benchmarks.csv`, `lokal_active_athlete_benchmarks.csv` – gym-attributed training data
- **Join key**: `email` (normalized, lowercased)

### Benchmark Columns

| Column | Required | Description |
|--------|----------|-------------|
| email | Yes | Join key to previous race |
| 1rm_deadlift_kg | Yes | Deadlift strength for sled push |
| 5k_run_time_min | Yes | 5k PB (MM:SS or min) |
| 1km_run_time_min | No | 1km pace; derived from 5k/5 if missing |
| max_burpees_60s | No | Burpee power-endurance |
| 2k_row_time_min | No | Rowing endurance |
| wall_ball_unbroken | No | Gymnastic capacity |
| farmers_carry_sec | No | 200 m farmers carry time (sec); &lt; 120s = ready |
| lunges_sec | No | 100 m lunges time (sec); &lt; 180s = ready |

---

## Verdict

- **RACE_READY** (displayed as "Race Ready"): score > 75
- **TRAINING_REQUIRED**: score ≤ 75

**Bottleneck** = components with 0 pts. When legacy limits the score, bottleneck lists legacy components (Strength, Endurance, Wall Ball, Burpees, 2k Row). When station limits, it lists HYROX stations.

**Display alignment:** When the score is limited by legacy, `station_readiness_by_athlete` shows the legacy breakdown (Strength, Endurance, Wall Ball, Burpees, Row) so the display matches the actual score. No more mismatch between points_burpees: 0 and Burpees Broad Jump: 12.5.

### Data proxies when benchmarks missing

- **Sled Push**: Uses `sled_push_seconds` from previous race (Osaka) when gym benchmarks lack sled times.
- **Sled Pull**: Uses sled push time as proxy (same movement pattern).
- **Ski Erg**: Uses 2k row time scaled to 1000 m when no ski erg data.
- **Farmers Carry** & **Lunges**: Use `farmers_carry_sec` and `lunges_sec` from `arcanys_athlete_benchmarks.csv` and `subtero_athlete_benchmarks.csv`.
