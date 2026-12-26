import json
import unittest
from email.message import EmailMessage
from unittest.mock import patch

from sustech_companion import links as l


def eml(title):
    msg = EmailMessage()
    msg["Subject"] = title
    msg["Date"] = "Tue, 22 Dec 2037 15:00:00 +0800"
    msg.set_content("body-must-not-be-stored")
    return msg.as_bytes()


class Linking(unittest.TestCase):
    def test_scope(self):
        self.assertIsNone(l.header(eml("CS111 CS114 Project 2")))
        self.assertIsNone(l.header(eml("Unrelated")))
        self.assertIsNone(l.header(eml("CS111 Project 2").replace(b"2037", b"2036")))
        self.assertEqual(l.task("CS111", "Practice 11 ANN 提交"), "lab11")
        self.assertEqual(l.task("CS111", "Lab6&7"), "lab6&7")
        self.assertEqual(l.task("CS113", "Lab assignment 2 report"), "labassignment2")

    def test_join(self):
        db = l.c.database(":memory:")
        with (
            patch.object(l.c, "account", return_value="test"),
            patch.object(l.c, "database", return_value=db),
        ):
            l.connect()
        raw = eml("[CS112] Project 6 延期")
        self.assertEqual(l.import_headers(db, [raw, raw], "test")["added"], 1)
        l.c.commit(
            db,
            {
                "assignments": (
                    [
                        {
                            "id": "one",
                            "course": "Demo Fall 2037",
                            "code": "CS112",
                            "title": "Project6",
                            "state": "submitted",
                            "due": "2037-12-15",
                        }
                    ],
                    {},
                )
            },
        )
        key = ("CS112", "project6")
        row = l.join_data(
            db, {key: {"files": 1}}, {key: {"defaultEqualsArchive": False}}
        )["CS112/project6"]
        self.assertEqual(len(row["mail"]), 1)
        self.assertIn("review_mail_date", row["flags"])
        self.assertIn("different_local_package", row["flags"])
        self.assertEqual(row["bb"][0]["due"], "2037-12-15")
        self.assertNotIn("body-must", json.dumps(row))
        db.close()

    def test_stale(self):
        db = l.c.database(":memory:")
        db.execute("CREATE TABLE mail5(id TEXT, payload TEXT)")
        l.c.commit(
            db,
            {
                "assignments": (
                    [
                        {
                            "id": "old",
                            "course": "2037秋",
                            "code": "CS111",
                            "title": "Project 2",
                            "due": "2036-05-01",
                        }
                    ],
                    {},
                )
            },
        )
        items = l.join_data(db, {("CS111", "project2"): {"files": 1}}, {})
        self.assertFalse(items["CS111/project2"]["bb"])
        self.assertIn("CS111/review-old", items)
        db.close()

    def test_hydro(self):
        tr = (
            '<tr><a href="/d/cs112_2037fall/record/'
            + "a" * 24
            + '">100 Accepted</a> P6 Demo demoUser 2037-12-9 1:23:00</tr>'
        )
        self.assertEqual(len(l.hydro(tr + tr, "demoUser", "CS112")), 1)
        self.assertFalse(l.hydro(tr, "otherUser", "CS112"))


class SchoolInbox(unittest.TestCase):
    def test_header_link(self):
        with (
            patch.object(l.c, "account", return_value="test"),
            patch.object(l.c, "ROOT", l.Path(":memory:")),
            patch.object(l.c, "database", return_value=l.c.database(":memory:")),
        ):
            db = l.connect()
        self.addCleanup(db.close)
        row = {
            "subject": "CS111 Deadline for Project 2 is December 15 at 11:45 PM",
            "date": "2037-12-23",
        }
        self.assertEqual(l.import_visible(db, [row, row])["added"], 1)
        msg = json.loads(db.execute("select payload from mail5").fetchone()[0])
        l.check_deadline(msg, [{"due": "2037-12-15T23:59:00+08:00"}])
        self.assertTrue(msg["deadlineConflict"])
        self.assertTrue(msg["reviewDate"])
        self.assertEqual(msg["deadlineHint"], "2037-12-15T23:45:00+08:00")

    def test_ambiguous(self):
        m = {"title": "Deadline for Project 2 is December 15 at 11:45 PM"}
        l.check_deadline(m, [{"due": None}, {"due": "2037-12-15"}])
        self.assertNotIn("deadlineHint", m)


def setUpModule():
    import contextlib

    stack = contextlib.ExitStack()
    unittest.addModuleCleanup(stack.close)
    stack.enter_context(
        patch.multiple(
            l,
            SETTINGS={"CS113": {"style": "network"}},
            COURSES={k: k for k in ("CS111", "CS112", "CS113", "CS114")},
            TERM="2037-2038-1",
            START="2037-09-01",
            END="2038-02-01",
            MAIL=True,
            YEAR=2037,
            SEASON="fall",
        )
    )
