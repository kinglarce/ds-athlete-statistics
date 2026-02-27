"""Redis client for caching Osaka Day 1 leaderboards and top 10 Strength Transfer."""

import json
from typing import Optional

try:
    import redis
except ImportError:
    redis = None  # type: ignore

from app.config import settings

_redis_client: Optional[object] = None


def get_redis():
    """Get or create Redis connection."""
    global _redis_client
    if _redis_client is None and redis is not None:
        try:
            _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
        except Exception:
            _redis_client = False  # Mark as unavailable
    return None if _redis_client is False or _redis_client is None else _redis_client


def cache_leaderboard(key: str, data: list[dict], ttl: int = 300) -> None:
    """Cache leaderboard data with TTL (default 5 min)."""
    try:
        client = get_redis()
        if client:
            client.setex(key, ttl, json.dumps(data))
    except Exception:
        pass  # Cache is optional; continue without it


def get_cached_leaderboard(key: str) -> Optional[list[dict]]:
    """Retrieve cached leaderboard."""
    try:
        client = get_redis()
        if client:
            raw = client.get(key)
            if raw:
                return json.loads(raw)
    except Exception:
        pass
    return None


def cache_json(key: str, data: list | dict, ttl: int = 3600) -> None:
    """Cache JSON-serializable data (list or dict) with TTL."""
    try:
        client = get_redis()
        if client:
            client.setex(key, ttl, json.dumps(data, default=str))
    except Exception:
        pass


def get_cached_json(key: str) -> Optional[list | dict]:
    """Retrieve cached JSON data."""
    try:
        client = get_redis()
        if client:
            raw = client.get(key)
            if raw:
                return json.loads(raw)
    except Exception:
        pass
    return None


LEADERBOARD_KEY = "hyrox:osaka_day1:leaderboard"
ATHLETES_STAGED_KEY = "hyrox:athletes:staged"
