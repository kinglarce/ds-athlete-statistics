"""
Streamlit UI - Readiness Correlation Chart for HYROX APAC.

Visualizes the relationship between training benchmarks and race performance.
"""

import requests
import streamlit as st
import pandas as pd
import matplotlib.pyplot as plt
import seaborn as sns

# Configuration
API_BASE = st.secrets.get("API_BASE", "http://localhost:8000")


def fetch_leaderboard() -> list[dict] | None:
    """Fetch cached leaderboard from API."""
    try:
        r = requests.get(f"{API_BASE}/leaderboard", timeout=5)
        if r.ok:
            data = r.json()
            return data.get("leaderboard") or []
    except Exception:
        pass
    return None


def fetch_correlation_data() -> pd.DataFrame | None:
    """Fetch correlation dataset for chart."""
    try:
        r = requests.get(f"{API_BASE}/correlation-data", timeout=5)
        if r.ok:
            data = r.json().get("data", [])
            return pd.DataFrame(data) if data else None
    except Exception:
        pass
    return None


def fetch_athlete(athlete_id: str) -> dict | None:
    """Fetch athlete gaps from API."""
    try:
        r = requests.get(f"{API_BASE}/athlete/{athlete_id}", timeout=5)
        if r.ok:
            return r.json()
    except Exception:
        pass
    return None


def render_readiness_chart(athlete: dict) -> None:
    """Render a gap visualization for the athlete."""
    gaps = athlete.get("gaps", {})
    if not gaps:
        st.warning("No gap data available for this athlete.")
        return

    # Build comparison bars: Aerobic Efficiency vs Strength Transfer
    metrics = ["Aerobic Efficiency", "Strength Transfer"]
    values = [
        gaps.get("aerobic_efficiency", 0),
        gaps.get("strength_transfer", 0),
    ]
    target = [1.0, 1.0]  # Ideal baseline

    fig, ax = plt.subplots(figsize=(8, 4))
    x = range(len(metrics))
    width = 0.35
    ax.bar([i - width / 2 for i in x], values, width, label="Actual", color="#e74c3c", alpha=0.8)
    ax.bar([i + width / 2 for i in x], target, width, label="Target", color="#2ecc71", alpha=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    ax.set_ylabel("Score (lower = better)")
    ax.set_title(f"Readiness Gaps: {athlete.get('anonymized_name', 'Athlete')}")
    ax.legend()
    ax.axhline(y=1.2, color="gray", linestyle="--", alpha=0.5, label="Ready threshold")
    st.pyplot(fig)
    plt.close()


def render_correlation_chart(sample_data: pd.DataFrame | None) -> None:
    """Render readiness correlation scatter (Aerobic vs Strength)."""
    if sample_data is None or sample_data.empty:
        st.info("Upload data via POST /sync to see correlation chart.")
        return

    fig, ax = plt.subplots(figsize=(8, 6))
    if "aerobic_efficiency" in sample_data.columns and "strength_transfer" in sample_data.columns:
        sns.scatterplot(
            data=sample_data,
            x="aerobic_efficiency",
            y="strength_transfer",
            hue="race_ready_verdict",
            ax=ax,
            palette={"RACE_READY": "#2ecc71", "NEAR_READY": "#f39c12", "NEEDS_TRAINING": "#e74c3c"},
        )
        ax.axhline(y=1.2, color="gray", linestyle="--", alpha=0.5)
        ax.axvline(x=1.2, color="gray", linestyle="--", alpha=0.5)
        ax.set_xlabel("Aerobic Efficiency (Finish vs 5k)")
        ax.set_ylabel("Strength Transfer (Sled vs Deadlift)")
        ax.set_title("Readiness Correlation: Osaka Day 1 → Bangkok")
    st.pyplot(fig)
    plt.close()


def main() -> None:
    st.set_page_config(page_title="HYROX Readiness", page_icon="🏃", layout="wide")
    st.title("🏃 HYROX Race-Ready Pipeline")
    st.caption("Readiness correlation chart for HYROX APAC → Bangkok 18K scale")

    tab1, tab2, tab3 = st.tabs(["Athlete Gaps", "Correlation Chart", "About"])

    with tab1:
        athlete_id = st.text_input("Athlete ID", placeholder="e.g. 1 or ATH_001")
        if athlete_id:
            athlete = fetch_athlete(athlete_id)
            if athlete:
                st.subheader(f"Verdict: **{athlete.get('race_ready_verdict', 'N/A')}**")
                st.metric("Readiness Score", f"{athlete.get('readiness_score', 0):.2f}")
                render_readiness_chart(athlete)
            else:
                st.error("Athlete not found. Sync data first via POST /sync.")

    with tab2:
        st.subheader("Readiness Correlation")
        corr_data = fetch_correlation_data()
        render_correlation_chart(corr_data)

    with tab3:
        st.markdown("""
        ### How it works
        - **Aerobic Efficiency**: Finish Time (Osaka) vs 5k Run (Kaggle)
        - **Strength Transfer**: Sled Push (Osaka) vs 1RM Deadlift (Kaggle)
        - **Readiness Score**: Weighted composite → RACE_READY / NEAR_READY / NEEDS_TRAINING
        """)


if __name__ == "__main__":
    main()
