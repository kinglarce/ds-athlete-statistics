"""
HYROX Data Science Pipeline - Streamlit UI.

Arcanys vs Subtero comparison: Readiness, Strength, Endurance, Running, Gymnastic, Burpees.
"""

import os
from pathlib import Path

import matplotlib.pyplot as plt

# Path to SCORING.md for tab docs
SCORING_PATH = Path(__file__).resolve().parent / "docs" / "SCORING.md"


def _scoring_doc() -> str:
    """Return SCORING.md content for expander."""
    if not SCORING_PATH.exists():
        return "See `docs/SCORING.md` for full scoring details."
    text = SCORING_PATH.read_text()
    return text
import pandas as pd
import requests
import seaborn as sns
import streamlit as st

API_BASE = os.environ.get("API_BASE", "http://localhost:8000")


def fetch_breakdown_data() -> pd.DataFrame:
    """Fetch full breakdown from API (processed, leaderboard, staged, or DB fallback)."""
    try:
        r = requests.get(f"{API_BASE}/readiness/breakdown", timeout=10)
        if r.ok:
            try:
                data = r.json().get("data", [])
            except ValueError:
                st.warning("API returned invalid JSON")
                return pd.DataFrame()
            df = pd.DataFrame(data) if data else pd.DataFrame()
            return _normalize_breakdown_cols(df)
        try:
            err = r.json().get("detail", r.text) if r.text else r.reason
        except ValueError:
            err = r.text[:200] if r.text else r.reason
        st.warning(f"API returned {r.status_code}: {err}")
    except requests.exceptions.ConnectionError:
        st.error(f"Cannot connect to API at {API_BASE}. Is the API running?")
    except Exception as e:
        st.warning(f"API error: {e}")
    return pd.DataFrame()


def fetch_scatter_data() -> pd.DataFrame:
    """Fetch Deadlift vs Sled Push data from API."""
    try:
        r = requests.get(f"{API_BASE}/readiness/scatter-data", timeout=10)
        if r.ok:
            data = r.json().get("data", [])
            return pd.DataFrame(data) if data else pd.DataFrame()
    except Exception:
        pass
    return pd.DataFrame()


def _normalize_breakdown_cols(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize column names for UI (e.g. readiness_score -> race_readiness_score)."""
    if df.empty:
        return df
    if "readiness_score" in df.columns and "race_readiness_score" not in df.columns:
        df = df.rename(columns={"readiness_score": "race_readiness_score"})
    return df


def fetch_readiness(bib: str) -> dict | None:
    """Fetch readiness verdict for bib."""
    try:
        r = requests.get(f"{API_BASE}/readiness/{bib}", timeout=5)
        if r.ok:
            return r.json()
    except Exception:
        pass
    return None


def fetch_top10() -> list[dict]:
    """Fetch top 10 Strength Transfer athletes."""
    try:
        r = requests.get(f"{API_BASE}/readiness/top10", timeout=5)
        if r.ok:
            return r.json().get("athletes", [])
    except Exception:
        pass
    return []


def fetch_station_by_gym() -> list[dict]:
    """Fetch per-gym, per-station readiness."""
    try:
        r = requests.get(f"{API_BASE}/readiness/station-by-gym", timeout=10)
        if r.ok:
            return r.json().get("data", [])
    except Exception:
        pass
    return []


def fetch_cache_status() -> dict | None:
    """Fetch Redis cache status from API."""
    try:
        r = requests.get(f"{API_BASE}/debug/cache", timeout=5)
        if r.ok:
            return r.json()
    except Exception:
        pass
    return None


def _ensure_df(df: pd.DataFrame) -> pd.DataFrame:
    """Return df if not empty; used for chart logic."""
    return df if df is not None and not df.empty else pd.DataFrame()


def _gym_chart(df: pd.DataFrame, value_col: str, title: str, xlabel: str, chart_type: str = "hist") -> None:
    """Render gym comparison chart (histogram or boxplot)."""
    if df.empty or "gym" not in df.columns or value_col not in df.columns:
        return
    fig, ax = plt.subplots(figsize=(10, 5))
    for gym in ["arcanys", "subtero"]:
        sub = df[df["gym"].fillna("").str.lower() == gym]
        if not sub.empty:
            vals = sub[value_col].dropna()
            if not vals.empty:
                if chart_type == "hist":
                    ax.hist(vals, bins=12, alpha=0.6, label=gym.title(), edgecolor="white")
                else:
                    ax.boxplot([sub[value_col].dropna()], positions=[list(["arcanys", "subtero"]).index(gym)],
                               labels=[gym.title()], patch_artist=True)
    if chart_type == "hist":
        ax.set_xlabel(xlabel)
        ax.set_ylabel("Athletes")
    ax.set_title(f"{title} — Arcanys vs Subtero")
    ax.legend()
    ax.grid(True, alpha=0.3)
    st.pyplot(fig)
    plt.close()


def main() -> None:
    st.set_page_config(
        page_title="HYROX Athletes Statistics",
        page_icon="🏃",
        layout="wide",
    )
    st.title("🏃 HYROX Athletes Statistics")
    st.caption("Arcanys vs Subtero: Gym comparison for upcoming race readiness")

    tab1, tab2, tab3, tab4, tab5, tab6, tab7, tab8 = st.tabs([
        "📊 Readiness Breakdown",
        "💪 Strength",
        "🏃 Endurance",
        "🦵 Running",
        "🤸 Gymnastic",
        "🏋️ Burpees",
        "🔍 Lookup & Top 10",
        "🗄️ Cache",
    ])

    df = fetch_breakdown_data()

    # Tab 1: Readiness Breakdown
    with tab1:
        st.subheader("Readiness Breakdown: Arcanys vs Subtero")
        if df.empty:
            st.warning("No data. Run `POST /sync/ingest` first.")
        else:
            cols = ["athlete_id", "gym", "race_readiness_score", "points_strength", "points_endurance",
                    "points_wall_balls", "points_burpees", "points_2k_row"]
            for c in ["deadlift_1rm_kg", "5k_run_min", "max_burpees_60s", "2k_row_min", "wall_ball_unbroken", "verdict"]:
                if c in df.columns:
                    cols.append(c)
            cols = [c for c in cols if c in df.columns]
            st.dataframe(df[cols] if cols else df, use_container_width=True)
            if "gym" in df.columns and "race_readiness_score" in df.columns:
                st.divider()
                _gym_chart(df, "race_readiness_score", "Readiness Score Distribution", "Score")
            with st.expander("📖 Scoring (docs/SCORING.md)"):
                st.markdown(_scoring_doc())

    # Tab 2: Strength
    with tab2:
        st.subheader("Strength: Deadlift vs Sled Push — Arcanys vs Subtero")
        st.markdown("**Strength Transfer** = Sled Push (sec) / 1RM Deadlift (kg). Lower = better.")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        scatter_df = fetch_scatter_data()
        if scatter_df.empty:
            scatter_df = df[["deadlift_1rm_kg", "sled_push_seconds", "gym"]].copy() if not df.empty and "deadlift_1rm_kg" in df.columns else pd.DataFrame()
        if not scatter_df.empty and "deadlift_1rm_kg" in scatter_df.columns and "sled_push_seconds" in scatter_df.columns:
            fig, ax = plt.subplots(figsize=(10, 6))
            if "gym" in scatter_df.columns and scatter_df["gym"].notna().any():
                for gym in ["arcanys", "subtero"]:
                    sub = scatter_df[scatter_df["gym"].fillna("").str.lower() == gym]
                    if not sub.empty:
                        ax.scatter(sub["deadlift_1rm_kg"], sub["sled_push_seconds"], label=gym.title(), alpha=0.6, s=50)
            else:
                ax.scatter(scatter_df["deadlift_1rm_kg"], scatter_df["sled_push_seconds"], alpha=0.6, s=50)
            ax.set_xlabel("Deadlift 1RM (kg)")
            ax.set_ylabel("Sled Push Time (sec)")
            ax.set_title("Strength Transfer — Arcanys vs Subtero")
            ax.legend()
            ax.axhline(y=90, color="gray", linestyle="--", alpha=0.5)
            ax.grid(True, alpha=0.3)
            st.pyplot(fig)
            plt.close()
        else:
            st.warning("No strength data. Run `POST /sync/ingest` first.")

    # Tab 3: Endurance
    with tab3:
        st.subheader("Endurance: Race Run Pace vs 5k PB — Arcanys vs Subtero")
        st.markdown("Race run pace (est. 65% of finish over 8km) vs 5k PB pace. Within 15% = +35 pts.")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        if df.empty:
            st.warning("No data. Run `POST /sync/ingest` first.")
        elif "race_run_pace_min_per_km" not in df.columns or "kaggle_5k_pace_min_per_km" not in df.columns:
            st.info("Endurance metrics need processed data. Run ingest.")
        else:
            fig, ax = plt.subplots(figsize=(10, 6))
            if "gym" in df.columns:
                for gym in ["arcanys", "subtero"]:
                    sub = df[df["gym"].fillna("").str.lower() == gym]
                    if not sub.empty:
                        ax.scatter(sub["kaggle_5k_pace_min_per_km"], sub["race_run_pace_min_per_km"],
                                   label=gym.title(), alpha=0.6, s=50)
            else:
                ax.scatter(df["kaggle_5k_pace_min_per_km"], df["race_run_pace_min_per_km"], alpha=0.6, s=50)
            lim = max(df["race_run_pace_min_per_km"].max(), df["kaggle_5k_pace_min_per_km"].max()) * 1.1
            ax.plot([0, lim], [0, lim], "k--", alpha=0.5, label="1:1")
            ax.plot([0, lim], [0, lim * 1.15], "g:", alpha=0.5, label="15% threshold")
            ax.set_xlabel("5k PB Pace (min/km)")
            ax.set_ylabel("Race Run Pace (min/km)")
            ax.set_title("Endurance — Arcanys vs Subtero")
            ax.legend()
            ax.grid(True, alpha=0.3)
            st.pyplot(fig)
            plt.close()

    # Tab 4: Running
    with tab4:
        st.subheader("Running: 5k PB Pace — Arcanys vs Subtero")
        st.markdown("5k run time distribution by gym. HYROX has 8×1km runs.")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        if df.empty:
            st.warning("No data. Run `POST /sync/ingest` first.")
        elif "5k_run_min" not in df.columns:
            st.info("5k data needed. Ensure benchmarks have 5k_run_time_min.")
        else:
            _gym_chart(df, "5k_run_min", "5k Run Time (min)", "5k Time (min)")
            if "kaggle_5k_pace_min_per_km" in df.columns:
                _gym_chart(df, "kaggle_5k_pace_min_per_km", "5k Pace (min/km)", "Pace (min/km)")

    # Tab 5: Gymnastic (Wall Balls)
    with tab5:
        st.subheader("Gymnastic: Wall Balls — Arcanys vs Subtero")
        st.markdown("**wall_ball_unbroken**. Target: >40 for +15 pts (75-rep station).")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        if df.empty:
            st.warning("No data. Run `POST /sync/ingest` first.")
        elif "wall_ball_unbroken" not in df.columns:
            st.info("Wall ball data needed. Ensure benchmarks have wall_ball_unbroken.")
        else:
            _gym_chart(df, "wall_ball_unbroken", "Wall Ball Unbroken", "Unbroken Reps")
            fig, ax = plt.subplots(figsize=(10, 5))
            if "gym" in df.columns and "max_burpees_60s" in df.columns:
                for gym in ["arcanys", "subtero"]:
                    sub = df[df["gym"].fillna("").str.lower() == gym]
                    if not sub.empty:
                        ax.scatter(sub["max_burpees_60s"].fillna(0), sub["wall_ball_unbroken"].fillna(0),
                                   label=gym.title(), alpha=0.6, s=50)
            ax.axhline(y=40, color="gray", linestyle="--", alpha=0.5, label="Target (40)")
            ax.set_xlabel("Max Burpees (60s)")
            ax.set_ylabel("Wall Balls Unbroken")
            ax.set_title("Gymnastic: Burpees vs Wall Balls")
            ax.legend()
            ax.grid(True, alpha=0.3)
            st.pyplot(fig)
            plt.close()

    # Tab 6: Burpees
    with tab6:
        st.subheader("Burpees — Arcanys vs Subtero")
        st.markdown("**max_burpees_60s**. Target: >25 for +8 pts.")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        if df.empty:
            st.warning("No data. Run `POST /sync/ingest` first.")
        elif "max_burpees_60s" not in df.columns:
            st.info("Burpee data needed. Ensure benchmarks have max_burpees_60s.")
        else:
            _gym_chart(df, "max_burpees_60s", "Max Burpees (60s)", "Reps")
            if "2k_row_min" in df.columns:
                st.divider()
                st.subheader("2k Row — Arcanys vs Subtero")
                st.markdown("Target: <8.5 min for +7 pts.")
                _gym_chart(df, "2k_row_min", "2k Row Time (min)", "Time (min)")

    # Tab 7: Lookup & Top 10
    with tab7:
        st.subheader("Readiness Lookup by Bib")
        with st.expander("📖 Scoring (docs/SCORING.md)"):
            st.markdown(_scoring_doc())
        bib = st.text_input("Bib number", placeholder="e.g. 101009")
        if bib:
            verdict = fetch_readiness(bib)
            if verdict:
                st.metric("Verdict", verdict["verdict"])
                st.json(verdict)
            else:
                st.error("Athlete not found.")
        st.divider()
        st.subheader("Top 10 Strength Transfer")
        top10 = fetch_top10()
        if not top10:
            st.info("Run ingest first.")
        else:
            st.dataframe(pd.DataFrame(top10), use_container_width=True)

        st.divider()
        st.subheader("Station Readiness by Gym")
        station_data = fetch_station_by_gym()
        if station_data:
            station_cols = ["Ski Erg", "Sled Push", "Sled Pull", "Burpees Broad Jump", "Row", "Farmers Carry", "Lunges", "Wall Ball"]
            rows = [{"Gym": row.get("gym", ""), "Total": row.get("total_athletes", 0), **{c: row.get(c, "-") for c in station_cols if c in row}} for row in station_data]
            st.dataframe(pd.DataFrame(rows), use_container_width=True)
            heatmap_rows = [{"Gym": row.get("gym", ""), **{c: row.get(f"{c}_pct", 0) for c in station_cols}} for row in station_data]
            df_hm = pd.DataFrame(heatmap_rows).set_index("Gym")
            cols_hm = [c for c in station_cols if c in df_hm.columns]
            if cols_hm:
                fig, ax = plt.subplots(figsize=(12, 4))
                sns.heatmap(df_hm[cols_hm], annot=True, fmt=".0f", cmap="RdYlGn", vmin=0, vmax=100, ax=ax, cbar_kws={"label": "% Ready"})
                ax.set_title("Station Readiness % by Gym")
                st.pyplot(fig)
                plt.close()

    # Tab 8: Cache
    with tab8:
        st.subheader("Redis Cache Status")
        st.markdown("Inspect what's stored in Redis after `POST /sync/ingest`. Keys expire after 1 hour (TTL).")
        cache = fetch_cache_status()
        if not cache:
            st.error("Cannot reach API or cache endpoint. Is the API running?")
        elif not cache.get("redis_available"):
            st.warning(cache.get("message", "Redis not connected."))
        else:
            for k in cache.get("keys", []):
                with st.expander(f"**{k.get('key', '?')}** — {k.get('description', '')} ({k.get('count', 0)} items, TTL: {k.get('ttl_human', '?')})"):
                    if k.get("error"):
                        st.error(k["error"])
                    elif k.get("sample"):
                        st.json(k["sample"])
                    else:
                        st.info("Empty or no sample.")
        st.divider()
        st.caption("Redis Commander: http://localhost:8082 | CLI: `docker exec -it hyrox_redis redis-cli KEYS 'hyrox:*'`")


if __name__ == "__main__":
    main()
