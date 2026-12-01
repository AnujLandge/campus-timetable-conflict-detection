"""STAGE 4 - STORAGE (SQLite, star schema)
dim_room / dim_faculty / dim_section  = dimension tables (who / where)
fact_class                             = fact table (one row per scheduled class)
booking_change, dq_exception, conflict = audit tables
pipeline_run                           = run history (kept across runs)
Full refresh: tables are rebuilt on every run, so the pipeline is idempotent.
Module owner: Anuj Landge (G2) · AI-assisted, see README → AI usage
"""
import sqlite3
from config import DB_PATH

SCHEMA = """
DROP TABLE IF EXISTS conflict;
DROP TABLE IF EXISTS dq_exception;
DROP TABLE IF EXISTS booking_change;
DROP TABLE IF EXISTS fact_class;
DROP TABLE IF EXISTS dim_room;
DROP TABLE IF EXISTS dim_faculty;
DROP TABLE IF EXISTS section_cover;
DROP TABLE IF EXISTS dim_section;

CREATE TABLE dim_room (
    room_id    TEXT PRIMARY KEY,
    room_name  TEXT NOT NULL,
    capacity   INTEGER NOT NULL CHECK (capacity > 0),
    building   TEXT
);
CREATE TABLE dim_faculty (
    faculty_id   TEXT PRIMARY KEY,
    faculty_name TEXT NOT NULL,
    department   TEXT
);
CREATE TABLE dim_section (
    section_id TEXT PRIMARY KEY,
    program    TEXT,
    group_type TEXT,               -- Class / Lab batch / Elective group
    strength   INTEGER,
    covers     TEXT                -- class(es) whose students are in this group
);
CREATE TABLE section_cover (        -- bridge: which class each student group belongs to
    section_id  TEXT REFERENCES dim_section(section_id),
    class_group TEXT,
    PRIMARY KEY (section_id, class_group)
);
CREATE TABLE fact_class (
    class_id      TEXT PRIMARY KEY,
    date          TEXT NOT NULL,
    day           TEXT NOT NULL,
    start_time    TEXT NOT NULL,
    end_time      TEXT NOT NULL,
    duration_min  INTEGER,
    course        TEXT NOT NULL,
    section_id    TEXT REFERENCES dim_section(section_id),
    faculty_id    TEXT REFERENCES dim_faculty(faculty_id),
    room_id       TEXT NOT NULL REFERENCES dim_room(room_id),
    student_count INTEGER,
    status        TEXT DEFAULT 'SCHEDULED',
    source        TEXT DEFAULT 'MANUAL',
    CHECK (end_time > start_time)
);
CREATE TABLE booking_change (
    change_id TEXT PRIMARY KEY, class_id TEXT, change_type TEXT, new_room_id TEXT,
    new_start_time TEXT, new_end_time TEXT, changed_at TEXT, applied INTEGER, note TEXT
);
CREATE TABLE dq_exception (
    id INTEGER PRIMARY KEY AUTOINCREMENT, table_name TEXT, record_key TEXT,
    issue TEXT, severity TEXT, action TEXT, raw_record TEXT
);
CREATE TABLE conflict (
    id INTEGER PRIMARY KEY AUTOINCREMENT, conflict_type TEXT, resource TEXT,
    date TEXT, class_a TEXT, class_b TEXT, detail TEXT
);
CREATE TABLE IF NOT EXISTS pipeline_run (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT, run_at TEXT, duration_sec REAL,
    raw_records INTEGER, clean_records INTEGER, quarantined INTEGER,
    exceptions INTEGER, conflicts INTEGER, quality_before REAL, quality_after REAL
);
"""

FACT_COLS = ["class_id", "date", "day", "start_time", "end_time", "duration_min", "course",
             "section_id", "faculty_id", "room_id", "student_count", "status", "source"]
CHANGE_COLS = ["change_id", "class_id", "change_type", "new_room_id", "new_start_time",
               "new_end_time", "changed_at", "applied", "note"]


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def load_all(conn, rooms, faculty, sections, timetable, changes, exceptions):
    conn.executescript(SCHEMA)
    rooms.to_sql("dim_room", conn, if_exists="append", index=False)
    faculty.to_sql("dim_faculty", conn, if_exists="append", index=False)
    sections.to_sql("dim_section", conn, if_exists="append", index=False)
    cover = sections.assign(class_group=sections["covers"].str.split("|")).explode("class_group")
    cover[["section_id", "class_group"]].to_sql("section_cover", conn, if_exists="append", index=False)
    timetable[FACT_COLS].to_sql("fact_class", conn, if_exists="append", index=False)
    changes.reindex(columns=CHANGE_COLS).to_sql("booking_change", conn, if_exists="append", index=False)
    exceptions.to_sql("dq_exception", conn, if_exists="append", index=False)
    conn.commit()
