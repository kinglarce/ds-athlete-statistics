"""Create sample Osaka Day 1 Excel file for testing."""

import pandas as pd
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
SOURCES_DIR = DATA_DIR / "sources"
SOURCES_DIR.mkdir(parents=True, exist_ok=True)

df = pd.DataFrame({
    "Athlete ID": [1, 2, 3, 4, 5],
    "Name": ["Alice Smith", "Bob Jones", "Carol Lee", "Dave Kim", "Eve Park"],
    "Finish Time": ["1:15:30", "1:08:45", "1:22:10", "1:05:20", "1:19:55"],
    "Sled Push (sec)": [95, 78, 110, 72, 102],
})

out = SOURCES_DIR / "Participants in Workout Osaka Day 1.xlsx"
df.to_excel(out, index=False)
print(f"Created {out}")
