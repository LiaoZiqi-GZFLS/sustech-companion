import tempfile
import unittest
from pathlib import Path

from sustech_companion import settings as s


class Settings(unittest.TestCase):
    def test_window(self):
        self.assertEqual(s.window("2029-2030-2"), ("2030-02-01", "2030-07-01"))
        self.assertEqual(s.window("2029-2030-3"), ("2030-07-01", "2030-09-01"))

    def test_private(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            self.assertEqual(s.read_config(path), {})
            for x in [
                'term="../"',
                '[courses.CS100]\nfolder="../"',
                '[projects]\nroot="."',
                '[mail]\nenabled="false"',
                '[oj]\nCS100="network"',
            ]:
                path.write_text(x)
                with self.assertRaises(ValueError):
                    s.read_config(path)
