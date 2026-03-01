"""Business logic for athlete lookup from DB."""

from typing import Optional

from sqlalchemy.orm import Session

from app.models import Athlete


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
