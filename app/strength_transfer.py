"""
Strength Transfer Engine - Join Osaka race logs with Kaggle benchmarks.

Strength_Transfer_Score = (Osaka Sled Push Time) / (Kaggle 1RM Deadlift)
Lower score = more efficient strength transfer.

Readiness score is based on per-station benchmarks (ski_erg, sled_push, sled_pull,
burpees_broad_jump, row, farmers_carry, lunges, wallball) when available.
"""

from pathlib import Path

import pandas as pd

from app.station_scoring import READY_SCORE_THRESHOLD, compute_station_scores


def load_processed_data() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Load processed race and benchmark data from ingest output."""
    from app.config import settings
    if settings.data_dir:
        base = Path(settings.data_dir) / "processed"
    else:
        base = Path(__file__).resolve().parent.parent / "data" / "processed"
    race_path = base / settings.race_unified_filename
    if not race_path.exists():
        return pd.DataFrame(), pd.DataFrame()
    race_df = pd.read_csv(race_path)
    kaggle_path = base / "athlete_cleaned.csv"
    kaggle = pd.read_csv(kaggle_path) if kaggle_path.exists() else pd.DataFrame()
    return race_df, kaggle


def compute_strength_transfer(osaka_df: pd.DataFrame, kaggle_df: pd.DataFrame) -> pd.DataFrame:
    """
    Join Osaka race logs with Kaggle benchmarks on email (correlation key).
    Strength_Transfer_Score = Sled Push Time (sec) / 1RM Deadlift (kg)
    """
    merged = osaka_df.copy()
    merged["athlete_id"] = merged["athlete_id"].astype(str)
    # Merge on email if both have it; osaka_unified from ingest may already have kaggle columns
    if "email" in merged.columns and "email" in kaggle_df.columns and not kaggle_df.empty:
        kaggle_cols = ["email", "deadlift_1rm_kg"]
        for c in ["5k_run_min", "1km_run_min", "wall_ball_unbroken", "max_burpees_60s", "2k_row_min", "experience_level", "gym",
                  "wall_ball_weight_kg", "barbell_weight_kg", "wall_ball_race_reps"]:
            if c in kaggle_df.columns:
                kaggle_cols.append(c)
        kaggle_sub = kaggle_df[[c for c in kaggle_cols if c in kaggle_df.columns]].copy()
        kaggle_sub["email"] = kaggle_sub["email"].astype(str).str.strip().str.lower()
        merged["email"] = merged["email"].astype(str).str.strip().str.lower()
        # Only merge if we need to add missing kaggle columns
        if "deadlift_1rm_kg" not in merged.columns or merged["deadlift_1rm_kg"].isna().all():
            merged = pd.merge(merged, kaggle_sub, on="email", how="left", suffixes=("", "_k"))
    if "deadlift_1rm_kg" not in merged.columns:
        merged["deadlift_1rm_kg"] = 120
    merged["deadlift_1rm_kg"] = merged["deadlift_1rm_kg"].fillna(120)
    merged["strength_transfer_score"] = (
        merged["sled_push_seconds"] / merged["deadlift_1rm_kg"]
    )
    return merged


def get_pace_consistency(osaka_df: pd.DataFrame) -> pd.DataFrame:
    """
    Compute running pace consistency across Osaka Day 1, 2, 3.
    Returns athletes with low coefficient of variation in finish_time across days.
    """
    if "day" not in osaka_df.columns or "finish_time_seconds" not in osaka_df.columns:
        return pd.DataFrame()
    agg = (
        osaka_df.groupby("athlete_id")["finish_time_seconds"]
        .agg(["mean", "std", "count"])
        .reset_index()
    )
    agg["pace_cv"] = agg["std"] / agg["mean"]
    agg["pace_consistent"] = (agg["count"] >= 2) & (agg["pace_cv"] < 0.05)
    return agg


def compute_readiness(
    strength_df: pd.DataFrame, pace_df: pd.DataFrame, kaggle_df: pd.DataFrame | None = None
) -> pd.DataFrame:
    """
    Race_Readiness_Score (0-100) from per-station benchmarks when available.

    Uses station scoring (ski_erg, sled_push, sled_pull, burpees_broad_jump,
    row, farmers_carry, lunges, wallball) from athlete_benchmarks.csv.
    Race Ready if score > 75.
    """
    strength_df = strength_df.copy()
    strength_df["athlete_id"] = strength_df["athlete_id"].astype(str)
    pace_df = pace_df.copy()
    pace_df["athlete_id"] = pace_df["athlete_id"].astype(str)

    agg_spec = {
        "strength_transfer_score": "min",
        "sled_push_seconds": "mean",
        "deadlift_1rm_kg": "first",
        "anonymized_name": "first",
        "finish_time_seconds": "mean",
        "email": "first",
    }
    for c in ["5k_run_min", "1km_run_min", "wall_ball_unbroken", "max_burpees_60s", "2k_row_min", "burpees_broad_jump_sec",
              "experience_level", "gym", "wall_ball_weight_kg", "barbell_weight_kg", "wall_ball_race_reps",
              "farmers_carry_sec", "lunges_sec"]:
        if c in strength_df.columns:
            agg_spec[c] = "first"
    agg_spec = {k: v for k, v in agg_spec.items() if k in strength_df.columns}

    agg = strength_df.groupby("athlete_id").agg(agg_spec).reset_index()

    merged = pd.merge(agg, pace_df[["athlete_id", "pace_consistent"]], on="athlete_id", how="left")
    merged["pace_consistent"] = merged["pace_consistent"].fillna(True)

    # Per-station scoring: use merged (has sled_push_seconds from race + kaggle bench cols)
    legacy = _legacy_readiness_score(merged)
    if kaggle_df is not None and not kaggle_df.empty and "email" in merged.columns:
        station_scores = compute_station_scores(merged)
        if not station_scores.empty:
            # Merge on athlete_id when available to avoid duplicates from shared emails
            if "athlete_id" in station_scores.columns:
                st_cols = ["athlete_id", "station_total"] + [
                    c for c in station_scores.columns
                    if c.endswith("_pts")
                ]
                merged = pd.merge(
                    merged,
                    station_scores[[c for c in st_cols if c in station_scores.columns]],
                    on="athlete_id",
                    how="left",
                    suffixes=("", "_st"),
                )
            elif "email" in station_scores.columns:
                merged["email"] = merged["email"].astype(str).str.strip().str.lower()
                station_scores["email"] = station_scores["email"].astype(str).str.strip().str.lower()
                merged = pd.merge(merged, station_scores[["email", "station_total"]], on="email", how="left", suffixes=("", "_st"))
            station_total = merged["station_total"].fillna(0)
            # Use min to avoid over-scoring when station data uses proxies/derived values
            merged["race_readiness_score"] = pd.concat([legacy, station_total], axis=1).min(axis=1)
            merged["score_limited_by"] = (legacy < station_total).map(lambda x: "legacy" if x else "station")
        else:
            merged["race_readiness_score"] = legacy
            merged["score_limited_by"] = "legacy"
    else:
        merged["race_readiness_score"] = legacy
        merged["score_limited_by"] = "legacy"

    merged["ready_for_next_race"] = merged["race_readiness_score"] > READY_SCORE_THRESHOLD

    # Always add legacy point components for /readiness/{bib} response
    merged["points_strength"] = (merged["strength_transfer_score"] < 0.75).astype(int) * 35
    finish_min = merged["finish_time_seconds"].fillna(3600) / 60
    race_run_pace = (finish_min * 0.65) / 8
    kaggle_pace = (merged["5k_run_min"].fillna(25) / 5) if "5k_run_min" in merged.columns else 5.0
    merged["points_endurance"] = ((race_run_pace <= kaggle_pace * 1.15) & (kaggle_pace > 0)).astype(int) * 35
    wall_balls = merged.get("wall_ball_unbroken", pd.Series(0, index=merged.index)).fillna(0)
    merged["points_wall_balls"] = (wall_balls > 40).astype(int) * 15
    # Burpees: max_burpees_60s > 25 (reps) OR burpees_broad_jump_sec <= 240 (4 min)
    burpees_reps = merged.get("max_burpees_60s", pd.Series(0, index=merged.index)).fillna(0)
    bbj_sec = merged.get("burpees_broad_jump_sec", pd.Series(0, index=merged.index))
    bbj_sec = pd.to_numeric(bbj_sec, errors="coerce").fillna(0)
    merged["points_burpees"] = ((burpees_reps > 25) | ((bbj_sec > 0) & (bbj_sec <= 240))).astype(int) * 8
    row_min = merged.get("2k_row_min", pd.Series(10, index=merged.index)).fillna(10)
    merged["points_2k_row"] = (row_min < 8.5).astype(int) * 7

    # Bottleneck: show limiting components (0 pts). Use legacy when it caps the score.
    legacy_series = _legacy_readiness_score(merged)
    stot = merged.get("station_total", pd.Series(0, index=merged.index)).fillna(0)
    station_cols = [c for c in merged.columns if c.endswith("_pts")]

    def _bottleneck_row(r):
        leg = float(legacy_series.loc[r.name]) if r.name in legacy_series.index else 100
        st = float(stot.loc[r.name]) if r.name in stot.index else 100
        if leg < st or not station_cols:
            return _legacy_bottleneck(r)
        return _station_bottleneck(r, station_cols)

    merged["bottleneck"] = merged.apply(_bottleneck_row, axis=1)

    return merged


def _legacy_readiness_score(merged: pd.DataFrame) -> pd.Series:
    """Fallback scoring when no station benchmarks available."""
    points_strength = (merged["strength_transfer_score"] < 0.75).astype(int) * 35
    finish_min = merged["finish_time_seconds"].fillna(3600) / 60
    race_run_pace = (finish_min * 0.65) / 8
    kaggle_pace = (merged["5k_run_min"].fillna(25) / 5) if "5k_run_min" in merged.columns else 5.0
    points_endurance = ((race_run_pace <= kaggle_pace * 1.15) & (kaggle_pace > 0)).astype(int) * 35
    wall_balls = merged.get("wall_ball_unbroken", pd.Series(0, index=merged.index)).fillna(0)
    points_wall = (wall_balls > 40).astype(int) * 15
    burpees_reps = merged.get("max_burpees_60s", pd.Series(0, index=merged.index)).fillna(0)
    bbj_sec = merged.get("burpees_broad_jump_sec", pd.Series(0, index=merged.index))
    bbj_sec = pd.to_numeric(bbj_sec, errors="coerce").fillna(0)
    points_burpees = ((burpees_reps > 25) | ((bbj_sec > 0) & (bbj_sec <= 240))).astype(int) * 8
    row_min = merged.get("2k_row_min", pd.Series(10, index=merged.index)).fillna(10)
    points_row = (row_min < 8.5).astype(int) * 7
    return points_strength + points_endurance + points_wall + points_burpees + points_row


def _legacy_bottleneck(row: pd.Series) -> str:
    """Return comma-separated list of legacy components with 0 pts."""
    parts = []
    if row.get("points_strength", 0) == 0:
        parts.append("Strength")
    if row.get("points_endurance", 0) == 0:
        parts.append("Endurance")
    if row.get("points_wall_balls", 0) == 0:
        parts.append("Wall Ball")
    if row.get("points_burpees", 0) == 0:
        parts.append("Burpees")
    if row.get("points_2k_row", 0) == 0:
        parts.append("2k Row")
    return ", ".join(parts) if parts else ""


def _station_bottleneck(row: pd.Series, station_cols: list[str]) -> str:
    """Return comma-separated list of stations with 0 pts."""
    zeros = [c.replace("_pts", "").replace("_", " ").title() for c in station_cols if row.get(c, 0) == 0]
    return ", ".join(zeros) if zeros else ""


def get_top_strength_transfer_athletes(
    strength_df: pd.DataFrame, top_n: int = 10
) -> list[dict]:
    """Return top N most efficient Strength Transfer athletes (lowest score)."""
    agg = (
        strength_df.groupby("athlete_id")
        .agg(
            strength_transfer_score=("strength_transfer_score", "min"),
            sled_push_seconds=("sled_push_seconds", "mean"),
            deadlift_1rm_kg=("deadlift_1rm_kg", "first"),
            anonymized_name=("anonymized_name", "first"),
        )
        .reset_index()
    )
    top = agg.nsmallest(top_n, "strength_transfer_score")
    return top.to_dict(orient="records")
