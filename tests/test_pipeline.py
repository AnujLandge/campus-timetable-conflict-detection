"""Automated tests.  Run:  python -m unittest discover tests -v
Module owner: Ayush More (G2) · AI-assisted, see README → AI usage
"""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import conflicts  # noqa: E402
import pipeline  # noqa: E402
import transform  # noqa: E402
from config import DB_PATH  # noqa: E402


class TestCleaning(unittest.TestCase):
    def test_room_codes_standardised(self):
        for raw in ["s-115", "S 115", " s115 "]:
            self.assertEqual(transform.std_room(raw), "S115")

    def test_time_zero_padded(self):
        self.assertEqual(transform.std_time("8:45"), "08:45")
        self.assertIsNone(transform.std_time("nine"))


class TestPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = pipeline.run(verbose=False)
        cls.conn = sqlite3.connect(DB_PATH)

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def pairs(self, kind):
        rows = self.conn.execute("SELECT class_a, class_b FROM conflict WHERE conflict_type=?", (kind,))
        return {tuple(r) for r in rows}

    def test_record_counts(self):
        self.assertEqual(self.summary["raw_records"], 53)
        self.assertEqual(self.summary["clean_records"], 50)   # -1 duplicate, -2 quarantined
        self.assertEqual(self.summary["quarantined"], 2)       # C051 (end<start), C052 (room S999)

    def test_quality_improves(self):
        self.assertGreater(self.summary["quality_after"], self.summary["quality_before"])

    def test_known_conflicts_detected(self):
        self.assertIn(("C014", "C041"), self.pairs("ROOM_CLASH"))
        self.assertIn(("C013", "C039"), self.pairs("ROOM_CLASH"))     # created by booking change BC02
        self.assertIn(("C011", "C037"), self.pairs("FACULTY_CLASH"))
        self.assertIn(("C027", "C048"), self.pairs("FACULTY_CLASH"))
        self.assertIn(("C046", "C047"), self.pairs("SECTION_CLASH"))  # whole TY10 vs its batch A lab
        cap = {a for a, _ in self.pairs("CAPACITY_EXCEEDED")}
        self.assertTrue({"C009", "C021", "C029", "C036"} <= cap)       # C036 count filled from section

    def test_outlier_fixed(self):
        n = self.conn.execute("SELECT student_count FROM fact_class WHERE class_id='C024'").fetchone()[0]
        self.assertEqual(n, 66)                                        # raw 660 was an IQR outlier

    def test_back_to_back_and_parallel_batches_are_not_clashes(self):
        sec = self.pairs("SECTION_CLASH")
        self.assertNotIn(("C001", "C002"), sec)   # TY9 08:45-09:40 then 09:40-10:35
        self.assertNotIn(("C003", "C004"), sec)   # batch A and batch B labs in parallel
        self.assertNotIn(("C008", "C009"), sec)   # electives in parallel

    def test_cancelled_class_ignored(self):
        status = self.conn.execute("SELECT status FROM fact_class WHERE class_id='C035'").fetchone()[0]
        self.assertEqual(status, "CANCELLED")

    def test_new_booking_is_caught_live(self):
        self.conn.execute("""INSERT INTO fact_class VALUES ('T999','2026-12-07','Monday','08:45','09:40',55,
                             'Test','TY9-A','PRJ','S403',20,'SCHEDULED','MANUAL')""")
        found = conflicts.detect(self.conn)        # TY9-A cannot be in a lab while TY9 has ML (C001)
        self.assertFalse(found[(found.class_a == "T999") | (found.class_b == "T999")].empty)
        self.conn.execute("DELETE FROM fact_class WHERE class_id='T999'")
        conflicts.detect(self.conn)


if __name__ == "__main__":
    unittest.main()
