"""
Sync processed data (osaka_unified, athlete_cleaned) to PostgreSQL athletes table.

Populates sled_push_seconds, five_k_run_seconds, deadlift_1rm_kg, aerobic_efficiency,
strength_transfer, readiness_score, race_ready_verdict from computed readiness.
"""

from sqlalchemy.orm import Session

import pandas as pd

from app.models import Athlete
from app.strength_transfer import (
    compute_readiness,
    compute_strength_transfer,
    get_pace_consistency,
    load_processed_data,
)


def _normalize_athlete_id(val) -> str:
    """Normalize athlete_id for consistent storage (e.g. 90001.0 -> 90001)."""
    if pd.isna(val):
        return ""
    s = str(val).strip()
    try:
        return str(int(float(s)))
    except (ValueError, TypeError):
        return s


def _safe_float(row: pd.Series, key: str, default: float) -> float:
    """Extract float from row, handling NaN and missing keys."""
    val = row.get(key, default)
    if pd.isna(val):
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def sync_processed_to_db(db: Session) -> dict:
    """
    Load processed data, compute readiness, upsert to athletes table.
    Returns count and verdict breakdown (RACE_READY vs TRAINING_REQUIRED).
    """
    osaka, kaggle = load_processed_data()
    if osaka.empty:
        return {"athletes_upserted": 0, "race_ready": 0, "training_required": 0}

    strength_df = compute_strength_transfer(osaka, kaggle)
    pace_df = get_pace_consistency(osaka)
    readiness_df = compute_readiness(strength_df, pace_df, kaggle)

    # Deduplicate by athlete_id (merge with station_scores on email can create dupes when emails repeat)
    readiness_df = readiness_df.sort_values(
        "race_readiness_score", ascending=False
    ).drop_duplicates(subset=["athlete_id"], keep="first").reset_index(drop=True)

    race_ready = 0
    training_required = 0

    for _, row in readiness_df.iterrows():
        athlete_id = _normalize_athlete_id(row["athlete_id"])
        ready = bool(row.get("ready_for_next_race", False))
        if ready:
            race_ready += 1
        else:
            training_required += 1

        verdict = "RACE_READY" if ready else "TRAINING_REQUIRED"

        finish_sec = _safe_float(row, "finish_time_seconds", 0)
        sled_sec = _safe_float(row, "sled_push_seconds", 0)
        five_k_min = _safe_float(row, "5k_run_min", 25)
        five_k_sec = five_k_min * 60 if five_k_min > 0 else 1500
        deadlift = _safe_float(row, "deadlift_1rm_kg", 120)
        strength_transfer_score = _safe_float(row, "strength_transfer_score", 0)
        readiness_score = _safe_float(row, "race_readiness_score", 0)

        aerobic = (finish_sec / five_k_sec) if five_k_sec > 0 else 0

        athlete = db.query(Athlete).filter(Athlete.athlete_id == athlete_id).first()
        if athlete:
            athlete.anonymized_name = str(row.get("anonymized_name", athlete_id))
            athlete.finish_time_seconds = finish_sec if finish_sec > 0 else None
            athlete.sled_push_seconds = sled_sec if sled_sec > 0 else None
            athlete.five_k_run_seconds = five_k_sec if five_k_sec > 0 else None
            athlete.deadlift_1rm_kg = deadlift if deadlift > 0 else None
            athlete.aerobic_efficiency = round(aerobic, 4) if aerobic > 0 else None
            athlete.strength_transfer = round(strength_transfer_score, 4) if strength_transfer_score >= 0 else None
            athlete.readiness_score = round(readiness_score, 2)
            athlete.race_ready_verdict = verdict
        else:
            athlete = Athlete(
                athlete_id=athlete_id,
                anonymized_name=str(row.get("anonymized_name", athlete_id)),
                finish_time_seconds=finish_sec if finish_sec > 0 else None,
                sled_push_seconds=sled_sec if sled_sec > 0 else None,
                five_k_run_seconds=five_k_sec if five_k_sec > 0 else None,
                deadlift_1rm_kg=deadlift if deadlift > 0 else None,
                aerobic_efficiency=round(aerobic, 4) if aerobic > 0 else None,
                strength_transfer=round(strength_transfer_score, 4) if strength_transfer_score >= 0 else None,
                readiness_score=round(readiness_score, 2),
                race_ready_verdict=verdict,
            )
            db.add(athlete)

    db.commit()

    return {
        "athletes_upserted": len(readiness_df),
        "race_ready": race_ready,
        "training_required": training_required,
    }
