"""PostgreSQL database connection and session management."""

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.models import Base


def get_engine():
    """Create SQLAlchemy engine for synchronous operations."""
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        echo=False,
    )


engine = get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db():
    """Create all tables."""
    Base.metadata.create_all(bind=engine)


def ensure_athletes_schema():
    """
    Ensure athletes table exists with all required columns.
    Adds missing columns for existing tables (e.g. after schema updates).
    """
    init_db()
    with engine.begin() as conn:
        columns = [
            ("anonymized_name", "VARCHAR(100) DEFAULT 'unknown'"),
            ("finish_time_seconds", "DOUBLE PRECISION"),
            ("sled_push_seconds", "DOUBLE PRECISION"),
            ("five_k_run_seconds", "DOUBLE PRECISION"),
            ("deadlift_1rm_kg", "DOUBLE PRECISION"),
            ("aerobic_efficiency", "DOUBLE PRECISION"),
            ("strength_transfer", "DOUBLE PRECISION"),
            ("readiness_score", "DOUBLE PRECISION"),
            ("race_ready_verdict", "VARCHAR(50)"),
        ]
        for col_name, col_type in columns:
            try:
                conn.execute(text(
                    f"ALTER TABLE athletes ADD COLUMN IF NOT EXISTS {col_name} {col_type}"
                ))
            except Exception:
                pass  # Column exists or other error


def get_db():
    """Dependency for FastAPI to get database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
