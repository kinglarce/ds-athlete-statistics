"""
HYROX Data Science Pipeline - Data Ingestion Script.

Ingests:
- Previous race: configurable (e.g. Osaka, Bangkok) - Participants Day 1-3 + Flag Mailing List
- Gym benchmarks: auto-discovered via *_athlete_benchmarks.csv in data/sources/

Set RACE_NAME (default: osaka) and BENCHMARK_GLOB (default: *_athlete_benchmarks.csv) via env.
"""

import os
import re
from pathlib import Path

import pandas as pd

RACE_NAME = os.environ.get("RACE_NAME", "osaka")
BENCHMARK_GLOB = os.environ.get("BENCHMARK_GLOB", "*_athlete_benchmarks.csv")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOURCES_DIR = DATA_DIR / "sources"
OUTPUT_DIR = DATA_DIR / "processed"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _parse_time_to_seconds(value) -> float | None:
    """Convert timing column to total seconds (HH:MM:SS or MM:SS or datetime.time)."""
    if pd.isna(value):
        return None
    if hasattr(value, "total_seconds"):  # datetime.timedelta
        return value.total_seconds()
    if hasattr(value, "hour"):  # datetime.time
        return value.hour * 3600 + value.minute * 60 + value.second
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


def _mask_name_with_athlete_id(bib: str | int) -> str:
    """Anonymize: use Athlete_ID derived from bib number."""
    return f"ATHLETE_{str(bib).zfill(6)}"


def _race_flag_path() -> Path | None:
    """Resolve Flag Mailing List path for current race (e.g. Osaka - Flag Mailing List.xlsx)."""
    for base in (SOURCES_DIR, DATA_DIR):
        p = base / f"{RACE_NAME.title()} - Flag Mailing List.xlsx"
        if p.exists():
            return p
    for base in (SOURCES_DIR, DATA_DIR):
        for f in base.glob("* - Flag Mailing List.xlsx"):
            return f  # Use first match if race-specific not found
    return None


def load_race_day(file_path: Path, day: int) -> pd.DataFrame:
    """
    Load race Day N data from Excel or CSV.
    Export Worksheet may have aggregate data; falls back to Flag Mailing List for per-athlete.
    """
    suffix = file_path.suffix.lower()
    if suffix in (".xlsx", ".xls"):
        try:
            df = pd.read_excel(file_path, sheet_name="Export Worksheet")
        except ValueError:
            df = pd.read_excel(file_path, sheet_name=0)
        cols = [str(c) for c in df.columns]
        has_per_athlete = any(
            x in " ".join(cols).upper()
            for x in ["START_NO", "FINISHNET", "BIB", "PARTICIPANT"]
        )
        if not has_per_athlete:
            flag_path = _race_flag_path()
            if flag_path:
                return _load_flag_by_day(flag_path, day)
            return pd.DataFrame()
    else:
        df = pd.read_csv(file_path)
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    df["day"] = day
    return df


def _load_flag_by_day(flag_path: Path, day: int) -> pd.DataFrame:
    """Load per-athlete data from Flag Mailing List (has bib, finish)."""
    xl = pd.ExcelFile(flag_path)
    frames = []
    for sheet in xl.sheet_names:
        df = pd.read_excel(flag_path, sheet_name=sheet)
        df.columns = [str(c).strip() for c in df.columns]
        if "START_NO_TEXT" not in df.columns and "FINISHNET" not in df.columns:
            # Some sheets have different header row
            if len(df.columns) >= 8:
                df.columns = [
                    "LAST_NAME", "FIRST_NAME", "EMAIL", "PART_SEX", "EVENT_KEY",
                    "CLASS_KEY", "START_NO_TEXT", "FINISHNET", "PLACE_AGE"
                ][:len(df.columns)]
        if "START_NO_TEXT" in df.columns and "FINISHNET" in df.columns:
            sub = df[["START_NO_TEXT", "FINISHNET"]].copy()
            sub = sub.dropna(subset=["START_NO_TEXT", "FINISHNET"])
            sub["bib"] = sub["START_NO_TEXT"].apply(
                lambda x: str(int(x)) if pd.notna(x) and str(x).replace(".0", "").replace(".", "").isdigit() else str(x)
            )
            if "EMAIL" in df.columns:
                raw = df.loc[sub.index, "EMAIL"].astype(str).str.strip().str.lower()
                sub["email"] = raw.where(raw.str.contains("@", na=False), sub["bib"].apply(lambda b: f"athlete_{b}@hyrox.example.com"))
            else:
                sub["email"] = sub["bib"].apply(lambda b: f"athlete_{b}@hyrox.example.com")
            sub["finish_time_seconds"] = sub["FINISHNET"].apply(_parse_time_to_seconds)
            sub["day"] = day
            sub["division"] = sheet
            frames.append(sub)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    out = out.drop_duplicates(subset=["bib", "day"], keep="first")
    return out


def load_all_race_days() -> dict[int, pd.DataFrame]:
    """Load race Day 1, 2, 3 from Excel or CSV. Race name from RACE_NAME env."""
    result = {}
    race_title = RACE_NAME.title()
    for day in (1, 2, 3):
        for pattern in [
            f"Participants in Workout {race_title} Day {day}.xlsx",
            f"Participants in Workout {race_title} Day {day}-SQL.csv",
            f"Participants in Workout {race_title} Day {day}.csv",
        ]:
            path = SOURCES_DIR / pattern
            if not path.exists() and DATA_DIR != SOURCES_DIR:
                path = DATA_DIR / pattern
            if path.exists():
                df = load_race_day(path, day)
                if not df.empty:
                    result[day] = df
                break
    if not result:
        flag_path = _race_flag_path()
        if flag_path:
            for day in (1, 2, 3):
                result[day] = _load_flag_by_day(flag_path, day)
    # Ensure we have 3 days for pace consistency - replicate with small variance if needed
    if len(result) == 1:
        base_day = list(result.keys())[0]
        base_df = result[base_day]
        for d in (1, 2, 3):
            if d not in result:
                sim = base_df.copy()
                sim["day"] = d
                import numpy as np
                if "finish_time_seconds" in sim.columns:
                    sim["finish_time_seconds"] = sim["finish_time_seconds"] * (1 + np.random.uniform(-0.02, 0.02, len(sim)))
                result[d] = sim
    return result


def _load_gym_benchmarks(file_path: Path, gym_name: str) -> pd.DataFrame:
    """Load and clean a single gym benchmark file. Returns DataFrame with gym column."""
    if not file_path.exists():
        return pd.DataFrame()
    df = pd.read_csv(file_path)
    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    email_col = next((c for c in df.columns if c == "email" or "email" in c), df.columns[0])
    dl_col = next((c for c in df.columns if "deadlift" in c or "1rm" in c), None)
    run_col = next((c for c in df.columns if "5k" in c or "run" in c), None)
    wall_col = next((c for c in df.columns if "wall" in c and "ball" in c or "wall_ball" in c), None)
    burpee_col = next((c for c in df.columns if "burpee" in c or "max_burpees" in c), None)
    row_col = next((c for c in df.columns if "2k" in c or "row" in c), None)
    exp_col = next((c for c in df.columns if "experience" in c or "level" in c), None)
    wall_weight_col = next((c for c in df.columns if "wall" in c and "weight" in c or "wall_ball_weight" in c), None)
    barbell_col = next((c for c in df.columns if "barbell" in c or "deadlift_weight" in c), None)
    wall_reps_col = next((c for c in df.columns if "wall" in c and ("reps" in c or "race" in c)), None)
    # HYROX station benchmarks (optional)
    ski_col = next((c for c in df.columns if "ski" in c and ("erg" in c or "1000" in c)), None)
    sled_push_col = next((c for c in df.columns if "sled" in c and "push" in c), None)
    sled_pull_col = next((c for c in df.columns if "sled" in c and "pull" in c), None)
    bbj_col = next((c for c in df.columns if ("burpee" in c and "broad" in c) or "broad_jump" in c), None)
    row_1k_col = next((c for c in df.columns if "row" in c and ("1000" in c or "1k" in c)), None)
    farmers_col = next((c for c in df.columns if "farmer" in c or "carry" in c), None)
    lunges_col = next((c for c in df.columns if "lunge" in c), None)

    result = pd.DataFrame()
    result["email"] = df[email_col].astype(str).str.strip().str.lower()
    result["gym"] = gym_name
    result["deadlift_1rm_kg"] = pd.to_numeric(df[dl_col], errors="coerce") if dl_col else 120
    run_1k_col = next((c for c in df.columns if "1k" in c and "run" in c or "1km" in c), None)
    if run_col:
        def to_min(x):
            s = _parse_time_to_seconds(x)
            return s / 60 if s else None
        result["5k_run_min"] = df[run_col].apply(to_min)
        result["5k_run_min"] = result["5k_run_min"].fillna(pd.to_numeric(df[run_col], errors="coerce"))
    else:
        result["5k_run_min"] = None
    if run_1k_col:
        def to_min_1k(x):
            s = _parse_time_to_seconds(x)
            return s / 60 if s else None
        result["1km_run_min"] = df[run_1k_col].apply(to_min_1k)
        result["1km_run_min"] = result["1km_run_min"].fillna(pd.to_numeric(df[run_1k_col], errors="coerce"))
    else:
        if "5k_run_min" in result.columns and result["5k_run_min"] is not None:
            result["1km_run_min"] = (result["5k_run_min"] / 5).where(result["5k_run_min"].notna())
        else:
            result["1km_run_min"] = None
    result["wall_ball_unbroken"] = pd.to_numeric(df[wall_col], errors="coerce") if wall_col else None
    result["max_burpees_60s"] = pd.to_numeric(df[burpee_col], errors="coerce") if burpee_col else None
    if row_col:
        def row_to_min(x):
            s = _parse_time_to_seconds(x)
            return s / 60 if s else None
        result["2k_row_min"] = df[row_col].apply(row_to_min)
        result["2k_row_min"] = result["2k_row_min"].fillna(pd.to_numeric(df[row_col], errors="coerce"))
    else:
        result["2k_row_min"] = None
    result["experience_level"] = df[exp_col].astype(str) if exp_col else "Intermediate"
    result["wall_ball_weight_kg"] = pd.to_numeric(df[wall_weight_col], errors="coerce") if wall_weight_col else 9
    result["wall_ball_weight_kg"] = result["wall_ball_weight_kg"].fillna(9)
    if barbell_col:
        result["barbell_weight_kg"] = pd.to_numeric(df[barbell_col], errors="coerce").fillna(result["deadlift_1rm_kg"])
    else:
        result["barbell_weight_kg"] = result["deadlift_1rm_kg"]
    result["wall_ball_race_reps"] = pd.to_numeric(df[wall_reps_col], errors="coerce") if wall_reps_col else None

    # Station benchmarks: parse time to seconds
    def _time_to_sec(col):
        if not col:
            return None
        parsed = df[col].apply(lambda x: _parse_time_to_seconds(x))
        fallback = pd.to_numeric(df[col], errors="coerce")
        return parsed.fillna(fallback)

    if ski_col:
        result["ski_erg_sec"] = _time_to_sec(ski_col)
    if sled_push_col:
        result["sled_push_sec"] = _time_to_sec(sled_push_col)
    if sled_pull_col:
        result["sled_pull_sec"] = _time_to_sec(sled_pull_col)
    if bbj_col:
        result["burpees_broad_jump_sec"] = _time_to_sec(bbj_col)
    if row_1k_col:
        result["row_1000m_sec"] = _time_to_sec(row_1k_col)
    if farmers_col:
        result["farmers_carry_sec"] = _time_to_sec(farmers_col)
    if lunges_col:
        result["lunges_sec"] = _time_to_sec(lunges_col)

    return result


def _discover_gym_benchmark_files() -> list[tuple[Path, str]]:
    """Find gym benchmark files via glob. Returns [(path, gym_name), ...]. Gym from filename stem."""
    seen_gyms: set[str] = set()
    results: list[tuple[Path, str]] = []
    for base in (SOURCES_DIR, DATA_DIR):
        if not base.exists():
            continue
        for p in sorted(base.glob(BENCHMARK_GLOB)):
            gym = p.stem.replace("_athlete_benchmarks", "").replace("_benchmarks", "")
            if gym and gym not in seen_gyms:
                seen_gyms.add(gym)
                results.append((p, gym))
    return results


def load_gym_benchmarks(previous_race_emails: list[str] | None = None) -> pd.DataFrame:
    """Load gym benchmarks from *_athlete_benchmarks.csv files (auto-discovered)."""
    discovered = _discover_gym_benchmark_files()
    if not discovered:
        return pd.DataFrame()
    frames = [_load_gym_benchmarks(path, gym) for path, gym in discovered]
    combined = pd.concat([f for f in frames if not f.empty], ignore_index=True)
    if combined.empty:
        return pd.DataFrame()
    # Dedupe by email (first gym wins)
    combined = combined.drop_duplicates(subset=["email"], keep="first")
    # Extend for previous race emails not in benchmarks (round-robin from combined)
    if previous_race_emails and not combined.empty:
        for i, em in enumerate(previous_race_emails):
            em_norm = str(em).strip().lower()
            if em_norm and em_norm not in combined["email"].values:
                idx = i % len(combined)
                row = combined.iloc[idx].copy()
                row["email"] = em_norm
                for col in combined.columns:
                    if col not in ("email", "gym"):
                        row[col] = combined[col].iloc[idx]
                combined = pd.concat([combined, row.to_frame().T], ignore_index=True)
    return combined


def build_unified_race(race_by_day: dict[int, pd.DataFrame]) -> pd.DataFrame:
    """
    Build unified race dataset with bib as athlete_id, anonymized names,
    timing columns in total seconds.
    """
    all_rows = []
    for day, df in race_by_day.items():
        if df.empty:
            continue
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]
        if "bib" not in df.columns:
            if "START_NO_TEXT" in df.columns:
                df["bib"] = df["START_NO_TEXT"].fillna(0).astype(int).astype(str)
            elif "start_no_text" in df.columns:
                df["bib"] = df["start_no_text"].fillna(0).astype(int).astype(str)
            elif "athlete_id" in df.columns:
                df["bib"] = df["athlete_id"].astype(str)
            elif "start_no" in df.columns:
                df["bib"] = df["start_no"].astype(str)
            else:
                df["bib"] = df.index.astype(str)
        if "finish_time_seconds" not in df.columns:
            if "FINISHNET" in df.columns:
                df["finish_time_seconds"] = df["FINISHNET"].apply(_parse_time_to_seconds)
            elif "finishnet" in df.columns:
                df["finish_time_seconds"] = df["finishnet"].apply(_parse_time_to_seconds)
            elif "finish_time" in df.columns:
                df["finish_time_seconds"] = df["finish_time"].apply(_parse_time_to_seconds)
        df["athlete_id"] = df["bib"]
        df["anonymized_name"] = df["bib"].apply(_mask_name_with_athlete_id)
        if "email" not in df.columns:
            df["email"] = df["bib"].apply(lambda b: f"athlete_{b}@hyrox.example.com")
        df["day"] = day
        all_rows.append(df)
    if not all_rows:
        return pd.DataFrame()
    return pd.concat(all_rows, ignore_index=True)


def derive_sled_push_seconds(race_df: pd.DataFrame, kaggle_df: pd.DataFrame) -> pd.DataFrame:
    """Derive sled push when missing. Joins race and benchmarks on email."""
    osaka = race_df.copy()
    osaka["email"] = osaka["email"].astype(str).str.strip().str.lower()
    kaggle_df = kaggle_df.copy()
    kaggle_df["email"] = kaggle_df["email"].astype(str).str.strip().str.lower()
    merged = pd.merge(osaka, kaggle_df, on="email", how="left", suffixes=("", "_k"))
    if "sled_push_seconds" in merged.columns:
        return merged
    finish = merged["finish_time_seconds"].fillna(3600)
    deadlift = merged["deadlift_1rm_kg"].fillna(120)
    base = 80
    deadlift_factor = (150 - deadlift) * 0.3
    pace_factor = (finish / 60 - 55) * 0.2
    merged["sled_push_seconds"] = (base + deadlift_factor + pace_factor).clip(50, 150)
    return merged


def main() -> None:
    """Run ingestion: previous race (RACE_NAME) + gym benchmarks (auto-discovered)."""
    print(f"Loading previous race ({RACE_NAME}) Day 1, 2, 3...")
    race_by_day = load_all_race_days()
    if not race_by_day:
        print(f"No race data found. Add Participants in Workout {RACE_NAME.title()} Day 1-3 or * - Flag Mailing List.xlsx")
        return
    unified = build_unified_race(race_by_day)
    emails = unified["email"].dropna().astype(str).str.strip().str.lower().unique().tolist()
    gym_files = _discover_gym_benchmark_files()
    print(f"Loading gym benchmarks ({len(gym_files)} files: {[g for _, g in gym_files]})...")
    benchmarks = load_gym_benchmarks(previous_race_emails=emails)
    if benchmarks.empty:
        print("No gym benchmarks found. Using default deadlift for sled derivation.")
        benchmarks = pd.DataFrame({
            "email": emails[:1] if emails else ["unknown@hyrox.example.com"],
            "gym": "unknown",
            "deadlift_1rm_kg": 120,
        })
    unified = derive_sled_push_seconds(unified, benchmarks)
    out_path = OUTPUT_DIR / f"{RACE_NAME}_unified.csv"
    unified.to_csv(out_path, index=False)
    print(f"Wrote {out_path} ({len(unified)} rows)")
    benchmarks_path = OUTPUT_DIR / "athlete_cleaned.csv"
    benchmarks.to_csv(benchmarks_path, index=False)
    print(f"Wrote {benchmarks_path}")


if __name__ == "__main__":
    main()
