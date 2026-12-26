import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sustech_companion import campus as c
from sustech_companion import links as l
from sustech_companion import privacy, storage, views


class Protect(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.multiple(c, account=lambda: "fixture", ROOT=self.root, CFG={})
        )
        self.enterContext(
            patch.multiple(
                l, MAIL=True, COURSES={"MA101": "A", "MA102": "B"}, OJ={}, BASE=None
            )
        )
        self.db = l.connect()
        self.addCleanup(self.db.close)
        c.commit(self.db, {"assignments": ([], {})})

    def mail(self, code, task):
        x = dict(
            id=code + task,
            code=code,
            title=code + " Lab " + task,
            date=l.START,
            reviewDate=False,
        )
        with self.db:
            self.db.execute("INSERT INTO mail5 VALUES(?,?)", (x["id"], c.dump(x)))

    def test_partial(self):
        f = io.StringIO()
        with (
            patch.object(sys, "argv", ["companion", "exams", "--json"]),
            contextlib.redirect_stdout(f),
        ):
            c.main()
        x = json.loads(f.getvalue())
        self.assertFalse(x["complete"])
        self.assertEqual(x["missingSources"], ["exams"])

    def test_changes(self):
        for room in ["Demo 座位号：11", "Demo Seat no. 22"]:
            c.commit(
                self.db, {"exams": ([dict(title="demo", id="demo", room=room)], {})}
            )
        with patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(
                [], 0, c.dump({"items": c.changes(self.db, 0, "")}).encode()
            ),
        ):
            self.assertEqual(
                views.query("changes", {})["items"][0]["diff"]["room"], ["Demo", "Demo"]
            )

    def test_privacy(self):
        x = privacy.scrub(
            {
                "local": {"path": "private", "candidates": ["private"]},
                "mail": [{"title": "private", "bbAnnouncementMatches": ["private"]}],
                "oj": {"url": "private", "source": "private"},
            }
        )
        self.assertNotIn("private", str(x))

    def test_scope(self):
        self.mail("MA101", "1")
        self.mail("MA102", "2")
        l.linked(dict(refresh=True))
        with self.db:
            self.db.execute("DELETE FROM mail5 WHERE id='MA1022'")
        self.assertNotIn("MA102", str(l.linked(dict(course="MA101", refresh=True))))
        self.assertEqual(
            l.linked(dict(refresh=True))["changes"][0]["kind"], "missing_review"
        )
        self.mail("MA102", "2")
        self.assertEqual(l.linked(dict(refresh=True))["changes"][0]["kind"], "returned")
        self.assertFalse(l.linked({"task": "lab1"})["history"])
        with patch.object(l, "MAIL", False):
            self.assertEqual(
                l.linked(dict(refresh=True))["changes"][0]["kind"], "unverified"
            )

    def test_pages(self):
        for code in ["MA101", "MA102"]:
            for n in range(1, 62):
                self.mail(code, str(n))
        for offset, length in [(0, 60), (60, 60), (120, 2)]:
            page = l.linked({"offset": offset})
            self.assertEqual(len(page["items"]), length)
            self.assertEqual(
                page.get("nextOffset"), offset + 60 if offset < 120 else None
            )
        self.assertEqual(len(l.linked({"all": True})["items"]), 122)

    def test_clear(self):
        self.mail("MA101", "1")
        with self.assertRaises(RuntimeError):
            privacy.purge("mail")
        with contextlib.redirect_stdout(io.StringIO()):
            privacy.purge("mail", True)
        self.assertEqual(self.db.execute("select count(*) from mail5").fetchone()[0], 0)
        self.assertIn("assignments", c.coverage(self.db))

    def test_pending(self):
        c.commit(
            self.db,
            {
                "assignments": (
                    [
                        dict(
                            id="a",
                            state="not_attempted",
                            due="2000-01-01",
                            course="demo",
                            code="X",
                            title="a",
                        )
                    ],
                    {},
                )
            },
        )
        row = c.tasks(self.db, "", "", l.TERM, history=True)[0]
        self.assertTrue(row["needsReview"])
        self.assertEqual(row["category"], "overdue")

    def test_encryption(self):
        try:
            import sqlcipher3  # noqa: F401
        except ImportError:
            self.skipTest("optional SQLCipher")
        from unittest.mock import Mock

        vault = Mock()
        data = {}
        vault.set_password.side_effect = lambda s, k, v: data.update({k: v})
        vault.get_password.side_effect = lambda s, k: data.get(k)
        path = self.root / "demo.sqlite"
        with (
            patch.object(storage, "credential_store", return_value=vault),
            patch.dict(c.CFG, encrypted=True),
        ):
            db = c.database(path)
            c.commit(db, {"exams": ([{"id": "secret-fixture"}], {})})
            db.close()
            self.assertNotIn(
                b"secret-fixture", path.with_suffix(".cipher").read_bytes()
            )
            db = c.database(path)
            self.assertEqual(c.get(db, "exams")[0]["id"], "secret-fixture")
            db.close()
            data.clear()
            with self.assertRaises(RuntimeError):
                c.database(path)
