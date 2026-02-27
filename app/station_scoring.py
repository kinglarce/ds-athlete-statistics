"""
HYROX station scoring - per-station benchmarks from athlete_benchmarks.csv.

Scores each of 8 HYROX stations (0-12.5 pts each, 100 total):
- ski_erg, sled_push, sled_pull, burpees_broad_jump, row, farmers_carry, lunges, wallball

Benchmark columns (optional; lower time = better for time-based, higher reps = better for wallball):
- ski_erg_sec, sled_push_sec, sled_pull_sec, burpees_broad_jump_sec
- row_1000m_sec (or 2k_row_min scaled), farmers_carry_sec, lunges_sec
- wall_ball_unbroken
"""

from __future__ import annotations

import pandas as pd

# HYROX station thresholds (time in seconds; lower = better for time-based stations)
# Based on HYROXDataLab: Elite/Advanced targets for 1:20-1:30 finishers
STATION_THRESHOLDS = {
    "ski_erg": 270,       # 1000m < 4:30 = good
    "sled_push": 180,     # 50m < 3:00 = good
    "sled_pull": 180,     # 50m < 3:00 = good
    "burpees_broad_jump": 240,  # 80m < 4:00 = good
    "row": 260,           # 1000m < 4:20 = good
    "farmers_carry": 120, # 200m < 2:00 = good
    "lunges": 180,        # 100m < 3:00 = good
    "wallball": 40,       # unbroken reps > 40 = good (higher is better)
}

# Points per station (100 total / 8 stations)
POINTS_PER_STATION = 12.5

# Ready threshold
READY_SCORE_THRESHOLD = 75


def _safe_float(series: pd.Series, default: float = 0) -> pd.Series:
    """Coerce to float, fill NaN with default."""
    return pd.to_numeric(series, errors="coerce").fillna(default)


def _get_station_time_sec(df: pd.DataFrame, col: str, fallback_col: str | None = None) -> pd.Series:
    """Get station time in seconds from df. Handles min or sec columns."""
    if col not in df.columns and (not fallback_col or fallback_col not in df.columns):
        return pd.Series(0.0, index=df.index)
    s = df.get(col, df.get(fallback_col, pd.Series(0.0, index=df.index)))
    s = _safe_float(s, 0)
    # If values look like minutes (e.g. 4.5 for 4:30), convert to seconds
    valid = s[s > 0]
    if len(valid) > 0 and valid.max() < 20:  # likely minutes
        s = s * 60
    return s


def score_station_time(series: pd.Series, threshold_sec: float) -> pd.Series:
    """Score time-based station: 12.5 pts if under threshold, else 0."""
    return (series > 0) & (series <= threshold_sec)


def score_station_reps(series: pd.Series, threshold: float) -> pd.Series:
    """Score rep-based station (wallball): 12.5 pts if above threshold."""
    return (series >= threshold).astype(int) * POINTS_PER_STATION


def compute_station_scores(benchmarks_df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute per-station scores from benchmark columns.
    Returns DataFrame with email + station score columns (ski_erg_pts, sled_push_pts, ...).
    """
    df = benchmarks_df.copy()
    if df.empty:
        return pd.DataFrame()

    # Time-based: 12.5 pts if under threshold
    scores = {}

    idx = df.index
    zero_pts = pd.Series(0.0, index=idx)

    # ski_erg: 1000m time in sec; if missing, proxy with 2k_row (1000m ≈ 2k/2)
    ski_col = next((c for c in df.columns if "ski" in c.lower() and ("erg" in c.lower() or "1000" in c.lower())), None)
    row_2k = next((c for c in df.columns if "2k" in c.lower() and "row" in c.lower()), None)
    if ski_col:
        ski_sec = _get_station_time_sec(df, ski_col)
        scores["ski_erg_pts"] = (score_station_time(ski_sec, STATION_THRESHOLDS["ski_erg"]).astype(int) * POINTS_PER_STATION)
    elif row_2k:
        row_min = _safe_float(df[row_2k], 10)
        ski_sec = row_min * 0.5 * 60  # 1000m ≈ half of 2k time
        scores["ski_erg_pts"] = (score_station_time(ski_sec, STATION_THRESHOLDS["ski_erg"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["ski_erg_pts"] = zero_pts.copy()

    # sled_push
    push_col = next((c for c in df.columns if "sled" in c.lower() and "push" in c.lower()), None)
    if push_col:
        push_sec = _get_station_time_sec(df, push_col)
        scores["sled_push_pts"] = (score_station_time(push_sec, STATION_THRESHOLDS["sled_push"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["sled_push_pts"] = zero_pts.copy()

    # sled_pull: use sled_pull_sec if available, else proxy with sled_push (same movement)
    pull_col = next((c for c in df.columns if "sled" in c.lower() and "pull" in c.lower()), None)
    push_col = next((c for c in df.columns if "sled" in c.lower() and "push" in c.lower()), None)
    if pull_col:
        pull_sec = _get_station_time_sec(df, pull_col)
        scores["sled_pull_pts"] = (score_station_time(pull_sec, STATION_THRESHOLDS["sled_pull"]).astype(int) * POINTS_PER_STATION)
    elif push_col:
        push_sec = _get_station_time_sec(df, push_col)
        scores["sled_pull_pts"] = (score_station_time(push_sec, STATION_THRESHOLDS["sled_pull"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["sled_pull_pts"] = zero_pts.copy()

    # burpees_broad_jump: prefer time (burpees_broad_jump_sec) over reps (max_burpees_60s)
    # max_burpees_60s is reps, NOT seconds - must not be used in time-based scoring
    bbj_time_col = next(
        (c for c in df.columns if ("broad_jump" in c.lower() or "broadjump" in c.lower() or "burpees_broad" in c.lower())
        and ("sec" in c.lower() or "time" in c.lower())),
        None,
    )
    burpee_rep_col = next((c for c in df.columns if "max_burpees" in c.lower()), None)
    if bbj_time_col:
        bbj_sec = _get_station_time_sec(df, bbj_time_col)
        scores["burpees_broad_jump_pts"] = (score_station_time(bbj_sec, STATION_THRESHOLDS["burpees_broad_jump"]).astype(int) * POINTS_PER_STATION)
    elif burpee_rep_col:
        burpees = _safe_float(df[burpee_rep_col], 0)
        scores["burpees_broad_jump_pts"] = (burpees >= 25).astype(int) * POINTS_PER_STATION
    else:
        scores["burpees_broad_jump_pts"] = zero_pts.copy()

    # row: 1000m or scale from 2k
    row_col = next((c for c in df.columns if "row" in c.lower() and "1000" in c.lower()), None)
    row_2k = next((c for c in df.columns if "2k" in c.lower() and "row" in c.lower()), None)
    if row_col:
        row_sec = _get_station_time_sec(df, row_col)
        scores["row_pts"] = (score_station_time(row_sec, STATION_THRESHOLDS["row"]).astype(int) * POINTS_PER_STATION)
    elif row_2k:
        row_min = _safe_float(df[row_2k], 10)
        row_1000m_min = row_min * 0.5
        row_sec = row_1000m_min * 60
        scores["row_pts"] = (score_station_time(row_sec, STATION_THRESHOLDS["row"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["row_pts"] = zero_pts.copy()

    # farmers_carry
    fc_col = next((c for c in df.columns if "farmer" in c.lower() or "carry" in c.lower()), None)
    if fc_col:
        fc_sec = _get_station_time_sec(df, fc_col)
        scores["farmers_carry_pts"] = (score_station_time(fc_sec, STATION_THRESHOLDS["farmers_carry"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["farmers_carry_pts"] = zero_pts.copy()

    # lunges
    lunge_col = next((c for c in df.columns if "lunge" in c.lower()), None)
    if lunge_col:
        lunge_sec = _get_station_time_sec(df, lunge_col)
        scores["lunges_pts"] = (score_station_time(lunge_sec, STATION_THRESHOLDS["lunges"]).astype(int) * POINTS_PER_STATION)
    else:
        scores["lunges_pts"] = zero_pts.copy()

    # wallball
    wall_col = next((c for c in df.columns if "wall" in c.lower() and "ball" in c.lower() and "unbroken" in c.lower()), None)
    if not wall_col:
        wall_col = next((c for c in df.columns if "wall_ball" in c.lower() or "wallball" in c.lower()), None)
    if wall_col:
        wall_reps = _safe_float(df[wall_col], 0)
        scores["wallball_pts"] = score_station_reps(wall_reps, STATION_THRESHOLDS["wallball"])
    else:
        scores["wallball_pts"] = zero_pts.copy()

    cols = ["email"] if "email" in df.columns else []
    if "athlete_id" in df.columns:
        cols.append("athlete_id")
    out = df[cols].copy() if cols else pd.DataFrame(index=idx)
    for k, v in scores.items():
        out[k] = v
    out["station_total"] = pd.concat([scores[k] for k in scores], axis=1).sum(axis=1)
    return out
