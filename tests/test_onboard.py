import io
import json
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from sustech_companion import links as l
from sustech_companion import onboard as o
from sustech_companion import settings


class Wizard(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.multiple(
                settings,
                HOME=self.root,
                CONFIG=self.root / "config.toml",
                BASE=None,
                COURSES={},
                CFG={},
            )
        )
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_demo(self):
        with (
            patch.object(o.c, "cli", side_effect=AssertionError),
            redirect_stdout(io.StringIO()) as f,
        ):
            o.demo()
        self.assertTrue(json.loads(f.getvalue())["synthetic"])

    def test_agents(self):
        for name, file in [
            ("cursor", "mcp.json"),
            ("claude", "claude_desktop_config.json"),
            ("codex", "config.toml"),
        ]:
            path = self.root / name
            path.mkdir()
            target = path / file
            target.write_text("other = 1" if name == "codex" else '{"other":1}')
            o.agent(name, path, name == "codex")
            self.assertEqual(
                (tomllib.loads if name == "codex" else json.loads)(
                    target.read_text("utf8")
                )["other"],
                1,
            )
            with self.assertRaises(RuntimeError):
                o.agent(name, path)
        self.assertTrue(
            (self.root / "codex/skills/sustech-companion/SKILL.md").exists()
        )

    def test_courses(self):
        (self.root / "CN").mkdir()
        self.assertEqual(
            o.recommend("MA101", "Computer Networks Fall 2037", self.root), "CN"
        )
        with (
            patch.object(o.c, "account", return_value="fixture"),
            patch.object(
                o, "discover", return_value={"MA101": "Computer Networks Fall 2037"}
            ),
        ):
            o.main(["--yes", "--projects", str(self.root)])
        cfg = settings.read_config(settings.CONFIG)
        self.assertEqual(cfg["courses"]["MA101"]["style"], "network")
        self.assertFalse(cfg["mail"]["enabled"])

    def test_rules(self):
        with patch.multiple(
            l,
            ALIASES={"MA101": ["计算机网络"]},
            SETTINGS={"MA101": {"style": "network"}},
        ):
            self.assertEqual(
                l.match_reason("MA101", "计算机网络专题讲座"), "weak_alias"
            )
            self.assertEqual(
                l.match_reason("MA101", "计算机网络：考试规定"), "course_context"
            )
            self.assertEqual(l.task("MA101", "课程project组队"), "project1")
            self.assertIsNone(l.task("MA101", "Presentation邀请"))
        for name in ("../bad", "/bad", "x:/bad"):
            settings.CONFIG.write_text('[courses.MA101]\narchive="' + name + '"')
            with self.assertRaises(ValueError):
                settings.read_config(settings.CONFIG)

    def test_stage_guards(self):
        from sustech_companion.outlook_sync import transfer

        with self.assertRaises(ValueError):
            transfer("discard", "../bad")
        with redirect_stdout(io.StringIO()) as f:
            transfer("stage", "")
        stage = json.loads(f.getvalue())
        self.assertRegex(stage["folder"], r"^bridge-[a-f0-9]{32}$")
        Path(stage["path"]).write_text("bad")
        with self.assertRaises(json.JSONDecodeError):
            transfer("consume", stage["folder"])
        self.assertFalse(Path(stage["path"]).parent.exists())

    def test_stage_cleanup_with_alias(self):
        from sustech_companion.outlook_sync import transfer

        (self.root / "alias").mkdir()
        with (
            patch.object(settings, "HOME", self.root / "alias" / ".."),
            redirect_stdout(io.StringIO()) as buf,
        ):
            transfer("stage", "")
            stage = json.loads(buf.getvalue())
            transfer("discard", stage["folder"])
            transfer("discard", stage["folder"])
            self.assertFalse(Path(stage["path"]).parent.exists())
