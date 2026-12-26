import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sustech_companion import campus
from sustech_companion import views as phase4


class PhaseFour(unittest.TestCase):
    def sample(self, status=404):
        return {
            "coursesMatched": 1,
            "coursesScanned": 1,
            "partial": True,
            "failures": [
                {
                    "stage": "attempts",
                    "columnId": "27",
                    "courseId": "_7_1",
                    "status": status,
                }
            ],
            "assignments": [
                {
                    "courseId": "_7_1",
                    "assignment": {
                        "title": "A",
                        "id": "27",
                        "contentId": "23",
                        "grading": {},
                    },
                }
            ],
        }

    def diagnostic(self, reason):
        result = SimpleNamespace(
            returncode=0, stdout=json.dumps({"_7_1:27": {"reason": reason}})
        )
        with (
            patch.object(campus, "cli", return_value=self.sample()),
            patch("subprocess.run", return_value=result),
        ):
            return campus.bb("assignments")

    def test_restricted(self):
        for reason in ("content_restricted", "test_no_attempt_evidence", "unconfirmed"):
            rows, meta = self.diagnostic(reason)
            self.assertEqual(rows[0]["state"], "unknown")
            self.assertEqual(meta["unknown"], 1)

    def test_form(self):
        rows, meta = self.diagnostic("empty_individual_form")
        self.assertEqual(rows[0]["state"], "not_attempted")
        self.assertEqual(meta["unknown"], 0)

    def test_network(self):
        with (
            patch.object(campus, "cli", return_value=self.sample(500)),
            patch("subprocess.run") as sub,
        ):
            self.assertEqual(campus.bb("assignments")[1]["unknown"], 1)
            sub.assert_not_called()

    def test_guard(self):
        with self.assertRaises(RuntimeError):
            phase4.query("bb submit", {})
        with (
            patch.object(phase4, "checked", return_value="test"),
            patch.object(
                campus,
                "cli",
                return_value={"courses": [{"id": "_7_1", "courseCode": "CS"}]},
            ),
            self.assertRaises(RuntimeError),
        ):
            phase4.materials("CS", "../other", "sync")

    def test_duplicate_course(self):
        with (
            patch.object(phase4, "checked", return_value="test"),
            patch.object(
                campus,
                "cli",
                return_value={
                    "courses": [
                        {"id": "_7_1", "courseCode": "CS"},
                        {"id": "_8_1", "courseCode": "CS"},
                    ]
                },
            ),
            self.assertRaises(RuntimeError),
        ):
            phase4.materials("CS", "all", "sync")
