"""Central paths and constants used by every stage of the pipeline.
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
from pathlib import Path

# Project root = folder that contains src/, data/, dashboard/ ...
ROOT = Path(__file__).resolve().parents[1]

RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
REPORTS_DIR = ROOT / "reports"
DB_PATH = ROOT / "data" / "campus_timetable.db"

# Teaching slots of the college timetable (55 min each, Monday-Friday).
# Breaks: 10:35-10:50 (short), 12:40-13:40 (lunch), 15:30-15:40 (short).
SLOTS = [("08:45", "09:40"), ("09:40", "10:35"), ("10:50", "11:45"), ("11:45", "12:40"),
         ("13:40", "14:35"), ("14:35", "15:30"), ("15:40", "16:35")]
HOURS_PER_DAY = len(SLOTS) * 55 / 60          # 6.42 teaching hours a day
WORKING_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

# A valid room code looks like S115 or N613 (wing letter S/N + 3 digits)
ROOM_PATTERN = r"^[NS]\d{3}$"
