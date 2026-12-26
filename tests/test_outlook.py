import unittest
from unittest.mock import patch

from sustech_companion import links as l
from sustech_companion import outlook_sync as o


class Outlook(unittest.TestCase):
    def setUp(self):
        class Clock(o.datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2037, 10, 1, tzinfo=tz)

        self.enterContext(patch.object(o, "datetime", Clock))
        self.db = o.c.database(":memory:")
        self.addCleanup(self.db.close)
        with (
            patch.object(o.c, "account", return_value="test"),
            patch.object(o.c, "database", return_value=self.db),
        ):
            o.l.connect()
        self.a = "sample@outlook.com"
        self.r = {
            "subject": "CS112 Project 6",
            "mid": "a",
            "domain": "mail.sustech.edu.cn",
            "date": "2037-09-01T00:00:01Z",
        }
        self.b = dict(
            o.plan(self.db, self.a, True), account=self.a, complete=True, rows=[self.r]
        )
        self.b["before"] = "2037-09-06T00:00:00Z"

    def test_sample(self):
        o.l.import_visible(
            self.db, [{"date": "2037-09-01", "subject": self.r["subject"]}]
        )
        self.b["rows"] += [
            self.r,
            dict(self.r, mid="b"),
            dict(self.r, domain="fakesustech.edu.cn"),
        ]
        x = o.apply(self.db, self.b)
        self.assertEqual(
            [x[k] for k in ("reused", "replayed", "added", "ignored")], [1, 1, 1, 1]
        )
        self.assertEqual(o.plan(self.db, self.a)["after"], "2037-09-03T00:00:00Z")
        with self.assertRaises(ValueError):
            o.apply(self.db, self.b)

    def test_new_rules(self):
        o.apply(self.db, self.b)
        self.assertFalse(o.plan(self.db, self.a)["backfillRecommended"])
        with patch.object(l, "SETTINGS", {"MA123": {"aliases": ["Demo"]}}):
            self.assertTrue(o.plan(self.db, self.a)["backfillRecommended"])

    def test_guard(self):
        for b in [
            dict(self.b, account="other@outlook.com"),
            dict(self.b, complete=False),
            dict(self.b, rows=[self.r, dict(self.r, mid="")]),
        ]:
            with self.assertRaises(ValueError):
                o.apply(self.db, b)
            self.assertEqual(o.plan(self.db, self.a)["cursor"], self.b["cursor"])
            self.assertEqual(
                self.db.execute("SELECT COUNT(*) FROM mail5").fetchone()[0], 0
            )


def setUpModule():
    import contextlib

    stack = contextlib.ExitStack()
    unittest.addModuleCleanup(stack.close)
    stack.enter_context(
        patch.multiple(
            l,
            COURSES={k: k for k in ("CS111", "CS112", "CS113", "CS114")},
            TERM="2037-2038-1",
            START="2037-09-01",
            END="2038-02-01",
            MAIL=True,
            YEAR=2037,
            SEASON="fall",
        )
    )

    stack.enter_context(
        patch.multiple(
            o,
            START=o.instant("2037-08-31T16:00:00Z"),
            END=o.instant("2038-01-31T16:00:00Z"),
        )
    )
