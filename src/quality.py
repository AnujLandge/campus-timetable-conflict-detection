"""STAGE 2 - DATA QUALITY ASSESSMENT
Profiles the timetable (the main fact data) and returns one number per check.
The same function is run BEFORE and AFTER cleaning -> before/after report.
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
import pandas as pd
from config import ROOM_PATTERN

TIME_PATTERN = r"^\d{2}:\d{2}$"  # strict HH:MM


def _to_minutes(t: pd.Series) -> pd.Series:
    parts = t.astype(str).str.strip().str.split(":", expand=True)
    return pd.to_numeric(parts[0], errors="coerce") * 60 + pd.to_numeric(parts[1], errors="coerce")


def profile_timetable(tt: pd.DataFrame, valid_rooms: set[str]) -> dict[str, int]:
    t = tt.astype("string")
    counts = pd.to_numeric(t["student_count"], errors="coerce")
    q1, q3 = counts.quantile(0.25), counts.quantile(0.75)
    iqr = q3 - q1
    start, end = _to_minutes(t["start_time"]), _to_minutes(t["end_time"])

    return {
        "Total records": len(t),
        "Exact duplicate rows": int(t.duplicated().sum()),
        "Duplicate class IDs": int(t["class_id"].str.upper().str.strip().duplicated().sum()),
        "Missing values (all columns)": int(t.isna().sum().sum()),
        "Missing faculty ID": int(t["faculty_id"].isna().sum()),
        "Missing / non-numeric student count": int(counts.isna().sum()),
        "Non-standard room codes": int((~t["room_id"].fillna("").str.match(ROOM_PATTERN)).sum()),
        "Unknown rooms (not in room master)": int((~t["room_id"].isin(valid_rooms)).sum()),
        "Non-standard time format": int((~t["start_time"].fillna("").str.match(TIME_PATTERN)).sum()
                                        + (~t["end_time"].fillna("").str.match(TIME_PATTERN)).sum()),
        "End time before start time": int((end <= start).sum()),
        "Inconsistent day names": int((t["day"] != pd.to_datetime(t["date"], errors="coerce").dt.day_name()).sum()),
        "Student-count outliers (IQR)": int(((counts < q1 - 1.5 * iqr) | (counts > q3 + 1.5 * iqr)).sum()),
    }


def quality_score(profile: dict[str, int]) -> float:
    """Simple score: 100 - issues per record (capped at 0)."""
    issues = sum(v for k, v in profile.items() if k != "Total records")
    return round(max(0.0, 100 * (1 - issues / max(profile["Total records"], 1))), 1)


def before_after(before: dict, after: dict) -> pd.DataFrame:
    rows = [(k, v, after.get(k, 0)) for k, v in before.items()]
    rows.append(("Quality score (%)", quality_score(before), quality_score(after)))
    return pd.DataFrame(rows, columns=["check", "before", "after"], dtype=object)
