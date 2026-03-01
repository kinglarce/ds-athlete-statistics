"""Readiness service - computes and caches verdicts for GET /readiness/{bib}."""

from pathlib import Path

import pandas as pd

from app.redis_client import LEADERBOARD_KEY, cache_leaderboard, get_cached_leaderboard
from app.strength_transfer import (
    compute_readiness,
    compute_strength_transfer,
    get_pace_consistency,
    get_top_strength_transfer_athletes,
    load_processed_data,
)

TOP_STRENGTH_CACHE_KEY = "hyrox:top10_strength_transfer"
_readiness_df: pd.DataFrame | None = None


def reset_cache() -> None:
    """Reset in-memory cache after ingest."""
    global _readiness_df
    _readiness_df = None


def _ensure_readiness() -> pd.DataFrame:
    """Load and compute readiness; cache in memory, leaderboard, and top10 in Redis."""
    global _readiness_df
    if _readiness_df is not None and not _readiness_df.empty:
        return _readiness_df
    osaka, kaggle = load_processed_data()
    if osaka.empty:
        return pd.DataFrame()
    strength_df = compute_strength_transfer(osaka, kaggle)
    pace_df = get_pace_consistency(osaka)
    _readiness_df = compute_readiness(strength_df, pace_df, kaggle)
    # Cache top 10 Strength Transfer in Redis
    top10 = get_top_strength_transfer_athletes(strength_df, 10)
    cache_leaderboard(TOP_STRENGTH_CACHE_KEY, top10, ttl=600)
    # Cache leaderboard (readiness scores) from processed data for Streamlit/API
    cols = ["athlete_id", "anonymized_name", "race_readiness_score", "ready_for_next_race"]
    if "gym" in _readiness_df.columns:
        cols.append("gym")
    leaderboard = _readiness_df[cols].sort_values("race_readiness_score", ascending=False)
    leaderboard = leaderboard.copy()
    leaderboard["verdict"] = leaderboard["ready_for_next_race"].map(lambda x: "Race Ready" if x else "Training Required")
    cache_leaderboard(LEADERBOARD_KEY, leaderboard.to_dict(orient="records"), ttl=600)
    return _readiness_df


def _normalize_bib(x) -> str:
    """Normalize bib/athlete_id for matching (e.g. 90001.0 -> 90001)."""
    if pd.isna(x):
        return ""
    s = str(x).strip()
    try:
        return str(int(float(s)))
    except (ValueError, TypeError):
        return s


def get_readiness_by_bib(bib: str) -> dict | None:
    """Return verdict for athlete by bib number."""
    df = _ensure_readiness()
    if df.empty:
        return None
    bib_norm = _normalize_bib(bib)
    df_ids = df["athlete_id"].apply(_normalize_bib)
    row = df[df_ids == bib_norm]
    if row.empty:
        return None
    r = row.iloc[0]
    score = int(r["race_readiness_score"])
    ready = bool(r["ready_for_next_race"])
    bottleneck = str(r.get("bottleneck", "") or "").strip()

    if ready:
        verdict = "Race Ready"
    else:
        verdict = "Training Required"

    result = {
        "bib": str(bib),
        "athlete_id": str(r["athlete_id"]),
        "anonymized_name": str(r["anonymized_name"]),
        "race_readiness_score": score,
        "strength_transfer_score": float(r["strength_transfer_score"]),
        "points_strength": int(r.get("points_strength", 0)),
        "points_endurance": int(r.get("points_endurance", 0)),
        "points_wall_balls": int(r.get("points_wall_balls", 0)),
        "points_burpees": int(r.get("points_burpees", 0)),
        "points_2k_row": int(r.get("points_2k_row", 0)),
        "verdict": verdict,
    }
    if not ready and bottleneck:
        result["bottleneck"] = bottleneck
    return result


def get_top10_strength_transfer() -> list[dict]:
    """Return top 10 Strength Transfer athletes from Redis or compute."""
    cached = get_cached_leaderboard(TOP_STRENGTH_CACHE_KEY)
    if cached:
        return cached
    osaka, kaggle = load_processed_data()
    if osaka.empty:
        return []
    strength_df = compute_strength_transfer(osaka, kaggle)
    top10 = get_top_strength_transfer_athletes(strength_df, 10)
    cache_leaderboard(TOP_STRENGTH_CACHE_KEY, top10, ttl=600)
    return top10


def get_scatter_data() -> pd.DataFrame:
    """Return Deadlift Strength vs Sled Push Speed for scatter plot (Day 1-3)."""
    osaka, kaggle = load_processed_data()
    if osaka.empty:
        return pd.DataFrame()
    strength_df = compute_strength_transfer(osaka, kaggle)
    cols = ["athlete_id", "deadlift_1rm_kg", "sled_push_seconds", "day", "anonymized_name"]
    if "gym" in strength_df.columns:
        cols.append("gym")
    return strength_df[[c for c in cols if c in strength_df.columns]].copy()


def get_athlete_from_readiness(bib: str) -> dict | None:
    """Return athlete verdict and gaps from processed data (fallback when DB empty)."""
    df = _ensure_readiness()
    if df.empty:
        return None
    bib_norm = _normalize_bib(bib)
    df_ids = df["athlete_id"].apply(_normalize_bib)
    row = df[df_ids == bib_norm]
    if row.empty:
        return None
    r = row.iloc[0]
    return {
        "athlete_id": str(r["athlete_id"]),
        "anonymized_name": str(r["anonymized_name"]),
        "race_ready_verdict": "Race Ready" if r["ready_for_next_race"] else "Training Required",
        "readiness_score": int(r["race_readiness_score"]),
        "gym": str(r.get("gym", "") or ""),
        "gaps": {
            "strength_transfer_score": float(r.get("strength_transfer_score", 0)),
            "deadlift_1rm_kg": float(r.get("deadlift_1rm_kg", 0)),
            "sled_push_seconds": float(r.get("sled_push_seconds", 0)),
            "finish_time_seconds": float(r.get("finish_time_seconds", 0)),
            "5k_run_min": float(r.get("5k_run_min", 0)),
            "wall_ball_unbroken": float(r.get("wall_ball_unbroken", 0)),
        },
    }


def get_leaderboard_from_processed() -> list[dict]:
    """Return leaderboard from processed data (used when Redis empty)."""
    df = _ensure_readiness()
    if df.empty:
        return []
    cols = ["athlete_id", "anonymized_name", "race_readiness_score", "ready_for_next_race"]
    if "gym" in df.columns:
        cols.append("gym")
    lb = df[cols].sort_values("race_readiness_score", ascending=False)
    lb = lb.copy()
    lb["verdict"] = lb["ready_for_next_race"].map(lambda x: "Race Ready" if x else "Training Required")
    return lb.to_dict(orient="records")


def get_correlation_data_from_processed() -> list[dict]:
    """Return correlation data from processed for charts (fallback when DB empty)."""
    df = _ensure_readiness()
    if df.empty:
        return []
    cols = [
        "athlete_id", "anonymized_name", "race_readiness_score", "strength_transfer_score",
        "ready_for_next_race", "finish_time_seconds", "5k_run_min", "sled_push_seconds",
        "deadlift_1rm_kg",
    ]
    sub = df[[c for c in cols if c in df.columns]].copy()
    sub["race_ready_verdict"] = sub["ready_for_next_race"].map(
        lambda x: "RACE_READY" if x else "TRAINING_REQUIRED"
    )
    sub["strength_transfer"] = sub["strength_transfer_score"]
    five_k_sec = sub.get("5k_run_min", pd.Series(25, index=sub.index)).fillna(25) * 60
    sub["aerobic_efficiency"] = (sub["finish_time_seconds"].fillna(3600) / five_k_sec).round(4)
    if "gym" in df.columns:
        sub["gym"] = df["gym"]
    return sub.to_dict(orient="records")


# Station display names for UI
STATION_LABELS = {
    "ski_erg_pts": "Ski Erg",
    "sled_push_pts": "Sled Push",
    "sled_pull_pts": "Sled Pull",
    "burpees_broad_jump_pts": "Burpees Broad Jump",
    "row_pts": "Row",
    "farmers_carry_pts": "Farmers Carry",
    "lunges_pts": "Lunges",
    "wallball_pts": "Wall Ball",
}


def get_station_readiness_by_athlete(bib: str) -> dict | None:
    """
    Return per-station readiness for a single athlete.
    When score is limited by legacy, shows legacy breakdown (Strength, Endurance, etc.) so display matches score.
    Otherwise shows 8 HYROX stations (Ski Erg, Sled Push, etc.).
    """
    df = _ensure_readiness()
    if df.empty:
        return None
    bib_norm = _normalize_bib(bib)
    df_ids = df["athlete_id"].apply(_normalize_bib)
    row = df[df_ids == bib_norm]
    if row.empty:
        return None
    r = row.iloc[0]
    result = {"athlete_id": str(r["athlete_id"]), "anonymized_name": str(r["anonymized_name"])}
    # When legacy limits the score, show legacy breakdown so it matches race_readiness_score
    limited_by = str(r.get("score_limited_by", "") or "")
    station_cols = [c for c in STATION_LABELS if c in df.columns]
    if limited_by == "legacy" or not station_cols:
        result["Strength"] = float(r.get("points_strength", 0) or 0)
        result["Endurance"] = float(r.get("points_endurance", 0) or 0)
        result["Wall Ball"] = float(r.get("points_wall_balls", 0) or 0)
        result["Burpees"] = float(r.get("points_burpees", 0) or 0)
        result["Row"] = float(r.get("points_2k_row", 0) or 0)
        result["Station Total"] = (
            result["Strength"] + result["Endurance"] + result["Wall Ball"]
            + result["Burpees"] + result["Row"]
        )
        result["score_source"] = "legacy"
    else:
        for col in station_cols:
            result[STATION_LABELS[col]] = float(r.get(col, 0) or 0)
        result["Station Total"] = sum(result.get(STATION_LABELS[c], 0) for c in station_cols)
        result["score_source"] = "station"
    return result


def get_station_readiness_by_gym() -> list[dict]:
    """
    Return per-gym, per-station readiness: count of athletes ready (pts > 0) vs total.
    Gyms are derived from data (gym column) - no hardcoded list.
    """
    df = _ensure_readiness()
    if df.empty or "gym" not in df.columns:
        return []
    station_cols = [c for c in STATION_LABELS if c in df.columns]
    if not station_cols:
        return []
    gym_names = sorted(df["gym"].dropna().astype(str).str.lower().unique().tolist())
    result = []
    for gym in gym_names:
        sub = df[df["gym"].fillna("").str.lower() == gym]
        if sub.empty:
            continue
        row = {"gym": gym.replace("_", " ").title(), "total_athletes": len(sub)}
        for col in station_cols:
            ready = (sub[col] > 0).sum()
            total = len(sub)
            pct = round(100 * ready / total, 1) if total > 0 else 0
            row[STATION_LABELS[col]] = f"{ready}/{total} ({pct}%)"
            row[f"{STATION_LABELS[col]}_pct"] = pct
        result.append(row)
    return result


def get_breakdown_data() -> pd.DataFrame:
    """Return full breakdown including all Kaggle workout metrics."""
    df = _ensure_readiness()
    if df.empty:
        return pd.DataFrame()
    df = df.copy()
    if "finish_time_seconds" in df.columns:
        finish_min = df["finish_time_seconds"].fillna(3600) / 60
        df["race_run_pace_min_per_km"] = (finish_min * 0.65) / 8
    if "5k_run_min" in df.columns:
        df["kaggle_5k_pace_min_per_km"] = df["5k_run_min"].fillna(25) / 5
    df["verdict"] = df["ready_for_next_race"].map(lambda x: "Race Ready" if x else "Training Required")
    return df
