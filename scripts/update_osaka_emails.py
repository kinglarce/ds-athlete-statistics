"""
Update Osaka Flag Mailing List with benchmark-correlated emails.

Replaces emails that don't match any gym benchmark with emails from the benchmark pool,
so more athletes correlate with arcanys, subtero, and subtero_underground data.
Run this before ingest to improve data realism.

Usage:
  python scripts/update_osaka_emails.py
"""

import shutil
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOURCES_DIR = DATA_DIR / "sources"


def _flag_path() -> Path:
    """Osaka Flag path: data/sources first, then data/ (backward compatibility)."""
    p = SOURCES_DIR / "Osaka - Flag Mailing List.xlsx"
    return p if p.exists() else DATA_DIR / "Osaka - Flag Mailing List.xlsx"


def _backup_path() -> Path:
    """Backup path (same dir as flag)."""
    flag = _flag_path()
    return flag.parent / "Osaka - Flag Mailing List.backup.xlsx"


def load_benchmark_emails() -> list[str]:
    """Load all unique emails from gym benchmark files."""
    files = [
        "arcanys_athlete_benchmarks.csv",
        "subtero_athlete_benchmarks.csv",
        "subtero_underground_athlete_benchmarks.csv",
        "ethos_athlete_benchmarks.csv",
        "lokal_active_athlete_benchmarks.csv",
    ]
    emails = []
    seen = set()
    for f in files:
        path = SOURCES_DIR / f
        if not path.exists():
            path = DATA_DIR / f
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


def update_osaka_emails() -> None:
    """Update Osaka Flag Mailing List so emails correlate with benchmark data."""
    flag_path = _flag_path()
    backup_path = _backup_path()
    if not flag_path.exists():
        print(f"Not found: {flag_path}")
        return

    # Backup original
    if not backup_path.exists():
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
    print(f"Benchmark pool: {len(bench_emails)} emails from arcanys, subtero, subtero_underground, ethos, lokal_active.")


if __name__ == "__main__":
    update_osaka_emails()
