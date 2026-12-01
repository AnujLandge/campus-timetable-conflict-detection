"""STAGE 1 - INGESTION
Extract raw data from two kinds of source:
  * 4 CSV files  (rooms, faculty, sections, timetable)
  * 1 JSON file  (saved/mock response of the room-booking API)
Everything is read as text (dtype=str) so that bad values such as "abc"
are NOT silently converted - the quality stage must be able to see them.
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
import json
import pandas as pd
from config import RAW_DIR

CSV_SOURCES = ["rooms", "faculty", "sections", "timetable"]


def load_raw() -> dict[str, pd.DataFrame]:
    data = {}
    for name in CSV_SOURCES:
        data[name] = pd.read_csv(RAW_DIR / f"{name}.csv", dtype=str, keep_default_na=True)

    # API source: a saved JSON response -> flatten the list of changes into a table
    with open(RAW_DIR / "booking_changes.json", encoding="utf-8") as f:
        payload = json.load(f)
    data["booking_changes"] = pd.json_normalize(payload["changes"]).astype("string")
    return data


if __name__ == "__main__":
    for name, df in load_raw().items():
        print(f"{name:16s} {df.shape[0]:3d} rows x {df.shape[1]} cols")
