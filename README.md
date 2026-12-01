# Campus Timetable and Room Conflict Detection

End-to-end data engineering mini project (DEVL, TY B.Tech CSE). Group G2: Ayush More and Anuj Landge.

**Problem.** A university keeps course timetables, room capacities, faculty allocation, section sizes and room-booking changes in separate files. Duplicate bookings, inconsistent room codes and manual edits cause rooms to be double-booked, faculty to be in two places at once and classes to be put in rooms that are too small. Timetable coordinators and HoDs need a reliable, validated schedule.

**Solution.** The pipeline ingests the raw files and the booking API response, profiles and cleans them, and loads them into a SQLite star schema. It then detects room, faculty, section and capacity conflicts with SQL and presents everything in a Streamlit app with KPIs, charts and add/view/update/delete (CRUD) screens. A booking that clashes is flagged the moment it is saved.

---

## Quick start

**Easiest:** double-click `Start_App.command` (macOS) or `Start_App.bat` (Windows). The first run installs the libraries; after that the app opens in your browser at http://localhost:8501. Keep the window that opens; close it to stop the app.

**From a terminal (Windows PowerShell):**

```powershell
cd Campus_Timetable_Project
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # if blocked: Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
pip install -r requirements.txt

python src/pipeline.py                 # 1. run the ETL pipeline (prints quality report + conflicts)
python -m unittest discover tests -v   # 2. run the 9 automated tests
streamlit run dashboard/app.py         # 3. open the app at http://localhost:8501
```

On macOS/Linux, activate the environment with `source .venv/bin/activate` instead.

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    A1[rooms.csv] & A2[faculty.csv] & A3[sections.csv] & A4[timetable.csv]
    A5[booking_changes.json<br/>saved API response]
  end
  Sources --> B[1. Ingest<br/>ingest.py]
  B --> C[2. Quality profile BEFORE<br/>quality.py]
  C --> D[3. Clean · Standardise · Enrich<br/>transform.py]
  D --> E[Apply booking changes]
  E --> F[Quality profile AFTER]
  F --> G[(4. SQLite star schema<br/>load.py)]
  G --> H[5. SQL conflict detection<br/>conflicts.py]
  H --> I[6. Streamlit BI app + CRUD<br/>dashboard/app.py]
  D -. rejects / fixes .-> X[dq_exception log]
  X --> G
  G --> R[reports/*.csv + chart]
```

## Database schema (star schema)

```mermaid
erDiagram
  dim_room    ||--o{ fact_class : "hosts"
  dim_faculty |o--o{ fact_class : "teaches"
  dim_section ||--o{ fact_class : "attends"
  dim_section ||--|{ section_cover : "belongs to"
  fact_class  ||--o{ booking_change : "changed by"
  fact_class  ||--o{ conflict : "involved in"
  dim_room    { TEXT room_id PK
                TEXT room_name
                INT capacity
                TEXT building }
  dim_faculty { TEXT faculty_id PK
                TEXT faculty_name
                TEXT department }
  dim_section { TEXT section_id PK
                TEXT program
                TEXT group_type
                INT strength
                TEXT covers }
  section_cover { TEXT section_id FK
                  TEXT class_group }
  fact_class  { TEXT class_id PK
                TEXT date
                TEXT day
                TEXT start_time
                TEXT end_time
                INT duration_min
                TEXT course
                TEXT section_id FK
                TEXT faculty_id FK
                TEXT room_id FK
                INT student_count
                TEXT status
                TEXT source }
  booking_change { TEXT change_id PK
                   TEXT class_id
                   TEXT change_type
                   INT applied }
  conflict    { INT id PK
                TEXT conflict_type
                TEXT class_a
                TEXT class_b
                TEXT detail }
```

Audit tables: `dq_exception` records every fix and rejection, and `pipeline_run` keeps the run history.

## Project structure

```
data/raw/          4 CSVs + 1 JSON (raw, deliberately messy)
data/processed/    cleaned CSVs (pipeline output)
data/campus_timetable.db   SQLite database (pipeline output)
src/config.py      paths and constants
src/ingest.py      Stage 1: extract
src/quality.py     Stage 2: profiling and quality score
src/transform.py   Stage 3: clean, standardise, enrich, apply changes
src/load.py        Stage 4: schema and load
src/conflicts.py   Stage 5: SQL conflict detection and utilisation
src/pipeline.py    runs all stages, saves reports, logs the run
src/inspect_data.py  first exploration script
Start_App.command / Start_App.bat   double-click launchers (macOS / Windows)
dashboard/app.py   Streamlit app (dashboard, conflicts, CRUD, quality, pipeline)
tests/             unit and integration tests
reports/           quality_report.csv, dq_exceptions.csv, conflicts.csv,
                   room_utilisation.csv, room_utilisation_chart.html
```

## Data quality: issues injected and how they are handled

| Issue in raw data | Example | Handling |
|---|---|---|
| Exact duplicate row | C011 twice | removed |
| Duplicate master records | S617 twice, SNK/snk | removed (dedup on key) |
| Inconsistent room codes | `s-115`, `N 613`, `n511` (API: `n-613`, `s-201`) | standardised to `S115` |
| Non-padded time | `8:45` | standardised to `08:45`; matters because SQL compares times as text |
| Wrong day name | `tuesday` | derived from the date |
| Outlier student count | C024 `660` (should be 66) | IQR outlier larger than the class → **fixed** to section strength |
| Missing or non-numeric student count | C036 blank, C031 `abc` | **enriched** from section strength |
| Missing faculty | C023 | kept and **flagged** |
| End before start | C051 16:35–15:40 | **quarantined** |
| Unknown room | C052 `S999` | **quarantined** |
| API: duplicate change / unknown class | BC04 twice, BC05 → C099 | removed / rejected |

**Result:** 53 raw records become 50 clean records, with 2 quarantined and 16 exceptions logged. The quality score rises from **66.0% to 96.0%**. The remaining gap is the one class with no faculty, which is flagged for a human decision rather than guessed.

## Conflict detection logic

Two bookings overlap if `A.start < B.end AND B.start < A.end`. Back-to-back classes (08:45–09:40 and 09:40–10:35) are not conflicts. A SQL self-join on the same date and the same room or faculty finds every clashing pair. Student groups use the `section_cover` bridge: a class (TY10) clashes with its own lab batches and electives (TY10-A, PE-IOT), but parallel batches A and B, or the three electives, do not clash with each other. Capacity is checked by joining to `dim_room`. Cancelled classes are ignored. Detection re-runs after every add, edit or delete in the app.

Current result: 10 conflicts. That is 2 room clashes (one introduced by API change BC02), 2 faculty clashes, 1 student-group clash and 5 capacity breaches.

## Technology choices

| Tool | Why |
|---|---|
| Python + pandas | Standard ETL tooling; the data fits in memory |
| SQLite | Relational data with clear keys. ACID, foreign keys and SQL joins with zero setup; a single file is easy to demo. A SQL schema fits better than NoSQL because the data is structured and the core logic is joins |
| Streamlit + Plotly | Python-native BI dashboard with CRUD forms; runs on localhost |
| unittest | Built in, no extra dependency |

**Distributed processing (Spark): not needed.** The data is tens of rows. Even a large university with about 50,000 class-slots a semester stays far below single-machine limits, and the whole pipeline runs in under 1 second. Spark would add cluster overhead with no benefit. The design would scale by swapping pandas for PySpark and SQLite for PostgreSQL without changing the stages.

## Data source

The data is modelled on our real TY B.Tech CSE (AI&A) departmental timetable: the 55-minute slot grid (08:45–16:35), its subjects (ML, DMA, DEVL, MLL, DMAL, SCIL, foreign language), lab batches A and B, and Program Elective I groups (DAA, IoT, ASD) shared by two divisions (TY9, TY10) for one week (7–11 Dec 2026). Faculty names are fictional. Thirteen errors were planted deliberately to exercise every quality check. The booking-change feed is a saved mock API response, as the problem statement allows.

## Team and contributions

| Member | Contributions | Owns (explains in viva) |
|---|---|---|
| **Both, working together** | Topic selection and verification against the official list, guidelines analysis, real departmental timetable as the data model, directing, reviewing and testing the AI-assisted build | Whole project |
| **Ayush More** | Initial environment and project setup, folder structure, first datasets and data inspection script | `ingest.py`, `quality.py`, `transform.py`, `pipeline.py`, `config.py`, tests, data files |
| **Anuj Landge** (group leader) | Coordination and final deliverables (report, presentation, demo) | `load.py`, `conflicts.py`, `dashboard/app.py` |

## AI usage declaration

We used AI coding assistants (ChatGPT and Claude) during development to plan the project structure, generate first drafts of code and documentation, and debug. We selected and verified the topic against the official problem list, set up the environment and the initial datasets and inspection script, modelled the dataset on our own departmental timetable, made the design decisions (tool stack, realistic data model, presentation), and reviewed, ran and tested every component with automated tests. Both members can explain every part of the code.
