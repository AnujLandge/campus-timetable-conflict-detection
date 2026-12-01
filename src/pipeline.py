"""END-TO-END PIPELINE:  ingest -> quality(before) -> transform -> quality(after) -> load -> detect -> report
Run from the project folder:   python src/pipeline.py
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # lets the app import this file too

import plotly.express as px
import conflicts
import ingest
import load
import quality
import transform
from config import PROCESSED_DIR, REPORTS_DIR


def run(verbose: bool = True) -> dict:
    t0 = time.perf_counter()
    log = transform.ExceptionLog()

    # 1. EXTRACT
    raw = ingest.load_raw()

    # 2. QUALITY - BEFORE (profile the raw timetable against the cleaned room list)
    rooms = transform.clean_rooms(raw["rooms"], log)
    before = quality.profile_timetable(raw["timetable"], set(rooms.room_id))

    # 3. TRANSFORM
    faculty = transform.clean_faculty(raw["faculty"], log)
    sections = transform.clean_sections(raw["sections"], log)
    tt = transform.clean_timetable(raw["timetable"], rooms, faculty, sections, log)
    tt, changes = transform.apply_booking_changes(tt, raw["booking_changes"], rooms, log)
    exceptions = log.frame()

    # 4. QUALITY - AFTER
    after = quality.profile_timetable(tt.rename(columns={"section_id": "section"}), set(rooms.room_id))
    dq = quality.before_after(before, after)

    # 5. LOAD
    conn = load.connect()
    load.load_all(conn, rooms, faculty, sections, tt, changes, exceptions)

    # 6. DETECT CONFLICTS + ANALYTICS
    found = conflicts.detect(conn)
    util = conflicts.room_utilisation(conn)

    # 7. SAVE OUTPUTS (cleaned data + reports + chart)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    for name, df in {"rooms": rooms, "faculty": faculty, "sections": sections,
                     "timetable_clean": tt, "booking_changes_applied": changes}.items():
        df.to_csv(PROCESSED_DIR / f"{name}.csv", index=False)
    dq.to_csv(REPORTS_DIR / "quality_report.csv", index=False)
    exceptions.to_csv(REPORTS_DIR / "dq_exceptions.csv", index=False)
    found.to_csv(REPORTS_DIR / "conflicts.csv", index=False)
    util.to_csv(REPORTS_DIR / "room_utilisation.csv", index=False)
    px.bar(util, x="room_id", y="utilisation_pct", text="utilisation_pct",
           title="Weekly Room Utilisation (% of 32 teaching hours)",
           labels={"room_id": "Room", "utilisation_pct": "Utilisation (%)"}
           ).write_html(REPORTS_DIR / "room_utilisation_chart.html")

    summary = dict(run_at=datetime.now().isoformat(timespec="seconds"),
                   duration_sec=round(time.perf_counter() - t0, 3),
                   raw_records=len(raw["timetable"]), clean_records=len(tt),
                   quarantined=int((exceptions.action == "quarantined").sum()),
                   exceptions=len(exceptions), conflicts=len(found),
                   quality_before=quality.quality_score(before),
                   quality_after=quality.quality_score(after))
    conn.execute(f"INSERT INTO pipeline_run ({','.join(summary)}) VALUES ({','.join('?' * len(summary))})",
                 list(summary.values()))
    conn.commit()
    conn.close()

    if verbose:
        print("\n=== DATA QUALITY: BEFORE vs AFTER ===")
        print(dq.to_string(index=False))
        print("\n=== CONFLICTS FOUND ===")
        print(found[["conflict_type", "resource", "date", "class_a", "class_b"]].to_string(index=False))
        print("\n=== PIPELINE SUMMARY ===")
        for k, v in summary.items():
            print(f"{k:15s}: {v}")
    return summary


if __name__ == "__main__":
    run()
