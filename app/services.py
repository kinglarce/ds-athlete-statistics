"""Business logic for sync and athlete lookup."""

from pathlib import Path
from typing import Optional

import pandas as pd
from sqlalchemy.orm import Session

from app.data_ingestion import (
    correlate_datasets,
    compute_readiness_score,
    load_kaggle_benchmarks,
    load_osaka_race_data,
)
from app.models import Athlete
from app.redis_client import cache_leaderboard, LEADERBOARD_KEY
from app.snowflake_connector import export_ready_for_bangkok_report


def run_sync(
    db: Session,
    osaka_path: Path,
    kaggle_path: Path,
) -> dict:
    """Ingest files, run correlation, persist to DB, cache leaderboard."""
    osaka_df = load_osaka_race_data(osaka_path)
    kaggle_df = load_kaggle_benchmarks(kaggle_path)
    merged = correlate_datasets(osaka_df, kaggle_df)

    # Compute readiness for each athlete
    results = merged.apply(
        lambda r: compute_readiness_score(r),
        axis=1,
        result_type="expand",
    )
    merged["aerobic_efficiency"] = results[0]
    merged["strength_transfer"] = results[1]
    merged["readiness_score"] = results[2]
    merged["race_ready_verdict"] = results[3]

    # Upsert to PostgreSQL
    for _, row in merged.iterrows():
        athlete = db.query(Athlete).filter(Athlete.athlete_id == str(row["athlete_id"])).first()
        if athlete:
            athlete.anonymized_name = row["anonymized_name"]
            athlete.finish_time_seconds = row.get("finish_time_seconds")
            athlete.sled_push_seconds = row.get("sled_push_seconds")
            athlete.five_k_run_seconds = row.get("five_k_run_seconds")
            athlete.deadlift_1rm_kg = row.get("deadlift_1rm_kg")
            athlete.aerobic_efficiency = row["aerobic_efficiency"]
            athlete.strength_transfer = row["strength_transfer"]
            athlete.readiness_score = row["readiness_score"]
            athlete.race_ready_verdict = row["race_ready_verdict"]
        else:
            athlete = Athlete(
                athlete_id=str(row["athlete_id"]),
                anonymized_name=row["anonymized_name"],
                finish_time_seconds=row.get("finish_time_seconds"),
                sled_push_seconds=row.get("sled_push_seconds"),
                five_k_run_seconds=row.get("five_k_run_seconds"),
                deadlift_1rm_kg=row.get("deadlift_1rm_kg"),
                aerobic_efficiency=row["aerobic_efficiency"],
                strength_transfer=row["strength_transfer"],
                readiness_score=row["readiness_score"],
                race_ready_verdict=row["race_ready_verdict"],
            )
            db.add(athlete)
    db.commit()

    # Cache leaderboard for low-latency reads
    leaderboard = (
        merged[["athlete_id", "anonymized_name", "readiness_score", "race_ready_verdict"]]
        .sort_values("readiness_score")
        .to_dict(orient="records")
    )
    cache_leaderboard(LEADERBOARD_KEY, leaderboard)

    # Simulate Bangkok report export
    bangkok_report = export_ready_for_bangkok_report(merged)

    return {
        "athletes_processed": len(merged),
        "leaderboard_cached": True,
        "bangkok_report": bangkok_report,
    }


def get_correlation_data(db: Session) -> list[dict]:
    """Return all athletes with readiness metrics for correlation chart."""
    athletes = db.query(Athlete).filter(Athlete.readiness_score.isnot(None)).all()
    return [
        {
            "athlete_id": a.athlete_id,
            "anonymized_name": a.anonymized_name,
            "finish_time_seconds": a.finish_time_seconds,
            "sled_push_seconds": a.sled_push_seconds,
            "five_k_run_seconds": a.five_k_run_seconds,
            "deadlift_1rm_kg": a.deadlift_1rm_kg,
            "aerobic_efficiency": a.aerobic_efficiency,
            "strength_transfer": a.strength_transfer,
            "readiness_score": a.readiness_score,
            "race_ready_verdict": a.race_ready_verdict,
        }
        for a in athletes
    ]


def _normalize_athlete_id(val: str) -> str:
    """Normalize athlete_id for lookup (e.g. 90001.0 -> 90001)."""
    if not val:
        return ""
    s = str(val).strip()
    try:
        return str(int(float(s)))
    except (ValueError, TypeError):
        return s


def get_athlete_gaps(db: Session, athlete_id: str) -> Optional[dict]:
    """Return athlete readiness verdict and gap analysis for visualization."""
    athlete = db.query(Athlete).filter(Athlete.athlete_id == athlete_id).first()
    if not athlete:
        norm = _normalize_athlete_id(athlete_id)
        if norm != athlete_id:
            athlete = db.query(Athlete).filter(Athlete.athlete_id == norm).first()
        if not athlete:
            athlete = db.query(Athlete).filter(
                Athlete.athlete_id == f"{athlete_id}.0"
            ).first()
    if not athlete:
        return None

    return {
        "athlete_id": athlete.athlete_id,
        "anonymized_name": athlete.anonymized_name,
        "race_ready_verdict": athlete.race_ready_verdict,
        "readiness_score": athlete.readiness_score,
        "gaps": {
            "aerobic_efficiency": athlete.aerobic_efficiency,
            "strength_transfer": athlete.strength_transfer,
            "finish_time_seconds": athlete.finish_time_seconds,
            "sled_push_seconds": athlete.sled_push_seconds,
            "five_k_run_seconds": athlete.five_k_run_seconds,
            "deadlift_1rm_kg": athlete.deadlift_1rm_kg,
        },
    }
