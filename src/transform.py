"""STAGE 3 - TRANSFORMATION (clean, standardise, enrich)
Every fix or rejection is written to an exception log, so the result is auditable:
  removed  -> duplicate dropped
  fixed    -> value standardised (room code, time, day)
  filled   -> missing value filled from another source (section strength)
  flagged  -> kept, but needs human attention (no faculty assigned)
  quarantined -> invalid record kept OUT of the clean table
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
import re
import pandas as pd


def std_room(code) -> str | None:
    """'r-103', 'R 104', ' r105 '  ->  'R103', 'R104', 'R105'"""
    if pd.isna(code):
        return None
    return re.sub(r"[^A-Z0-9]", "", str(code).upper()) or None


def std_time(t) -> str | None:
    """'9:00' -> '09:00'. Zero-padding matters: SQL compares times as text."""
    try:
        return pd.to_datetime(str(t).strip(), format="%H:%M").strftime("%H:%M")
    except (ValueError, TypeError):
        return None


def _minutes(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


class ExceptionLog:
    def __init__(self):
        self.rows = []

    def add(self, table, key, issue, severity, action, record=None):
        raw = "" if record is None else str({k: v for k, v in dict(record).items() if pd.notna(v)})
        self.rows.append(dict(table_name=table, record_key=key, issue=issue,
                              severity=severity, action=action, raw_record=raw))

    def frame(self) -> pd.DataFrame:
        return pd.DataFrame(self.rows, columns=["table_name", "record_key", "issue",
                                                "severity", "action", "raw_record"])


# ---------- master (dimension) data ----------
def clean_rooms(df, log):
    df = df.apply(lambda c: c.str.strip())
    df["room_id"] = df["room_id"].map(std_room)
    df["capacity"] = pd.to_numeric(df["capacity"], errors="coerce").astype("Int64")
    for _, r in df[df.duplicated("room_id")].iterrows():
        log.add("rooms", r.room_id, "Duplicate room record", "INFO", "removed", r)
    return df.drop_duplicates("room_id").reset_index(drop=True)


def clean_faculty(df, log):
    df = df.apply(lambda c: c.str.strip())
    df["faculty_id"] = df["faculty_id"].str.upper()
    for _, r in df[df.duplicated("faculty_id")].iterrows():
        log.add("faculty", r.faculty_id, "Duplicate faculty ID (different spelling)", "INFO", "removed", r)
    return df.drop_duplicates("faculty_id").reset_index(drop=True)


def clean_sections(df, log):
    df = df.apply(lambda c: c.str.strip())
    df["section_id"] = df["section_id"].str.upper()
    df["strength"] = pd.to_numeric(df["strength"], errors="coerce").astype("Int64")
    return df.drop_duplicates("section_id").reset_index(drop=True)


# ---------- timetable (fact) data ----------
def clean_timetable(tt, rooms, faculty, sections, log):
    tt = tt.apply(lambda c: c.str.strip())
    tt["class_id"] = tt["class_id"].str.upper()

    # 1. duplicates: exact copies first, then repeated class IDs
    for _, r in tt[tt.duplicated()].iterrows():
        log.add("timetable", r.class_id, "Exact duplicate row", "WARNING", "removed", r)
    tt = tt.drop_duplicates()
    for _, r in tt[tt.duplicated("class_id")].iterrows():
        log.add("timetable", r.class_id, "Duplicate class ID", "WARNING", "removed", r)
    tt = tt.drop_duplicates("class_id").copy()

    # 2. standardise formats
    for i, r in tt.iterrows():
        room, s, e = std_room(r.room_id), std_time(r.start_time), std_time(r.end_time)
        if room != r.room_id:
            log.add("timetable", r.class_id, f"Room code '{r.room_id}' -> '{room}'", "INFO", "fixed", r)
        if (s, e) != (r.start_time, r.end_time):
            log.add("timetable", r.class_id, f"Time '{r.start_time}' -> '{s}'", "INFO", "fixed", r)
        tt.at[i, "room_id"], tt.at[i, "start_time"], tt.at[i, "end_time"] = room, s, e
    real_day = pd.to_datetime(tt["date"], errors="coerce").dt.day_name()
    for _, r in tt[tt["day"] != real_day].iterrows():
        log.add("timetable", r.class_id, f"Day '{r.day}' corrected from date", "INFO", "fixed", r)
    tt["day"] = real_day
    tt["section"] = tt["section"].str.upper()

    # 3. enrich: missing / non-numeric student count <- section strength
    tt["student_count"] = pd.to_numeric(tt["student_count"], errors="coerce")
    strength = sections.set_index("section_id")["strength"]
    for i, r in tt[tt["student_count"].isna()].iterrows():
        tt.at[i, "student_count"] = strength.get(r.section)
        log.add("timetable", r.class_id, "Missing/invalid student count", "WARNING",
                f"filled with section {r.section} strength ({strength.get(r.section)})", r)
    # 3b. outliers: above Q3 + 1.5*IQR AND bigger than the group's enrolment -> impossible (a typo)
    q1, q3 = tt["student_count"].quantile([0.25, 0.75])
    upper = q3 + 1.5 * (q3 - q1)
    for i, r in tt[tt["student_count"] > upper].iterrows():
        if r.student_count > strength.get(r.section, 0):
            log.add("timetable", r.class_id, f"Outlier student count {int(r.student_count)} (IQR limit {upper:.0f})",
                    "WARNING", f"fixed to section {r.section} strength ({strength.get(r.section)})", r)
            tt.at[i, "student_count"] = strength.get(r.section)
    tt["student_count"] = tt["student_count"].astype("Int64")

    # 4. missing faculty: keep the class, but flag it
    for _, r in tt[tt["faculty_id"].isna()].iterrows():
        log.add("timetable", r.class_id, "No faculty assigned", "WARNING", "flagged", r)

    # 5. quarantine records that cannot be trusted
    bad = pd.Series(False, index=tt.index)
    for i, r in tt.iterrows():
        reason = None
        if pd.isna(r.start_time) or pd.isna(r.end_time) or pd.isna(r.date):
            reason = "Missing/invalid date or time"
        elif _minutes(r.end_time) <= _minutes(r.start_time):
            reason = f"End time {r.end_time} is not after start {r.start_time}"
        elif r.room_id not in set(rooms.room_id):
            reason = f"Room {r.room_id} does not exist in room master"
        elif pd.notna(r.faculty_id) and r.faculty_id not in set(faculty.faculty_id):
            reason = f"Faculty {r.faculty_id} does not exist"
        if reason:
            bad[i] = True
            log.add("timetable", r.class_id, reason, "ERROR", "quarantined", r)
    tt = tt[~bad].copy()

    tt["duration_min"] = tt["end_time"].map(_minutes) - tt["start_time"].map(_minutes)
    tt["status"], tt["source"] = "SCHEDULED", "RAW"
    return tt.rename(columns={"section": "section_id"}).reset_index(drop=True)


def apply_booking_changes(tt, changes, rooms, log):
    """Apply API booking changes in time order. Returns (timetable, change_table)."""
    ch = changes.copy()
    ch["class_id"] = ch["class_id"].str.upper().str.strip()
    if "new_room_id" in ch:
        ch["new_room_id"] = ch["new_room_id"].map(std_room)
    for _, r in ch[ch.duplicated("change_id")].iterrows():
        log.add("booking_changes", r.change_id, "Duplicate change from API", "INFO", "removed", r)
    ch = ch.drop_duplicates("change_id").sort_values("changed_at").reset_index(drop=True)
    ch["applied"], ch["note"] = 0, ""

    tt = tt.set_index("class_id")
    for i, c in ch.iterrows():
        if c.class_id not in tt.index:
            ch.at[i, "note"] = "class not found"
            log.add("booking_changes", c.change_id, f"Change refers to unknown class {c.class_id}",
                    "ERROR", "rejected", c)
            continue
        if c.change_type == "ROOM_CHANGE":
            if c.new_room_id not in set(rooms.room_id):
                ch.at[i, "note"] = "unknown room"
                continue
            tt.at[c.class_id, "room_id"] = c.new_room_id
        elif c.change_type == "RESCHEDULE":
            s, e = std_time(c.new_start_time), std_time(c.new_end_time)
            tt.at[c.class_id, "start_time"], tt.at[c.class_id, "end_time"] = s, e
            tt.at[c.class_id, "duration_min"] = _minutes(e) - _minutes(s)
        elif c.change_type == "CANCEL":
            tt.at[c.class_id, "status"] = "CANCELLED"
        tt.at[c.class_id, "source"] = "CHANGED"
        ch.at[i, "applied"], ch.at[i, "note"] = 1, "applied"
    return tt.reset_index(), ch
