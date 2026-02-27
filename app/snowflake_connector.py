"""
Snowflake connector module for exporting 'Ready for Bangkok' reports.

Simulates data warehouse export for HYROX APAC scaling to 18,000 athletes.
"""

from typing import Optional

import pandas as pd

from app.config import settings


def export_ready_for_bangkok_report(
    athletes_df: pd.DataFrame,
    output_path: Optional[str] = None,
) -> dict:
    """
    Simulate exporting readiness data to Snowflake data warehouse.

    In production, this would push to Snowflake tables for BI and reporting.
    """
    if athletes_df.empty:
        return {"rows_exported": 0, "status": "no_data", "message": "No athletes to export"}

    # Filter to race-ready athletes for Bangkok
    ready = athletes_df[
        athletes_df.get("race_ready_verdict", pd.Series(dtype=str)) == "RACE_READY"
    ].copy()

    export_cols = [
        "athlete_id",
        "anonymized_name",
        "readiness_score",
        "race_ready_verdict",
        "aerobic_efficiency",
        "strength_transfer",
    ]
    available = [c for c in export_cols if c in ready.columns]
    report_df = ready[available] if available else ready

    # Simulate Snowflake connection and export
    if settings.snowflake_account and settings.snowflake_user:
        # Real Snowflake export would go here
        # conn = snowflake.connector.connect(...)
        # report_df.to_sql("ready_for_bangkok", conn, ...)
        pass

    # Fallback: write to local CSV for simulation
    if output_path:
        report_df.to_csv(output_path, index=False)

    return {
        "rows_exported": len(report_df),
        "status": "success",
        "warehouse": settings.snowflake_warehouse,
        "database": settings.snowflake_database,
        "message": f"Ready for Bangkok: {len(report_df)} athletes",
    }
