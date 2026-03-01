"""FastAPI main application - HYROX Race-Ready Pipeline."""

import json
import logging
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _to_json_safe(obj):
    """Convert object to JSON-serializable form (handle nan, numpy types)."""
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    if hasattr(obj, "item"):  # numpy scalar
        return obj.item()
    if isinstance(obj, dict):
        return {k: _to_json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_json_safe(v) for v in obj]
    return obj

from app.cache_warm import warm_redis_cache
from app.database import ensure_athletes_schema, get_db, init_db
from app.db_sync import sync_processed_to_db
from app.readiness_service import (
    TOP_STRENGTH_CACHE_KEY,
    get_athlete_from_readiness,
    get_breakdown_data,
    get_correlation_data_from_processed,
    get_leaderboard_from_processed,
    get_readiness_by_bib,
    get_scatter_data,
    get_station_readiness_by_athlete,
    get_station_readiness_by_gym,
    get_top10_strength_transfer,
    reset_cache,
)
from app.report_generator import REPORTS_DIR, generate_report
from app.redis_client import (
    ATHLETES_STAGED_KEY,
    get_cached_json,
    get_cached_leaderboard,
    get_redis,
    LEADERBOARD_KEY,
)
from app.services import get_athlete_gaps, get_correlation_data

# Initialize DB on startup (optional; may fail if PostgreSQL not running)
try:
    init_db()
except Exception:
    pass

app = FastAPI(
    title="HYROX Race-Ready Pipeline",
    description="Data injection and readiness scoring for HYROX APAC. Race-agnostic (RACE_NAME) and gym-agnostic (*_athlete_benchmarks.csv).",
    version="1.0.0",
)


@app.get("/", tags=["health"])
@app.get("/health", tags=["health"])
async def health():
    """Health check. Returns 200 if API is running."""
    return JSONResponse(content={"status": "ok", "message": "HYROX API running"})


@app.get("/debug/data-status", tags=["debug"])
async def debug_data_status(db: Session = Depends(get_db)):
    """Diagnose why Streamlit shows 'No data'. Use after POST /sync/ingest."""
    from app.config import settings
    base = Path(settings.data_dir) / "processed" if settings.data_dir else Path(__file__).resolve().parent.parent / "data" / "processed"
    race_path = base / settings.race_unified_filename
    kaggle_path = base / "athlete_cleaned.csv"
    from app.models import Athlete
    db_count = db.query(Athlete).filter(Athlete.readiness_score.isnot(None)).count()
    lb = get_cached_leaderboard(LEADERBOARD_KEY)
    staged = get_cached_json(ATHLETES_STAGED_KEY)
    df = get_breakdown_data()
    return JSONResponse(
        content={
            "data_dir": str(base.parent),
            "osaka_unified_exists": race_path.exists(),
            "athlete_cleaned_exists": kaggle_path.exists(),
            "db_athletes_with_readiness": db_count,
            "redis_leaderboard_count": len(lb) if lb else 0,
            "redis_staged_count": len(staged) if staged else 0,
            "processed_breakdown_count": len(df) if not df.empty else 0,
            "hint": "Run POST /sync/ingest if any count is 0. Ensure API and Streamlit use same setup (both Docker or both local).",
        }
    )


@app.get("/debug/cache", tags=["debug"])
async def debug_cache():
    """
    Inspect Redis cache: keys, TTLs, counts, and sample data.
    Use for cache visualization and debugging.
    """
    r = get_redis()
    if not r:
        return JSONResponse(
            content={
                "redis_available": False,
                "message": "Redis not connected. Check REDIS_URL.",
                "keys": [],
            }
        )

    keys_info = [
        (LEADERBOARD_KEY, "Race readiness leaderboard"),
        (TOP_STRENGTH_CACHE_KEY, "Top 10 Strength Transfer"),
        (ATHLETES_STAGED_KEY, "Staged athletes from DB"),
    ]

    result = {
        "redis_available": True,
        "keys": [],
    }

    for key, description in keys_info:
        try:
            raw = r.get(key)
            ttl = r.ttl(key) if raw else -2  # -2 = key doesn't exist, -1 = no expiry
            data = None
            count = 0
            sample = None

            if raw:
                data = json.loads(raw)
                count = len(data) if isinstance(data, list) else (1 if isinstance(data, dict) else 0)
                if isinstance(data, list) and len(data) > 0:
                    sample = data[:3]
                elif isinstance(data, dict):
                    sample = data

            result["keys"].append({
                "key": key,
                "description": description,
                "count": count,
                "ttl_seconds": ttl,
                "ttl_human": f"{ttl}s" if ttl >= 0 else ("no expiry" if ttl == -1 else "missing"),
                "sample": sample,
            })
        except Exception as e:
            result["keys"].append({
                "key": key,
                "description": description,
                "error": str(e),
                "count": 0,
                "ttl_seconds": None,
                "ttl_human": "error",
                "sample": None,
            })

    return JSONResponse(content=result)


sync_router = APIRouter(prefix="/sync", tags=["sync"])


@sync_router.get("/ingest/status")
async def sync_ingest_status():
    """Check if ingest has completed. Requires Previous Race + Athletes Data."""
    from app.config import settings
    base = Path(settings.data_dir) / "processed" if settings.data_dir else Path(__file__).resolve().parent.parent / "data" / "processed"
    race_path = base / settings.race_unified_filename
    kaggle_path = base / "athlete_cleaned.csv"
    osaka_exists = race_path.exists()
    kaggle_exists = kaggle_path.exists()
    ready = osaka_exists and kaggle_exists
    return JSONResponse(
        content={
            "status": "ready" if ready else "pending",
            "osaka_unified_exists": osaka_exists,
            "athlete_cleaned_exists": kaggle_exists,
            "message": "Run POST /sync/ingest to load data" if not ready else "Data ready",
        }
    )


def _run_process_script() -> tuple[int, str]:
    """Run ingest_data.py (clean data → data/processed). Returns (returncode, stdout)."""
    from app.config import settings
    script = Path(__file__).resolve().parent.parent / "scripts" / "ingest_data.py"
    env = {**os.environ, "RACE_NAME": settings.race_name, "BENCHMARK_GLOB": settings.benchmark_glob}
    result = subprocess.run(
        [sys.executable, str(script)],
        capture_output=True,
        text=True,
        cwd=str(script.parent.parent),
        env=env,
    )
    return result.returncode, result.stdout or result.stderr or ""


@sync_router.post("/process")
async def sync_process():
    """
    Step 1: Clean source data and write to data/processed.
    Reads from data/sources. Outputs {race}_unified.csv and athlete_cleaned.csv (RACE_NAME env).
    """
    returncode, stdout = _run_process_script()
    if returncode != 0:
        raise HTTPException(status_code=500, detail=stdout)
    return JSONResponse(
        content={
            "status": "ok",
            "step": "process",
            "message": "Cleaned data written to data/processed. Run POST /sync/db to sync to DB and Redis.",
            "stdout": stdout,
        }
    )


@sync_router.post("/db")
async def sync_db(db: Session = Depends(get_db)):
    """
    Step 2: Sync data/processed to PostgreSQL and warm Redis cache.
    Requires {race}_unified.csv and athlete_cleaned.csv (run POST /sync/process first).
    """
    reset_cache()
    try:
        ensure_athletes_schema()
        sync_result = sync_processed_to_db(db)
        cache_warm = warm_redis_cache(db)
    except Exception as e:
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "step": "db",
                "db_sync": {
                    "error": str(e),
                    "athletes_upserted": 0,
                    "race_ready": 0,
                    "training_required": 0,
                },
                "redis_cache": {"error": str(e)},
                "warning": "DB sync failed. Check PostgreSQL and DATABASE_URL.",
            },
        )
    return JSONResponse(
        content={
            "status": "ok",
            "step": "db",
            "db_sync": sync_result,
            "redis_cache": cache_warm,
            "message": "Data synced to DB and Redis cache warmed.",
        }
    )


@sync_router.post("/ingest")
async def sync_ingest(db: Session = Depends(get_db)):
    """Full pipeline: run process (clean data) then db (sync to DB + warm Redis)."""
    returncode, stdout = _run_process_script()
    if returncode != 0:
        raise HTTPException(status_code=500, detail=stdout)
    reset_cache()
    try:
        ensure_athletes_schema()
        sync_result = sync_processed_to_db(db)
        cache_warm = warm_redis_cache(db)
    except Exception as e:
        return JSONResponse(
            status_code=200,
            content={
                "status": "ok",
                "message": stdout,
                "db_sync": {
                    "error": str(e),
                    "athletes_upserted": 0,
                    "race_ready": 0,
                    "training_required": 0,
                },
                "redis_cache": {"error": str(e)},
                "warning": "Process succeeded but DB sync failed. Check PostgreSQL and DATABASE_URL.",
            },
        )
    return JSONResponse(
        content={
            "status": "ok",
            "message": stdout,
            "db_sync": sync_result,
            "redis_cache": cache_warm,
        }
    )


@sync_router.post("/reset")
async def sync_reset():
    """
    Reset ingested data: remove data/processed folder, clear readiness cache, and Redis.
    Returns confirmation with list of removed files.
    """
    base = Path(__file__).resolve().parent.parent / "data" / "processed"
    removed = []
    if base.exists():
        removed = [f.name for f in base.iterdir() if f.is_file()]
        try:
            shutil.rmtree(base)
        except OSError as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to remove data/processed: {e!s}",
            )
    reset_cache()
    # Clear Redis staged cache
    try:
        from app.redis_client import get_redis, ATHLETES_STAGED_KEY, LEADERBOARD_KEY
        from app.readiness_service import TOP_STRENGTH_CACHE_KEY
        r = get_redis()
        if r:
            for k in (ATHLETES_STAGED_KEY, LEADERBOARD_KEY, TOP_STRENGTH_CACHE_KEY):
                r.delete(k)
    except Exception:
        pass
    return JSONResponse(
        status_code=200,
        content={
            "status": "ok",
            "confirmed": True,
            "removed": removed,
            "removed_count": len(removed),
            "folder_deleted": True,
            "message": "Data reset complete. Run POST /sync/ingest to reload.",
        },
    )


app.include_router(sync_router)


@app.get("/leaderboard", tags=["leaderboard"])
async def get_leaderboard():
    """Return leaderboard from processed data (cached in Redis after ingest)."""
    data = get_cached_leaderboard(LEADERBOARD_KEY)
    if data is None:
        data = get_leaderboard_from_processed()
    if not data:
        return JSONResponse(content={"leaderboard": [], "message": "Run POST /sync/ingest first"})
    return JSONResponse(content={"leaderboard": data})


@app.get("/correlation-data", tags=["data"])
async def get_correlation_data_endpoint(db: Session = Depends(get_db)):
    """Return full dataset for readiness correlation chart (from processed data)."""
    data = get_correlation_data(db)
    if not data:
        data = get_correlation_data_from_processed()
    return JSONResponse(content={"data": data})


# IMPORTANT: Specific routes must come BEFORE /readiness/{bib} or FastAPI matches
# e.g. /readiness/scatter-data as bib="scatter-data" and returns "Athlete not found"
@app.get("/readiness/scatter-data", tags=["readiness"])
async def get_readiness_scatter_data():
    """Return Deadlift Strength vs Sled Push Speed for scatter plot."""
    try:
        df = get_scatter_data()
        if df.empty:
            return JSONResponse(content={"data": []})
        return JSONResponse(content={"data": _to_json_safe(df.to_dict(orient="records"))})
    except Exception as e:
        logger.exception("Scatter-data endpoint error")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/readiness/station-by-gym", tags=["readiness"])
async def get_station_readiness_by_gym_endpoint():
    """Return per-gym, per-station readiness table (Arcanys vs Subtero)."""
    data = get_station_readiness_by_gym()
    if not data:
        return JSONResponse(
            content={"data": [], "message": "Run POST /sync/ingest first. Ensure gym benchmarks have station data."}
        )
    return JSONResponse(content={"data": data})


@app.get("/readiness/breakdown", tags=["readiness"])
async def get_readiness_breakdown(db: Session = Depends(get_db)):
    """Return full breakdown (strength, endurance, running) for all athletes."""
    try:
        df = get_breakdown_data()
        if df.empty:
            lb = get_cached_leaderboard(LEADERBOARD_KEY)
            if lb:
                return JSONResponse(content={"data": _to_json_safe(lb), "source": "leaderboard"})
            staged = get_cached_json(ATHLETES_STAGED_KEY)
            if staged:
                return JSONResponse(content={"data": _to_json_safe(staged), "source": "staged"})
            from app.models import Athlete
            athletes = db.query(Athlete).filter(Athlete.readiness_score.isnot(None)).all()
            if athletes:
                data = [
                    {
                        "athlete_id": a.athlete_id,
                        "anonymized_name": a.anonymized_name,
                        "race_readiness_score": a.readiness_score,
                        "race_ready_verdict": a.race_ready_verdict,
                        "gym": None,
                    }
                    for a in athletes
                ]
                return JSONResponse(content={"data": data, "source": "db"})
            return JSONResponse(content={"data": [], "message": "Run POST /sync/ingest first"})
        records = df.to_dict(orient="records")
        return JSONResponse(content={"data": _to_json_safe(records), "source": "processed"})
    except Exception as e:
        logger.exception("Breakdown endpoint error")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/readiness/top10", tags=["readiness"])
async def get_top10():
    """Return top 10 Strength Transfer athletes (cached in Redis)."""
    data = get_top10_strength_transfer()
    return JSONResponse(content={"athletes": data})


@app.get("/readiness/{bib}", tags=["readiness"])
async def get_readiness(bib: str, db: Session = Depends(get_db)):
    """Return Race Ready verdict for athlete by bib number. Includes station_readiness_by_athlete."""
    data = get_readiness_by_bib(bib)
    if not data:
        db_data = get_athlete_gaps(db, bib)
        if db_data:
            st_val = db_data.get("gaps", {}).get("strength_transfer") or 1
            data = {
                "bib": bib,
                "athlete_id": db_data["athlete_id"],
                "anonymized_name": db_data["anonymized_name"],
                "race_readiness_score": int(db_data.get("readiness_score") or 0),
                "strength_transfer_score": float(st_val),
                "points_strength": 35 if st_val < 0.75 else 0,
                "points_endurance": 0,
                "points_wall_balls": 0,
                "points_burpees": 0,
                "points_2k_row": 0,
                "verdict": "Race Ready" if db_data.get("race_ready_verdict") == "RACE_READY" else "Training Required",
            }
    if not data:
        raise HTTPException(status_code=404, detail="Athlete not found")
    station_readiness = get_station_readiness_by_athlete(bib)
    if station_readiness:
        data["station_readiness_by_athlete"] = station_readiness
    return JSONResponse(content=data)


@app.get("/generate-report/{bib}", tags=["reports"])
async def generate_report_endpoint(bib: str):
    """
    Generate PDF report for athlete. Pulls race data from Previous Race
    and training data from Athletes Data. Saves to /reports for APAC Manager review.
    """
    pdf_path = generate_report(bib)
    if not pdf_path or not pdf_path.exists():
        raise HTTPException(status_code=404, detail="Athlete not found")
    return FileResponse(
        path=str(pdf_path),
        filename=f"hyrox_report_{bib}.pdf",
        media_type="application/pdf",
    )


@app.get("/athletes", tags=["athlete"])
async def list_athletes(db: Session = Depends(get_db)):
    """Return all athletes from PostgreSQL (hyrox_db.athletes)."""
    from app.models import Athlete
    athletes = db.query(Athlete).all()
    return JSONResponse(
        content={
            "count": len(athletes),
            "athletes": [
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
            ],
        }
    )


@app.get("/athletes/staged", tags=["athlete"])
async def list_athletes_staged():
    """Return staged athletes from Redis cache (populated after POST /sync/ingest)."""
    data = get_cached_json(ATHLETES_STAGED_KEY)
    if data is None:
        return JSONResponse(
            content={"count": 0, "athletes": [], "message": "Run POST /sync/ingest first to populate Redis"}
        )
    return JSONResponse(content={"count": len(data), "athletes": data})


@app.get("/athlete/{athlete_id}", tags=["athlete"])
async def get_athlete(
    athlete_id: str,
    db: Session = Depends(get_db),
):
    """Return Race Ready verdict and gap visualization data for an athlete."""
    data = get_athlete_gaps(db, athlete_id)
    if not data:
        data = get_athlete_from_readiness(athlete_id)
    if not data:
        raise HTTPException(status_code=404, detail="Athlete not found")
    return JSONResponse(content=data)
