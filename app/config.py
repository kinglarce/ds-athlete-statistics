"""Application configuration and environment settings."""

from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Load configuration from environment variables."""

    database_url: str = "postgresql://hyrox:changeme@localhost:5432/hyrox_db"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: str = ""  # Override for Docker; default uses project root / data
    race_name: str = "osaka"  # Previous race (e.g. osaka, bangkok); used for file discovery
    benchmark_glob: str = "*_athlete_benchmarks.csv"  # Pattern to discover gym benchmark files

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"

    @property
    def race_unified_filename(self) -> str:
        """Processed race data filename (e.g. osaka_unified.csv)."""
        return f"{self.race_name}_unified.csv"


settings = Settings()
