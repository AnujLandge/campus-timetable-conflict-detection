"""STAGE 5 - CONFLICT DETECTION (pure SQL on the database)
Two bookings overlap when:   A.start < B.end  AND  B.start < A.end
(back-to-back classes 08:45-09:40 and 09:40-10:35 do NOT overlap).
A self-join pairs every class with every other class on the same date that
shares a room or faculty; a.class_id < b.class_id reports each pair once.
Student groups use the section_cover bridge (see SECTION_SQL below).
Re-run after every add / edit / delete in the app, so clashes are caught live.
Module owner: Anuj Landge (G2) · AI-assisted, see README → AI usage
"""
import pandas as pd
from config import HOURS_PER_DAY, WORKING_DAYS

ACTIVE = "a.status != 'CANCELLED' AND b.status != 'CANCELLED'"
OVERLAP = "a.date = b.date AND a.class_id < b.class_id AND a.start_time < b.end_time AND b.start_time < a.end_time"


def _pair_sql(kind: str, col: str) -> str:
    return f"""
    SELECT '{kind}' AS conflict_type, a.{col} AS resource, a.date, a.class_id AS class_a, b.class_id AS class_b,
           a.course || ' ' || a.start_time || '-' || a.end_time || '  vs  ' ||
           b.course || ' ' || b.start_time || '-' || b.end_time AS detail
    FROM fact_class a JOIN fact_class b ON a.{col} = b.{col} AND {OVERLAP}
    WHERE {ACTIVE} AND a.{col} IS NOT NULL"""


CAPACITY_SQL = """
    SELECT 'CAPACITY_EXCEEDED' AS conflict_type, c.room_id AS resource, c.date, c.class_id AS class_a,
           NULL AS class_b,
           c.student_count || ' students in ' || r.room_name || ' (capacity ' || r.capacity ||
           ', short by ' || (c.student_count - r.capacity) || ')' AS detail
    FROM fact_class c JOIN dim_room r ON r.room_id = c.room_id
    WHERE c.status != 'CANCELLED' AND c.student_count > r.capacity"""

# Student-group clash: the same group twice, OR a whole class (e.g. TY10) at the same time as one
# of its own lab batches / elective groups (TY10-A, PE-IOT). Batches A and B, or the three
# electives, may run in parallel because their students are different.
SECTION_SQL = f"""
    SELECT DISTINCT 'SECTION_CLASH' AS conflict_type, ca.class_group AS resource, a.date,
           a.class_id AS class_a, b.class_id AS class_b,
           a.section_id || ' ' || a.course || ' ' || a.start_time || '-' || a.end_time || '  vs  ' ||
           b.section_id || ' ' || b.course || ' ' || b.start_time || '-' || b.end_time AS detail
    FROM fact_class a JOIN fact_class b ON {OVERLAP}
    JOIN section_cover ca ON ca.section_id = a.section_id
    JOIN section_cover cb ON cb.section_id = b.section_id AND cb.class_group = ca.class_group
    WHERE {ACTIVE}
      AND (a.section_id = b.section_id OR a.section_id = ca.class_group OR b.section_id = cb.class_group)"""

DETECT_SQL = " UNION ALL ".join([_pair_sql("ROOM_CLASH", "room_id"),
                                 _pair_sql("FACULTY_CLASH", "faculty_id"),
                                 SECTION_SQL,
                                 CAPACITY_SQL]) + " ORDER BY conflict_type, date, class_a"


def detect(conn) -> pd.DataFrame:
    """Recompute all conflicts and store them in the `conflict` table."""
    found = pd.read_sql(DETECT_SQL, conn)
    conn.execute("DELETE FROM conflict")
    found.to_sql("conflict", conn, if_exists="append", index=False)
    conn.commit()
    return found


UTILISATION_SQL = """
    SELECT r.room_id, r.room_name, r.capacity,
           ROUND(COALESCE(SUM(c.duration_min), 0) / 60.0, 1)                       AS booked_hours,
           ROUND(100.0 * COALESCE(SUM(c.duration_min), 0) / 60.0 / (:days * :hours), 1) AS utilisation_pct,
           ROUND(100.0 * AVG(1.0 * c.student_count / r.capacity), 1)                AS avg_seat_fill_pct,
           COUNT(c.class_id)                                                        AS classes
    FROM dim_room r
    LEFT JOIN fact_class c ON c.room_id = r.room_id AND c.status != 'CANCELLED'
    GROUP BY r.room_id ORDER BY utilisation_pct DESC"""


def room_utilisation(conn, days=len(WORKING_DAYS), hours=HOURS_PER_DAY) -> pd.DataFrame:
    return pd.read_sql(UTILISATION_SQL, conn, params={"days": days, "hours": hours})
