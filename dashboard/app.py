"""Campus Timetable & Room Conflict Detection - Streamlit app (BI dashboard + CRUD)
Run from the project folder:   streamlit run dashboard/app.py
Module owner: Anuj Landge (G2) · AI-assisted, see README → AI usage
"""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import conflicts  # noqa: E402
import pipeline  # noqa: E402
from config import DB_PATH, HOURS_PER_DAY, RAW_DIR, ROOM_PATTERN, SLOTS, WORKING_DAYS  # noqa: E402

st.set_page_config(page_title="Campus Timetable Conflict Detection", page_icon="🗓️", layout="wide")
PALETTE = ["#D97757", "#6A9BCC", "#788C5D", "#C15F3C", "#B0AEA5", "#141413"]
px.defaults.color_discrete_sequence = PALETTE
px.defaults.color_continuous_scale = "Oranges"

# first launch, or raw files changed since the last build -> (re)build the database
_raw_changed = max(f.stat().st_mtime for f in RAW_DIR.iterdir())
if not DB_PATH.exists() or DB_PATH.stat().st_mtime < _raw_changed:
    pipeline.run(verbose=False)


def conn():
    c = sqlite3.connect(DB_PATH)
    c.execute("PRAGMA foreign_keys = ON")
    return c


def q(sql, params=()):
    with conn() as c:
        return pd.read_sql(sql, c, params=params)


def write(sql, params=()):
    """Run INSERT/UPDATE/DELETE, then re-run conflict detection (live validation)."""
    with conn() as c:
        c.execute(sql, params)
        c.commit()
        conflicts.detect(c)


def conflicts_for(class_id):
    return q("SELECT conflict_type, resource, detail FROM conflict WHERE class_a=? OR class_b=?",
             (class_id, class_id))


def report_new_conflicts(class_id):
    found = conflicts_for(class_id)
    if found.empty:
        st.success(f"Saved {class_id}. ✅ No conflicts.")
    else:
        st.error(f"Saved {class_id}, but it causes {len(found)} conflict(s):")
        st.dataframe(found, hide_index=True)


TYPE_LABEL = {"ROOM_CLASH": "Room clash", "FACULTY_CLASH": "Faculty clash",
              "SECTION_CLASH": "Section clash", "CAPACITY_EXCEEDED": "Capacity exceeded"}

st.sidebar.title("🗓️ Campus Timetable")
st.sidebar.caption("Room & Conflict Detection System")
page = st.sidebar.radio("Go to", ["Dashboard", "Conflicts", "Timetable (CRUD)", "Rooms (CRUD)",
                                  "Data Quality", "Pipeline"])

# ------------------------------------------------------------------ DASHBOARD
if page == "Dashboard":
    st.title("Timetable Health Dashboard")
    classes = q("SELECT * FROM fact_class WHERE status != 'CANCELLED'")
    conf = q("SELECT * FROM conflict")
    util = q(conflicts.UTILISATION_SQL, {"days": len(WORKING_DAYS), "hours": HOURS_PER_DAY})
    runs = q("SELECT * FROM pipeline_run ORDER BY run_id DESC LIMIT 1")

    k = st.columns(5)
    k[0].metric("Active classes", len(classes))
    k[1].metric("Rooms", len(util))
    k[2].metric("Conflicts", len(conf), help="Room / faculty / section clashes + capacity breaches")
    k[3].metric("Avg room utilisation", f"{util.utilisation_pct.mean():.1f}%")
    if not runs.empty:
        r = runs.iloc[0]
        k[4].metric("Data quality score", f"{r.quality_after}%", delta=f"+{r.quality_after - r.quality_before:.1f} vs raw")

    c1, c2 = st.columns(2)
    by_type = conf.conflict_type.map(TYPE_LABEL).value_counts().rename_axis("Type").reset_index(name="Count")
    c1.plotly_chart(px.bar(by_type, x="Type", y="Count", text="Count", color="Type",
                           title="Conflicts by type").update_layout(showlegend=False))
    c2.plotly_chart(px.bar(util, x="room_id", y="utilisation_pct", text="utilisation_pct", color="capacity",
                           title=f"Room utilisation (% of {len(WORKING_DAYS) * HOURS_PER_DAY:.0f} teaching hours/week)",
                           labels={"room_id": "Room", "utilisation_pct": "Utilisation (%)", "capacity": "Capacity"}))

    # heat-map: how many rooms are busy in each day x timetable slot
    heat = pd.DataFrame(0, index=WORKING_DAYS, columns=[s for s, _ in SLOTS])
    for _, c in classes.iterrows():
        for s, e in SLOTS:
            if c.start_time < e and s < c.end_time:
                heat.loc[c.day, s] += 1
    c3, c4 = st.columns(2)
    c3.plotly_chart(px.imshow(heat, text_auto=True, aspect="auto",
                              title="Peak slots – rooms in use per timetable slot",
                              labels={"x": "Slot start", "y": "Day", "color": "Rooms busy"}))
    load_f = q("""SELECT COALESCE(f.faculty_name, 'UNASSIGNED') AS faculty, ROUND(SUM(c.duration_min)/60.0, 1) AS hours
                  FROM fact_class c LEFT JOIN dim_faculty f ON f.faculty_id = c.faculty_id
                  WHERE c.status != 'CANCELLED' GROUP BY 1 ORDER BY hours DESC""")
    c4.plotly_chart(px.bar(load_f, x="faculty", y="hours", text="hours", title="Faculty teaching load (hours/week)",
                           labels={"faculty": "Faculty", "hours": "Hours"}))

    st.subheader("Key insights")
    top, low = util.iloc[0], util.iloc[-1]
    st.markdown(f"""
- **{top.room_name} ({top.room_id})** is the busiest room at **{top.utilisation_pct}%**; **{low.room_name}** is least used at **{low.utilisation_pct}%** → move small classes there.
- **{(conf.conflict_type == 'CAPACITY_EXCEEDED').sum()} classes** have more students than seats – all can move to larger free rooms.
- Busiest slot: **{heat.stack().idxmax()[0]} {heat.stack().idxmax()[1]}** with {int(heat.values.max())} rooms in use.
""")

# ------------------------------------------------------------------ CONFLICTS
elif page == "Conflicts":
    st.title("Conflict Report")
    conf = q("SELECT * FROM conflict")
    types = st.multiselect("Conflict type", list(TYPE_LABEL), default=list(TYPE_LABEL), format_func=TYPE_LABEL.get)
    view = conf[conf.conflict_type.isin(types)].fillna("")
    st.dataframe(view.drop(columns="id"), hide_index=True)
    st.download_button("⬇️ Download conflict report (CSV)", view.to_csv(index=False), "conflicts.csv")

    st.subheader("Conflict details with source records")
    if not view.empty:
        pick = st.selectbox("Select a conflict", view.index,
                            format_func=lambda i: f"{TYPE_LABEL[view.at[i, 'conflict_type']]} – "
                                                  f"{view.at[i, 'class_a']} {view.at[i, 'class_b'] or ''}")
        ids = [x for x in view.loc[pick, ["class_a", "class_b"]] if x]
        marks = ",".join("?" * len(ids))
        st.markdown("**Clean records involved (database):**")
        st.dataframe(q(f"""SELECT c.*, r.capacity, f.faculty_name FROM fact_class c
                           JOIN dim_room r ON r.room_id = c.room_id
                           LEFT JOIN dim_faculty f ON f.faculty_id = c.faculty_id
                           WHERE c.class_id IN ({marks})""", ids), hide_index=True)
        st.markdown("**Lineage – what the pipeline did to these records:**")
        lineage = pd.concat([
            q(f"SELECT 'cleaning' AS step, record_key AS class_id, issue, action FROM dq_exception "
              f"WHERE record_key IN ({marks})", ids),
            q(f"SELECT 'booking change' AS step, class_id, change_type AS issue, note AS action FROM booking_change "
              f"WHERE class_id IN ({marks})", ids)])
        if lineage.empty:
            st.caption("Loaded unchanged from raw data.")
        else:
            st.dataframe(lineage, hide_index=True)

# ------------------------------------------------------------------ TIMETABLE CRUD
elif page == "Timetable (CRUD)":
    st.title("Manage Timetable")
    rooms = q("SELECT room_id, room_name, capacity FROM dim_room ORDER BY rowid")
    fac = q("SELECT faculty_id, faculty_name FROM dim_faculty ORDER BY rowid")
    secs = q("SELECT section_id FROM dim_section ORDER BY rowid").section_id.tolist()
    room_opts, fac_opts = rooms.room_id.tolist(), [None] + fac.faculty_id.tolist()
    tab_v, tab_a, tab_e, tab_d = st.tabs(["📋 View", "➕ Add", "✏️ Edit", "🗑️ Delete"])

    with tab_v:
        df = q("SELECT * FROM fact_class ORDER BY date, start_time")
        f1, f2 = st.columns(2)
        days = f1.multiselect("Day", WORKING_DAYS)
        rms = f2.multiselect("Room", room_opts)
        if days:
            df = df[df.day.isin(days)]
        if rms:
            df = df[df.room_id.isin(rms)]
        st.dataframe(df, hide_index=True)

    def class_form(key, rec=None):
        rec = {k: (None if pd.isna(v) else v) for k, v in (rec or {}).items()}
        a, b, c = st.columns(3)
        cid = a.text_input("Class ID", rec.get("class_id", ""), disabled=bool(rec), key=key + "id")
        course = b.text_input("Course", rec.get("course", ""), key=key + "co")
        date = c.date_input("Date", pd.to_datetime(rec.get("date", "2026-12-07")), key=key + "dt")
        a, b, c = st.columns(3)
        start = a.time_input("Start", pd.to_datetime(rec.get("start_time", "09:40")).time(), step=300, key=key + "s")
        end = b.time_input("End", pd.to_datetime(rec.get("end_time", "10:35")).time(), step=300, key=key + "e")
        sec = c.selectbox("Section", secs, index=secs.index(rec["section_id"]) if rec else 0, key=key + "sec")
        a, b, c = st.columns(3)
        room = a.selectbox("Room", room_opts, index=room_opts.index(rec["room_id"]) if rec else 0, key=key + "r",
                           format_func=lambda r: f"{r} (cap {rooms.set_index('room_id').capacity[r]})")
        fid = b.selectbox("Faculty", fac_opts, index=fac_opts.index(rec.get("faculty_id")) if rec else 1,
                          key=key + "f", format_func=lambda f: "— none —" if f is None else f)
        n = c.number_input("Students", 1, 500, int(rec.get("student_count") or 30), key=key + "n")
        return dict(class_id=cid.strip().upper(), course=course.strip(), date=str(date),
                    day=pd.Timestamp(date).day_name(), start_time=start.strftime("%H:%M"),
                    end_time=end.strftime("%H:%M"), section_id=sec, room_id=room, faculty_id=fid,
                    student_count=int(n), duration_min=(end.hour * 60 + end.minute) - (start.hour * 60 + start.minute))

    def valid(v):
        if not v["class_id"] or not v["course"]:
            st.warning("Class ID and course are required.")
        elif v["duration_min"] <= 0:
            st.warning("End time must be after start time.")
        else:
            return True
        return False

    with tab_a:
        with st.form("add"):
            v = class_form("a")
            if st.form_submit_button("Add class") and valid(v):
                try:
                    write("""INSERT INTO fact_class (class_id,date,day,start_time,end_time,duration_min,course,
                             section_id,faculty_id,room_id,student_count,status,source)
                             VALUES (:class_id,:date,:day,:start_time,:end_time,:duration_min,:course,
                             :section_id,:faculty_id,:room_id,:student_count,'SCHEDULED','MANUAL')""", v)
                    report_new_conflicts(v["class_id"])
                except sqlite3.IntegrityError:
                    st.error(f"Class ID {v['class_id']} already exists.")

    with tab_e:
        ids = q("SELECT class_id FROM fact_class ORDER BY class_id").class_id.tolist()
        sel = st.selectbox("Class to edit", ids)
        if sel:
            rec = q("SELECT * FROM fact_class WHERE class_id=?", (sel,)).iloc[0].to_dict()
            with st.form("edit"):
                v = class_form("e" + sel, rec)
                status = st.selectbox("Status", ["SCHEDULED", "CANCELLED"], index=int(rec["status"] == "CANCELLED"))
                if st.form_submit_button("Update class") and valid(v):
                    v.update(status=status, class_id=sel)
                    write("""UPDATE fact_class SET date=:date, day=:day, start_time=:start_time, end_time=:end_time,
                             duration_min=:duration_min, course=:course, section_id=:section_id, faculty_id=:faculty_id,
                             room_id=:room_id, student_count=:student_count, status=:status, source='MANUAL'
                             WHERE class_id=:class_id""", v)
                    report_new_conflicts(sel)

    with tab_d:
        sel = st.selectbox("Class to delete", q("SELECT class_id FROM fact_class ORDER BY class_id").class_id, key="del")
        if st.button("Delete permanently", type="primary"):
            write("DELETE FROM fact_class WHERE class_id=?", (sel,))
            st.success(f"Deleted {sel}. Conflicts recalculated.")

# ------------------------------------------------------------------ ROOMS CRUD
elif page == "Rooms (CRUD)":
    st.title("Manage Rooms")
    st.dataframe(q(conflicts.UTILISATION_SQL, {"days": len(WORKING_DAYS), "hours": HOURS_PER_DAY}), hide_index=True)
    t_a, t_e, t_d = st.tabs(["➕ Add", "✏️ Edit capacity", "🗑️ Delete"])
    with t_a, st.form("room_add"):
        a, b, c, d = st.columns(4)
        rid, name = a.text_input("Room ID (e.g. S118)"), b.text_input("Name")
        cap, bld = c.number_input("Capacity", 1, 1000, 40), d.text_input("Building", "Block A")
        if st.form_submit_button("Add room"):
            rid = rid.strip().upper()
            if not pd.Series([rid]).str.match(ROOM_PATTERN)[0]:
                st.warning("Room ID must look like S118 or N614.")
            else:
                try:
                    write("INSERT INTO dim_room VALUES (?,?,?,?)", (rid, name or rid, int(cap), bld))
                    st.success(f"Room {rid} added.")
                except sqlite3.IntegrityError:
                    st.error("Room already exists.")
    rooms = q("SELECT * FROM dim_room").room_id.tolist()
    with t_e, st.form("room_edit"):
        rid = st.selectbox("Room", rooms)
        cap = st.number_input("New capacity", 1, 1000, 40)
        if st.form_submit_button("Update"):
            write("UPDATE dim_room SET capacity=? WHERE room_id=?", (int(cap), rid))
            st.success(f"{rid} capacity set to {cap}. Capacity conflicts recalculated.")
    with t_d:
        rid = st.selectbox("Room to delete", rooms, key="rdel")
        if st.button("Delete room", type="primary"):
            try:
                write("DELETE FROM dim_room WHERE room_id=?", (rid,))
                st.success(f"Deleted {rid}.")
            except sqlite3.IntegrityError:
                st.error(f"{rid} still has classes booked – referential integrity (foreign key) blocks the delete.")

# ------------------------------------------------------------------ DATA QUALITY
elif page == "Data Quality":
    st.title("Data Quality – Before vs After")
    from config import REPORTS_DIR
    dq = pd.read_csv(REPORTS_DIR / "quality_report.csv")
    score = dq[dq.check == "Quality score (%)"].iloc[0]
    a, b = st.columns(2)
    a.metric("Quality score – raw", f"{score.before}%")
    b.metric("Quality score – clean", f"{score.after}%", delta=f"+{float(score.after) - float(score.before):.1f}")
    checks = dq[~dq.check.isin(["Quality score (%)", "Total records"])]
    st.plotly_chart(px.bar(checks.melt("check", ["before", "after"], "stage", "issues"), x="issues", y="check",
                           color="stage", barmode="group", orientation="h", title="Issues per check",
                           color_discrete_map={"before": "#C15F3C", "after": "#788C5D"}))
    st.dataframe(dq, hide_index=True)
    st.subheader("Exception report (every fix / rejection)")
    ex = q("SELECT table_name, record_key, issue, severity, action, raw_record FROM dq_exception")
    acts = st.multiselect("Action", ex.action.str.split(" ").str[0].unique().tolist())
    st.dataframe(ex[ex.action.str.split(" ").str[0].isin(acts)] if acts else ex, hide_index=True)

# ------------------------------------------------------------------ PIPELINE
elif page == "Pipeline":
    st.title("ETL Pipeline")
    st.code("CSV x4 + API JSON  →  Ingest  →  Quality check  →  Clean / Standardise / Enrich  →  "
            "Apply booking changes  →  SQLite (star schema)  →  SQL conflict detection  →  Dashboard", language=None)
    st.warning("Re-running rebuilds the database from the raw files (manual edits are discarded).")
    if st.button("▶️ Run full pipeline", type="primary"):
        s = pipeline.run(verbose=False)
        st.success(f"Done in {s['duration_sec']} s – {s['raw_records']} raw → {s['clean_records']} clean records, "
                   f"{s['quarantined']} quarantined, {s['conflicts']} conflicts.")
    st.subheader("Run history")
    st.dataframe(q("SELECT * FROM pipeline_run ORDER BY run_id DESC"), hide_index=True)
    st.subheader("Database tables")
    t = st.selectbox("Table", q("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'").name)
    st.dataframe(q(f"SELECT * FROM {t}"), hide_index=True)
