"""Application configuration and environment settings."""

from pydantic_settings import BaseSettings

# Gyms for comparison (Arcanys, Subtero, Subtero Underground, Ethos, Lokal Active)
GYM_NAMES = ["arcanys", "subtero", "subtero_underground", "ethos", "lokal_active"]


class Settings(BaseSettings):
    """Load configuration from environment variables."""

    database_url: str = "postgresql://hyrox:hyrox_secret@localhost:5432/hyrox_db"
    redis_url: str = "redis://localhost:6379/0"
    data_dir: str = ""  # Override for Docker; default uses project root / data
    snowflake_account: str = ""
    snowflake_user: str = ""
    snowflake_password: str = ""
    snowflake_warehouse: str = "HYROX_BANGKOK"
    snowflake_database: str = "HYROX_APAC"

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
