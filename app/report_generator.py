"""
PDF Report Generator for HYROX APAC.

Generates athlete readiness reports from Osaka race data and Kaggle training data.
Saves PDFs to /reports for APAC Manager review before Bangkok event.
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4

from app.readiness_service import get_readiness_by_bib
from app.strength_transfer import load_processed_data

REPORTS_DIR = Path(__file__).resolve().parent.parent / "reports"


def _get_athlete_full_data(bib: str) -> dict | None:
    """Pull athlete race data (Osaka) and training data (Kaggle)."""
    readiness = get_readiness_by_bib(bib)
    if not readiness:
        return None

    osaka, kaggle = load_processed_data()
    if osaka.empty:
        return readiness

    athlete_osaka = osaka[osaka["athlete_id"].astype(str) == str(bib)]
    if athlete_osaka.empty:
        return readiness

    row = athlete_osaka.iloc[0]
    category = str(row.get("division", "N/A"))
    sled_push = float(row.get("sled_push_seconds", 0))
    finish_sec = float(row.get("finish_time_seconds", 0))
    deadlift = float(row.get("deadlift_1rm_kg", 120))

    readiness["category"] = category
    readiness["sled_push_seconds"] = sled_push
    readiness["finish_time_seconds"] = finish_sec
    readiness["deadlift_1rm_kg"] = deadlift

    return readiness


def _get_slowest_station_and_prescription(data: dict) -> tuple[str, str]:
    """
    Identify slowest station from available data and return training prescription.
    Uses bottleneck + station splits to prescribe focus areas.
    """
    bottleneck = data.get("bottleneck", "") or ""
    sled_push = data.get("sled_push_seconds", 90)
    finish_sec = data.get("finish_time_seconds", 3600)
    wall_balls = data.get("points_wall_balls", 0)
    points_endurance = data.get("points_endurance", 0)
    points_strength = data.get("points_strength", 0)

    prescriptions = []

    if "Strength" in bottleneck or points_strength == 0:
        prescriptions.append(
            "• Sled Push / Deadlift: 3x/week heavy deadlifts (80-85% 1RM), "
            "sled push intervals 2x50m with 90s rest. Target Strength Transfer < 0.75."
        )
    if "Endurance" in bottleneck or points_endurance == 0:
        prescriptions.append(
            "• Running: 2x/week tempo runs at 5k PB pace ±15%. "
            "1x/week 8x1km intervals at race pace. Maintain run consistency across race days."
        )
    if wall_balls == 0:
        prescriptions.append(
            "• Wall Balls: 3x/week unbroken sets. Build from 20→30→40 reps. "
            "Target >40 unbroken for Bangkok readiness."
        )

    if not prescriptions:
        prescriptions.append(
            "• Maintenance: Continue current training. Focus on race-specific sessions 2-3 weeks out."
        )

    # Slowest station: derive from bottleneck or use Sled Push as primary strength metric
    if "Strength" in bottleneck:
        slowest_station = f"Sled Push ({sled_push:.0f}s)"
    elif "Endurance" in bottleneck:
        run_est = finish_sec * 0.65
        slowest_station = f"Running (~{run_est/60:.1f} min total)"
    elif wall_balls == 0:
        slowest_station = "Wall Balls"
    else:
        slowest_station = f"Sled Push ({sled_push:.0f}s)"

    prescription_text = "\n\n".join(prescriptions)
    return slowest_station, prescription_text


def generate_report(bib: str) -> Path | None:
    """
    Generate PDF report for athlete. Saves to /reports folder.
    Returns path to saved PDF, or None if athlete not found.
    """
    data = _get_athlete_full_data(bib)
    if not data:
        return None

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    pdf_path = REPORTS_DIR / f"report_{bib}.pdf"

    from reportlab.pdfgen import canvas

    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    width, height = A4

    y = height - 50

    # Title
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, "HYROX Athlete Readiness Report")
    y -= 30

    # Athlete ID and Category
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Athlete ID & Category")
    y -= 20
    c.setFont("Helvetica", 11)
    c.drawString(50, y, f"Athlete ID: {data.get('athlete_id', bib)}")
    y -= 18
    c.drawString(50, y, f"Category: {data.get('category', 'N/A')}")
    y -= 30

    # Strength Transfer Score calculation
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Strength Transfer Score")
    y -= 20
    c.setFont("Helvetica", 10)
    sled = data.get("sled_push_seconds", 0)
    dl = data.get("deadlift_1rm_kg", 120)
    score = data.get("strength_transfer_score", 0)
    c.drawString(50, y, f"Formula: Sled Push Time (sec) / 1RM Deadlift (kg)")
    y -= 16
    c.drawString(50, y, f"Calculation: {sled:.1f}s / {dl:.0f}kg = {score:.3f}")
    y -= 16
    c.drawString(50, y, f"Target: < 0.75 (efficient strength transfer)")
    y -= 30

    # Verdict
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Verdict")
    y -= 20
    c.setFont("Helvetica", 11)
    verdict = data.get("verdict", "N/A")
    race_score = data.get("race_readiness_score", 0)
    c.drawString(50, y, f"{verdict} (Score: {race_score}/100)")
    y -= 18
    c.drawString(50, y, "Readiness logic: Score > 75 = Ready for Bangkok")
    y -= 35

    # Slowest station
    slowest, prescription = _get_slowest_station_and_prescription(data)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Slowest Station Split")
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(50, y, slowest)
    y -= 30

    # Training Prescriptions
    c.setFont("Helvetica-Bold", 12)
    c.drawString(50, y, "Training Prescriptions")
    y -= 20
    c.setFont("Helvetica", 9)
    for block in prescription.split("\n\n"):
        if y < 100:
            c.showPage()
            y = height - 50
            c.setFont("Helvetica", 9)
        for i in range(0, len(block), 85):
            line = block[i : i + 85]
            if y < 60:
                c.showPage()
                y = height - 50
                c.setFont("Helvetica", 9)
            c.drawString(50, y, line)
            y -= 14

    c.save()
    return pdf_path
