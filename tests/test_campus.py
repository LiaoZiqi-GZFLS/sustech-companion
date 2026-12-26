import unittest
from datetime import date

from sustech_companion import campus as c


class Tests(unittest.TestCase):
    def setUp(self):
        self.db = c.database(":memory:")
        self.x = {
            "id": "a",
            "title": "test",
            "state": "submitted",
            "due": "2037-12-27T00:00:00+08:00",
            "course": "CS Fall 2037",
            "code": "CS",
        }
        self.put([self.x])

    def tearDown(self):
        self.db.close()

    def put(self, rows, **meta):
        last = c.commit(self.db, {"assignments": (rows, meta)})
        return [x["kind"] for x in c.changes(self.db, last, "")]

    def test_repeat(self):
        self.assertEqual(self.put([self.x]), [])
        self.assertEqual(c.changes(self.db, 0, ""), [])
        self.assertEqual(c.coverage(self.db)["assignments"]["written"], 0)

    def test_changes(self):
        row = dict(self.x, due="2038-01-02")
        self.assertEqual(self.put([row]), ["rescheduled"])
        self.assertEqual(
            self.put([dict(row, state="completed")]), ["submission_changed"]
        )
        self.assertEqual(self.put([dict(row, cancelled=True)]), ["cancelled"])
        self.assertEqual(len(c.changes(self.db, 1, "")), 2)

    def test_partial(self):
        self.assertEqual(self.put([], partial=True), [])
        self.assertEqual(c.get(self.db, "assignments"), [self.x])
        self.assertEqual(self.put([]), ["missing_review"])
        self.assertEqual(self.put([]), [])
        self.assertEqual(self.put([self.x]), ["returned"])

    def test_rolling(self):
        c.commit(self.db, {"tao": ([self.x], {})})
        c.commit(self.db, {"tao": ([], {})})
        self.assertEqual(c.changes(self.db, 0, ""), [])

    def test_unknown(self):
        row = dict(self.x, state="unknown")
        self.assertEqual(self.put([row], partial=True), ["review"])
        self.assertEqual(self.put([row], partial=True), [])
        self.assertEqual(
            c.get(self.db, "assignments")[0]["lastKnownState"], "submitted"
        )

    def test_login_expired(self):
        c.commit(self.db, {"assignments": "LOGIN_REQUIRED"})
        self.assertEqual(c.coverage(self.db)["assignments"]["status"], "failed")
        self.assertEqual(c.get(self.db, "assignments"), [self.x])

    def test_atomicity(self):
        with self.assertRaises(ValueError):
            c.commit(self.db, {"assignments": ([], {}), "bad": ([self.x, self.x], {})})
        self.assertEqual(c.get(self.db, "assignments"), [self.x])

    def test_task_window(self):
        undated = dict(self.x, id="b", due=None)
        self.assertEqual(self.put([self.x, undated]), ["added"])
        self.assertEqual(
            len(c.tasks(self.db, "2037-12-26", "2037-12-27", "2037-2038-1")), 1
        )
        self.assertEqual(
            len(c.tasks(self.db, "2037-12-26", "2037-12-28", "2037-2038-1")), 2
        )
        self.assertFalse(c.current_course("Fall 2036", "2037-2038-1"))

    def test_dates(self):
        cal = {
            "teachingStart": "2037-09-07",
            "teachingEnd": "2037-12-27",
            "holidays": [],
            "compensatories": [
                {"date": "2037-09-20", "weekType": "odd", "workday": "Friday"}
            ],
        }
        rows = [{"day": 5, "weeks": [3]}]
        self.assertEqual(len(c.classes(date(2037, 9, 20), cal, rows)), 1)
        self.assertEqual(c.classes(date(2037, 9, 21), cal, rows), [])
        self.assertEqual(c.default_term(date(2038, 1, 1)), "2037-2038-1")


if __name__ == "__main__":
    unittest.main()
