"""Data ingestion, cleaning, and correlation logic."""

import hashlib
import re
from pathlib import Path
from typing import Optional

import pandas as pd


def _parse_time_to_seconds(value) -> Optional[float]:
    """Normalize time string (MM:SS or HH:MM:SS) to seconds."""
    if pd.isna(value):
        return None
    if isinstance(value, (int, float)):
        return float(value) if value > 0 else None
    s = str(value).strip()
    if not s:
        return None
    parts = re.split(r"[:.]", s)
    try:
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
        return float(parts[0])
    except (ValueError, IndexError):
        return None


def _anonymize_name(name: str) -> str:
    """Anonymize athlete name using deterministic hash."""
    if pd.isna(name) or not str(name).strip():
        return "ATHLETE_ANON"
    h = hashlib.sha256(str(name).strip().encode()).hexdigest()[:12]
    return f"ATH_{h.upper()}"


def load_osaka_race_data(file_path: Path) -> pd.DataFrame:
    """Load and clean Participants in Workout Osaka Day 1 (Excel or CSV)."""
    suffix = file_path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        df = pd.read_excel(file_path)
    else:
        df = pd.read_csv(file_path)
    # Normalize column names (flexible for different Excel layouts)
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]

    # Map common column variants
    name_col = next(
        (c for c in df.columns if "name" in c or "athlete" in c),
        df.columns[0],
    )
    time_col = next(
        (c for c in df.columns if "finish" in c or "time" in c or "total" in c),
        None,
    )
    sled_col = next(
        (c for c in df.columns if "sled" in c or "push" in c),
        None,
    )
    id_col = next(
        (c for c in df.columns if "id" in c or "athlete_id" in c),
        None,
    )

    result = pd.DataFrame()
    result["athlete_id"] = df[id_col] if id_col else df.index.astype(str)
    result["raw_name"] = df[name_col]
    result["anonymized_name"] = result["raw_name"].apply(_anonymize_name)
    result["finish_time_seconds"] = (
        df[time_col].apply(_parse_time_to_seconds) if time_col else None
    )
    result["sled_push_seconds"] = (
        df[sled_col].apply(_parse_time_to_seconds) if sled_col else None
    )

    return result


def load_kaggle_benchmarks(file_path: Path) -> pd.DataFrame:
    """Load and clean Kaggle_Benchmarks.csv."""
    df = pd.read_csv(file_path)
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]

    id_col = next(
        (c for c in df.columns if "athlete" in c and "id" in c or c == "id"),
        df.columns[0],
    )
    run_col = next(
        (c for c in df.columns if "5k" in c or "run" in c or "5km" in c),
        None,
    )
    dl_col = next(
        (c for c in df.columns if "deadlift" in c or "1rm" in c),
        None,
    )

    result = pd.DataFrame()
    result["athlete_id"] = df[id_col].astype(str)
    result["five_k_run_seconds"] = (
        df[run_col].apply(_parse_time_to_seconds) if run_col else None
    )
    result["deadlift_1rm_kg"] = pd.to_numeric(df[dl_col], errors="coerce") if dl_col else None

    return result


def correlate_datasets(osaka_df: pd.DataFrame, kaggle_df: pd.DataFrame) -> pd.DataFrame:
    """Join Osaka race data with Kaggle benchmarks by athlete_id."""
    merged = pd.merge(
        osaka_df,
        kaggle_df,
        on="athlete_id",
        how="left",
        suffixes=("", "_kaggle"),
    )
    return merged


def compute_readiness_score(row: pd.Series) -> tuple[float, float, float, str]:
    """
    Compute Aerobic Efficiency, Strength Transfer, and overall Readiness Score.

    - Aerobic Efficiency: Finish Time (Osaka) vs 5k Run (Kaggle) - lower ratio = better
    - Strength Transfer: Sled Push (Osaka) vs 1RM Deadlift (Kaggle) - inverse relationship
    """
    finish = row.get("finish_time_seconds") or 0
    five_k = row.get("five_k_run_seconds") or 1
    sled = row.get("sled_push_seconds") or 0
    deadlift = row.get("deadlift_1rm_kg") or 1

    # Aerobic: race finish vs 5k baseline (target ~1.0 = on par)
    aerobic_efficiency = (finish / five_k) if five_k > 0 else 0

    # Strength: sled push time vs deadlift (stronger deadlift = faster sled)
    # Normalize: higher deadlift -> lower sled time expected
    strength_transfer = (sled / deadlift) if deadlift > 0 else 0

    # Readiness: weighted composite (lower is better)
    readiness = 0.6 * aerobic_efficiency + 0.4 * strength_transfer

    if readiness <= 1.2:
        verdict = "RACE_READY"
    elif readiness <= 1.5:
        verdict = "NEAR_READY"
    else:
        verdict = "NEEDS_TRAINING"

    return aerobic_efficiency, strength_transfer, readiness, verdict
