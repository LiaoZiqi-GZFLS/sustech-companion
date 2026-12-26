import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sustech_companion import links as l


class Receipts(unittest.TestCase):
    def test_quota_is_distinct_from_compile_and_previous_accept(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.multiple(
                l,
                BASE=Path(tmp),
                COURSES={"CS101": "Demo"},
                YEAR=2030,
                SEASON="fall",
                START="2030-09-01",
                END="2031-02-01",
            ),
        ):
            folder = Path(tmp) / "Demo" / "OJ-test"
            folder.mkdir(parents=True)
            old = "a" * 24
            new = "b" * 24
            (folder / "records.html").write_text(
                f'<tr><a href="/d/cs101_2030fall/record/{old}">100 Accepted</a> P2 demo 2030-10-04 1:00:00</tr><tr><a href="/d/cs101_2030fall/record/{new}">0 Compile Error</a> P2 demo 2030-10-05 1:00:00</tr>'
            )
            (folder / "record.html").write_text(
                f'<link rel="canonical" href="/record/{new}">Submit By demo Problem P2 Submit At 2030-10-05 1:00:00 QUOTA_REJECTED No compiler executed'
            )
            x = l.compile_oj("demo", "CS101")["CS101", "project2"]
            self.assertEqual(x["records"], 2)
            self.assertEqual(x["latestObserved"]["status"], "QUOTA_REJECTED")
            self.assertEqual(x["accepted"]["score"], 100)
            self.assertEqual(l.compile_oj("other", "CS101"), {})

    def test_archive(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.multiple(
                l,
                BASE=Path(d),
                COURSES={"MA101": "Demo"},
                SETTINGS={
                    "MA101": {
                        "records": "list.html",
                        "archive": "saved/ok.zip",
                        "archive_note": "saved/readme.md",
                    }
                },
                YEAR=2030,
                SEASON="fall",
                START="2030-09-01",
                END="2031-02-01",
            ),
        ):
            root = Path(d) / "Demo"
            folder = root / "project2"
            (folder / "saved").mkdir(parents=True)
            url = "/d/ma101_2030fall/record/" + "a" * 24
            (root / "list.html").write_text(
                f'<tr><a href="{url}">100 Accepted</a> P2 demo 2030-10-04 1:00:00</tr>'
            )
            (folder / "saved/ok.zip").write_bytes(b"sample")
            (folder / "submission.zip").write_bytes(b"other")
            note = folder / "saved/readme.md"
            note.write_text("unrelated")
            self.assertNotIn(
                "defaultEqualsArchive",
                l.compile_oj("demo", "MA101")["MA101", "project2"],
            )
            note.write_text("https://oj.sqlab.fun" + url)
            self.assertFalse(
                l.compile_oj("demo", "MA101")["MA101", "project2"][
                    "defaultEqualsArchive"
                ]
            )

    def test_custom_course(self):
        with patch.multiple(
            l, COURSES={"MA101": "Math"}, ALIASES={"MA101": ["Calculus"]}, BASE=None
        ):
            self.assertEqual(l.course("Calculus assignment 3"), "MA101")
            self.assertEqual(l.course("[MA-101]"), "MA101")
            self.assertFalse(l.local())
