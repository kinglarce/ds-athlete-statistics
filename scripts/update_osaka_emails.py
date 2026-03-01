"""
Update race Flag Mailing List with benchmark-correlated emails.

Replaces emails that don't match any gym benchmark with emails from the benchmark pool.
Run before ingest to improve data realism.

Usage:
  RACE_NAME=osaka python scripts/update_osaka_emails.py
  # Or default (osaka): python scripts/update_osaka_emails.py
"""

import os
import shutil
from pathlib import Path

import pandas as pd

RACE_NAME = os.environ.get("RACE_NAME", "osaka")
BENCHMARK_GLOB = os.environ.get("BENCHMARK_GLOB", "*_athlete_benchmarks.csv")

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOURCES_DIR = DATA_DIR / "sources"


def _flag_path() -> Path | None:
    """Flag Mailing List path for race. Tries race-specific, then any * - Flag Mailing List.xlsx."""
    for base in (SOURCES_DIR, DATA_DIR):
        p = base / f"{RACE_NAME.title()} - Flag Mailing List.xlsx"
        if p.exists():
            return p
    for base in (SOURCES_DIR, DATA_DIR):
        for f in base.glob("* - Flag Mailing List.xlsx"):
            return f
    return None


def _backup_path() -> Path | None:
    flag = _flag_path()
    return (flag.parent / f"{flag.stem}.backup.xlsx") if flag else None


def load_benchmark_emails() -> list[str]:
    """Load unique emails from gym benchmark files (auto-discovered via glob)."""
    emails = []
    seen = set()
    for base in (SOURCES_DIR, DATA_DIR):
        for path in base.glob(BENCHMARK_GLOB):
            if not path.exists():
                continue
            df = pd.read_csv(path)
            if "email" not in df.columns:
                continue
            for em in df["email"].astype(str).str.strip().str.lower():
                if em and "@" in em and em not in seen:
                    seen.add(em)
                    emails.append(em)
    return emails


def update_race_emails() -> None:
    """Update Flag Mailing List so emails correlate with benchmark data."""
    flag_path = _flag_path()
    backup_path = _backup_path()
    if not flag_path or not flag_path.exists():
        print(f"Not found: {flag_path}")
        return

    # Backup original
    if backup_path and not backup_path.exists():
        shutil.copy(flag_path, backup_path)
        print(f"Backed up to {backup_path}")

    bench_emails = load_benchmark_emails()
    if not bench_emails:
        print("No benchmark emails found. Ensure gym benchmark CSVs exist.")
        return

    bench_set = set(bench_emails)
    xl = pd.ExcelFile(flag_path)
    updated_sheets = {}
    bench_idx = 0
    replaced_count = 0

    for sheet in xl.sheet_names:
        df = pd.read_excel(flag_path, sheet_name=sheet)
        df.columns = [str(c).strip() for c in df.columns]

        if "EMAIL" not in df.columns or "START_NO_TEXT" not in df.columns:
            updated_sheets[sheet] = df
            continue

        for i in range(len(df)):
            current = str(df.at[df.index[i], "EMAIL"]).strip().lower()
            if not current or "@" not in current:
                new_email = bench_emails[bench_idx % len(bench_emails)]
                df.at[df.index[i], "EMAIL"] = new_email
                bench_idx += 1
                replaced_count += 1
            elif current not in bench_set:
                new_email = bench_emails[bench_idx % len(bench_emails)]
                df.at[df.index[i], "EMAIL"] = new_email
                bench_idx += 1
                replaced_count += 1

        updated_sheets[sheet] = df

    with pd.ExcelWriter(flag_path, engine="openpyxl") as writer:
        for sheet, df in updated_sheets.items():
            df.to_excel(writer, sheet_name=sheet, index=False)

    print(f"Updated {flag_path}")
    print(f"Replaced {replaced_count} emails to correlate with benchmark data.")
    print(f"Benchmark pool: {len(bench_emails)} emails from {BENCHMARK_GLOB}.")


if __name__ == "__main__":
    update_race_emails()
