"""SQLAlchemy models for athlete and readiness data."""

from sqlalchemy import Column, Float, Integer, String, DateTime
from sqlalchemy.sql import func
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


class Athlete(Base):
    """Cleaned athlete registration and readiness data."""

    __tablename__ = "athletes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    athlete_id = Column(String(50), unique=True, nullable=False, index=True)
    anonymized_name = Column(String(100), nullable=False)
    finish_time_seconds = Column(Float, nullable=True)
    sled_push_seconds = Column(Float, nullable=True)
    five_k_run_seconds = Column(Float, nullable=True)
    deadlift_1rm_kg = Column(Float, nullable=True)
    aerobic_efficiency = Column(Float, nullable=True)
    strength_transfer = Column(Float, nullable=True)
    readiness_score = Column(Float, nullable=True)
    race_ready_verdict = Column(String(50), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
