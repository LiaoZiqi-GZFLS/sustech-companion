import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sustech_companion import campus, links
from sustech_companion import maintenance as m
from sustech_companion import settings as cfg


class Maintenance(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name).resolve()
        self.home = root / "home"
        self.source = root / "source"
        self.source.mkdir()
        self.enterContext(
            patch.multiple(
                cfg,
                HOME=self.home,
                ROOT=self.home / "data",
                CONFIG=self.home / "config.toml",
                CFG={},
                COURSES={},
            )
        )
        self.enterContext(patch.object(campus, "account", return_value="demo"))
        self.db = self.source / ("demo-" + links.TERM + ".sqlite")
        with sqlite3.connect(self.db) as db:
            db.executescript(
                "create table item(k); insert into item values(1); create table status(src); create table change(seq);"
            )
        db.close()

    def test_migration(self):
        self.assertFalse(m.migrate(self.source, False)["applied"])
        self.assertFalse(cfg.ROOT.exists())
        before = m.sha(self.db)
        result = m.migrate(self.source, True)
        self.assertEqual(result["counts"]["item"], 1)
        self.assertEqual(m.sha(self.db), before)
        with self.assertRaisesRegex(RuntimeError, "NOT_EMPTY"):
            m.migrate(self.source, True)
        m.restore(result["rollback"], True)
        self.assertFalse(any(cfg.ROOT.iterdir()))

    def test_snapshot(self):
        m.migrate(self.source, True)
        cfg.CONFIG.write_text("encrypted=false", "utf8")
        label = m.snapshot()
        cfg.CONFIG.unlink()
        self.assertFalse(m.restore(label, False)["applied"])
        self.assertFalse(cfg.CONFIG.exists())
        m.restore(label, True)
        self.assertEqual(cfg.CONFIG.read_text("utf8"), "encrypted=false")
        (m.validate(label) / "config.toml").write_text("", "utf8")
        for bad in [label, "../data"]:
            with self.assertRaises(RuntimeError):
                m.restore(bad, True)

    def test_newer_schema(self):
        with sqlite3.connect(self.db) as db:
            db.execute("pragma user_version=99")
        db.close()
        with self.assertRaisesRegex(RuntimeError, "SCHEMA"):
            m.migrate(self.source, True)
        with self.assertRaisesRegex(RuntimeError, "SCHEMA"):
            campus.database(self.db)

    def test_bad_materials(self):
        folder = self.source / "demo" / "materials"
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text('{"a":{"file":"missing"}}', "utf8")
        with self.assertRaisesRegex(RuntimeError, "MATERIAL_CHANGED"):
            m.migrate(self.source, True)
        self.assertFalse(cfg.ROOT.exists())
