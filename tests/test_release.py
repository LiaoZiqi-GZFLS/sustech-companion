"""Public tree checks. Never include a matched secret in failure output."""

import re
import subprocess
import unittest
from pathlib import Path


class Release(unittest.TestCase):
    def test_tracked_files(self):
        root = Path(__file__).resolve().parents[1]
        if not (root / ".git").exists():
            self.skipTest("Source archive")
        names = (
            subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
            .decode()
            .split("\0")
        )
        for name in filter(None, names):
            if name == "vendor/sustech-cli":
                continue
            p = root / name
            if (
                p.suffix
                in (
                    ".sqlite",
                    ".db",
                    ".eml",
                    ".log",
                    ".zip",
                    ".json",
                    ".csv",
                    ".pdf",
                    ".cipher",
                )
                or p.is_symlink()
            ):
                self.fail("Private file type in index")
            data = p.read_text(encoding="utf-8")
            patterns = [
                r"(?i)[a-z]:[\\/]users[\\/][^\\/]+[\\/]",
                r"(?i)@mail\.sustech\.edu\.cn",
                r"\b1[12]\d{6}\b",
                r"gh[pousr]_[\w-]{20,}|github_pat_[\w-]{28,}|-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----",
            ]
            if any(re.search(expr, data) for expr in patterns):
                self.fail("Inspect tracked file " + name)
