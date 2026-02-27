"""
Warm Redis cache after ingest/sync.
Populates leaderboard, top10 strength transfer, and staged athletes from DB.
"""

from sqlalchemy.orm import Session

from app.models import Athlete
from app.redis_client import (
    ATHLETES_STAGED_KEY,
    LEADERBOARD_KEY,
    cache_json,
    cache_leaderboard,
)
from app.readiness_service import (
    TOP_STRENGTH_CACHE_KEY,
    get_leaderboard_from_processed,
    get_top10_strength_transfer,
)


def _athlete_to_dict(a: Athlete) -> dict:
    """Convert Athlete ORM to JSON-serializable dict."""
    return {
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


def warm_redis_cache(db: Session) -> dict:
    """
    Populate Redis with leaderboard, top10, and staged athletes after sync.
    Returns counts of cached items.
    """
    # Warm leaderboard and top10 (loads from processed files, caches to Redis)
    leaderboard = get_leaderboard_from_processed()
    cache_leaderboard(LEADERBOARD_KEY, leaderboard, ttl=3600)

    top10 = get_top10_strength_transfer()
    cache_leaderboard(TOP_STRENGTH_CACHE_KEY, top10, ttl=3600)

    # Cache all athletes from DB to Redis (staged data)
    athletes = db.query(Athlete).all()
    staged = [_athlete_to_dict(a) for a in athletes]
    cache_json(ATHLETES_STAGED_KEY, staged, ttl=3600)

    return {
        "leaderboard_cached": len(leaderboard),
        "top10_cached": len(top10),
        "athletes_staged": len(staged),
    }
