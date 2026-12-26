"""Offline profile snapshots, migration of legacy databases and release checks."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import tomllib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from . import campus as c
from . import settings as cfg

VERSION = 1
REPO = Path(__file__).resolve().parents[2]


def require(ok, code="INVALID_SNAPSHOT"):
    if not ok:
        raise RuntimeError(code)


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def files(root):
    require(root.is_dir() and not root.is_symlink() and not root.is_junction())
    for folder, dirs, names in os.walk(root, onerror=raise_error):
        for name in dirs + names:
            p = Path(folder) / name
            require(not p.is_symlink() and not p.is_junction())
            if name in names:
                require(p.is_file())
                yield p


def raise_error(exc):
    raise exc


def hashes(root):
    return {p.relative_to(root).as_posix(): sha(p) for p in files(root)}


def read_db(path):
    return sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)


def check(db):
    require(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
    version = db.execute("PRAGMA user_version").fetchone()[0]
    require(version in (0, VERSION), "SCHEMA")
    tables = {
        x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    require({"status", "item", "change"} <= tables)
    return {
        k: db.execute("SELECT count(*) FROM " + k).fetchone()[0]
        for k in ("item", "change", "history5", "mail5", "outlook_ids")
        if k in tables
    }


def copy_db(path, out):
    with closing(read_db(path)) as before, closing(sqlite3.connect(out)) as target:
        before.backup(target)
        return check(target)


def check_materials(root):
    total = 0
    for listing in root.rglob("manifest.json"):
        records = json.loads(listing.read_text("utf8"))
        for row in records.values():
            name = row["file"]
            require(name and Path(name).name == name)
            p = listing.parent / name
            require(
                p.is_file()
                and not p.is_symlink()
                and sha(p) == row["sha256"]
                and p.stat().st_size == row["size"],
                "MATERIAL_CHANGED",
            )
            total += 1
    return total


def private_home():
    require(
        not cfg.HOME.resolve().is_relative_to(REPO)
        and not (cfg.HOME / ".git").exists(),
        "UNSAFE_HOME",
    )
    cfg.HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not cfg.ROOT.is_symlink() and not cfg.ROOT.is_junction())
    require(not cfg.CONFIG.is_symlink())


def snapshot():
    private_home()
    base = cfg.HOME / "backups"
    base.mkdir(mode=0o700, exist_ok=True)
    require(base.resolve() == base)
    label = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage = Path(tmp) / "payload"
        data = stage / "data"
        data.mkdir(parents=True, mode=0o700)
        if cfg.CONFIG.exists():
            shutil.copyfile(cfg.CONFIG, stage / "config.toml")
        if cfg.ROOT.exists():
            for src in files(cfg.ROOT):
                rel = src.relative_to(cfg.ROOT)
                dst = data / rel
                if len(rel.parts) == 1 and src.name.endswith(
                    ("-wal", "-shm", "-journal")
                ):
                    raise RuntimeError("BUSY")
                dst.parent.mkdir(parents=True, exist_ok=True)
                if len(rel.parts) == 1 and src.suffix == ".sqlite":
                    copy_db(src, dst)
                else:
                    shutil.copyfile(src, dst)
                    require(sha(src) == sha(dst))
        manifest = {
            "format": VERSION,
            "home": c.digest(str(cfg.HOME)),
            "files": hashes(stage),
        }
        (Path(tmp) / "manifest.json").write_text(c.dump(manifest), "utf8")
        dest = base / label
        dest.mkdir(mode=0o700)
        stage.rename(dest / "payload")
        (Path(tmp) / "manifest.json").rename(dest / "manifest.json")
    return label


def validate(label):
    require(re.fullmatch(r"\d{8}T\d{12}Z", label))
    base = cfg.HOME / "backups" / label
    require(base.resolve() == base and not (base / "manifest.json").is_symlink())
    info = json.loads((base / "manifest.json").read_text("utf8"))
    require(info["format"] == VERSION and info["home"] == c.digest(str(cfg.HOME)))
    payload = base / "payload"
    require(hashes(payload) == info["files"])
    require((payload / "data").is_dir())
    if (payload / "config.toml").exists():
        cfg.read_config(payload / "config.toml")
    for path in (payload / "data").glob("*.sqlite"):
        with closing(read_db(path)) as db:
            check(db)
    return payload


def restore(label, confirm):
    private_home()
    payload = validate(label)
    if not confirm:
        return {"verified": True, "applied": False}
    rescue = snapshot()
    print("Rollback backup:", rescue, file=sys.stderr)
    with tempfile.TemporaryDirectory(dir=cfg.HOME) as folder:
        tmp = Path(folder)
        stage = tmp / "stage"
        shutil.copytree(payload, stage)
        require(hashes(stage) == hashes(payload))
        parked = []
        installed = []
        try:
            for dst in (cfg.ROOT, cfg.CONFIG):
                if dst.exists():
                    dst.rename(tmp / dst.name)
                    parked.append(dst)
                source = stage / dst.name
                if source.exists():
                    source.rename(dst)
                    installed.append(dst)
        except BaseException:
            for dst in reversed(installed):
                dst.rename(stage / dst.name)
            for dst in reversed(parked):
                (tmp / dst.name).rename(dst)
            raise
    return {"restored": label, "rollback": rescue}


def migrate(source, confirm):
    from . import links

    private_home()
    require(not cfg.CFG.get("encrypted"), "ENCRYPTED_MIGRATION")
    owner = c.account()
    name = owner + "-" + links.TERM + ".sqlite"
    source = source.expanduser().resolve()
    require(
        not source.is_relative_to(cfg.ROOT)
        and source != cfg.HOME
        and not cfg.ROOT.is_relative_to(source)
    )
    dbpath = source / name
    require(dbpath.is_file() and not dbpath.is_symlink(), "PROFILE_MISMATCH")
    with closing(read_db(dbpath)) as db:
        counts = check(db)
    materials = source / owner / "materials"
    require(not (source / owner).is_symlink() and not (source / owner).is_junction())
    if materials.exists():
        list(files(materials))
        counts["materials"] = check_materials(materials)
    if not confirm:
        return {"verified": True, "applied": False, "counts": counts}
    require(not cfg.ROOT.exists() or not any(cfg.ROOT.iterdir()), "NOT_EMPTY")
    if counts.get("mail5"):
        require(cfg.MAIL and cfg.COURSES, "NO_COURSES")
    rescue = snapshot()
    with tempfile.TemporaryDirectory(dir=cfg.HOME) as tmp:
        dst = Path(tmp) / "data"
        dst.mkdir(mode=0o700)
        copy_db(dbpath, dst / name)
        if materials.exists():
            saved = dst / owner / "materials"
            shutil.copytree(materials, saved)
            require(hashes(saved) == hashes(materials))
        with closing(sqlite3.connect(dst / name)) as db, db:
            db.execute("PRAGMA user_version=1")
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='state5'").fetchone():
                db.execute("DELETE FROM state5")
            ready = db.execute(
                "SELECT 1 FROM status WHERE src='assignments'"
            ).fetchone()
        summary = {}
        if ready and cfg.COURSES:
            previous = c.ROOT
            try:
                c.ROOT = dst
                first = links.linked({"refresh": True})
                require(not first["changes"] and not first["refreshFailed"], "BASELINE")
                summary = {"links": first["total"], "projects": first["projectCount"]}
            finally:
                c.ROOT = previous
        require(c.account() == owner, "PROFILE_MISMATCH")
        with closing(read_db(dbpath)) as old, closing(read_db(dst / name)) as new:
            check(new)
            for table in (
                "item",
                "change",
                "history5",
                "mail5",
                "outlook_ids",
                "outlook5",
            ):
                if not old.execute(
                    "SELECT 1 FROM sqlite_master WHERE name=?", (table,)
                ).fetchone():
                    continue
                sql = f"SELECT * FROM {table} ORDER BY rowid"
                require(
                    old.execute(sql).fetchall() == new.execute(sql).fetchall(),
                    "BASELINE",
                )
        if cfg.ROOT.exists():
            cfg.ROOT.rmdir()
        dst.rename(cfg.ROOT)
    return {"applied": True, "rollback": rescue, "counts": counts, **summary}


def doctor():
    from . import links

    result = {
        "schema": VERSION,
        "courses": len(cfg.COURSES),
        "mailEnabled": cfg.MAIL,
        "projectRoot": bool(cfg.BASE and cfg.BASE.is_dir()),
        "encryption": cfg.CFG.get("encrypted", False),
    }
    try:
        owner = c.account()
    except Exception:
        return dict(result, login=False, ready=False)
    result["login"] = True
    file = cfg.ROOT / (owner + "-" + links.TERM + ".sqlite")
    if result["encryption"]:
        file = file.with_suffix(".cipher")
    if not file.is_file():
        return dict(result, cache=False, ready=False)
    if result["encryption"]:
        from .storage import encrypted

        conn = encrypted(file)
    else:
        conn = read_db(file)
    with closing(conn) as db:
        result["counts"] = check(db)
        result["cacheSchema"] = db.execute("pragma user_version").fetchone()[0]
        result["coverage"] = {k: v["status"] for k, v in c.coverage(db).items()}
        result["outlookBound"] = bool(
            db.execute("SELECT 1 FROM sqlite_master WHERE name='outlook5'").fetchone()
            and db.execute("SELECT 1 FROM outlook5").fetchone()
        )
    result["materials"] = check_materials(cfg.ROOT / owner / "materials")
    return dict(result, cache=True, ready=True)


def upgrade(tag, confirm):
    """Fast-forward a clean Git installation for code-only stable updates."""

    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=REPO, stderr=subprocess.PIPE, text=True
        ).strip()

    require((REPO / ".git").exists(), "GIT_ONLY")
    require(
        not git("status", "--porcelain") and git("branch", "--show-current") == "main",
        "DIRTY",
    )
    git("fetch", "--tags", "origin")
    remote = {
        line.split()[1]: line.split()[0]
        for line in git("ls-remote", "--tags", "--refs", "origin").splitlines()
    }
    versions = {
        tuple(map(int, t[1:].split("."))): t
        for t in git("tag", "--list").splitlines()
        if re.fullmatch(r"v\d+\.\d+\.\d+", t)
    }
    require(versions, "NO_RELEASE")
    tag = tag or versions[max(versions)]
    require(tag in versions.values(), "NO_RELEASE")
    require(
        remote.get("refs/tags/" + tag) == git("rev-parse", "refs/tags/" + tag),
        "NO_RELEASE",
    )
    sha = git("rev-parse", "refs/tags/" + tag + "^{commit}")
    head = git("rev-parse", "HEAD")
    require(
        git("merge-base", head, sha) == head
        and git("merge-base", sha, "origin/main") == sha,
        "NOT_FORWARD",
    )
    if sha == head:
        return {"current": True, "release": tag}

    def spec(rev):
        cfg = tomllib.loads(git("show", rev + ":pyproject.toml"))
        del cfg["project"]["version"]
        return (
            cfg,
            git("rev-parse", rev + ":vendor/sustech-cli"),
            git("show", rev + ":bootstrap.py"),
        )

    require(spec(head) == spec(sha), "REINSTALL")
    if not confirm:
        return {"available": tag, "commit": sha, "applied": False}
    with tempfile.TemporaryDirectory() as tmp:
        candidate = Path(tmp) / "candidate"
        subprocess.run(
            [
                "git",
                "clone",
                "--quiet",
                "--no-local",
                "--branch",
                tag,
                str(REPO),
                str(candidate),
            ],
            check=True,
        )
        require(
            subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=candidate, text=True
            ).strip()
            == sha
        )
        env = dict(
            os.environ,
            COMPANION_HOME=str(Path(tmp) / "home"),
            PYTHONPATH=str(candidate / "src"),
            COMPANION_VENDOR=str(cfg.VENDOR),
        )
        subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
            cwd=candidate,
            env=env,
            check=True,
        )
        subprocess.run(
            [sys.executable, "tests/smoke_mcp.py"], cwd=candidate, env=env, check=True
        )
    require(
        git("rev-parse", "HEAD") == head and not git("status", "--porcelain"), "DIRTY"
    )
    rescue = snapshot()
    git("merge", "--ff-only", sha)
    return {"release": tag, "previous": head, "backup": rescue, "restart": True}


def main(cmd, args):
    parser = argparse.ArgumentParser(prog="companion " + cmd)
    if cmd == "migrate":
        parser.add_argument("--from", dest="source", type=Path, required=True)
    if cmd == "restore":
        parser.add_argument("label")
    if cmd == "upgrade":
        parser.add_argument("--to")
    if cmd != "backup":
        parser.add_argument(
            "--confirm", action="store_true", help="Apply after a successful check"
        )
    a = parser.parse_args(args)
    if cmd == "backup":
        result = {"backup": snapshot()}
    elif cmd == "migrate":
        result = migrate(a.source, a.confirm)
    elif cmd == "restore":
        result = restore(a.label, a.confirm)
    else:
        result = upgrade(a.to, a.confirm)
    print(c.dump(result))
