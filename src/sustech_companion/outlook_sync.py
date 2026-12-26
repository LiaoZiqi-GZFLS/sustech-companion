"""Local side of the Outlook connector. No OAuth tokens or Graph SDK needed."""

import json
import re
import sys
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path

from . import campus as c
from . import links as l
from .settings import require_mail

START = datetime.fromisoformat(l.START).replace(tzinfo=c.TZ).astimezone(UTC)
END = datetime.fromisoformat(l.END).replace(tzinfo=c.TZ).astimezone(UTC)


def instant(s):
    t = datetime.fromisoformat(s)
    if t.tzinfo is None:
        raise ValueError("timezone required")
    return t.astimezone(UTC)


def iso(t):
    return t.isoformat(timespec="seconds").replace("+00:00", "Z")


class MailboxError(ValueError):
    pass


def plan(db, account, bind=False):
    if not re.fullmatch(r"[^@\s]+@outlook\.com", account.lower()):
        raise MailboxError("WRONG_MAILBOX")
    owner = c.digest(account.lower())
    db.execute(
        "CREATE TABLE IF NOT EXISTS outlook5(singleton INTEGER PRIMARY KEY CHECK(singleton=1),owner TEXT, through TEXT)"
    )
    if bind:
        with db:
            db.execute(
                "INSERT OR IGNORE INTO outlook5 VALUES(1,?,?)", (owner, iso(START))
            )
    old = db.execute("SELECT owner,through FROM outlook5").fetchone()
    if not old or old[0] != owner:
        raise MailboxError("WRONG_MAILBOX")
    rules = c.digest(l.SETTINGS)
    previous = db.execute(
        "SELECT 1 FROM sqlite_master WHERE name='mail_rules'"
    ).fetchone()
    prior = (
        db.execute("SELECT digest FROM mail_rules LIMIT 1").fetchone()
        if previous
        else None
    )
    return {
        "rules": rules,
        "backfillRecommended": old[1] != iso(START)
        and (not prior or prior[0] != rules),
        "after": iso(max(START, instant(old[1]) - timedelta(hours=72))),
        "before": iso(min(END, datetime.now(UTC))),
        "cursor": old[1],
        "finished": instant(old[1]) >= END,
    }


def apply(db, b):
    db.execute("BEGIN IMMEDIATE")
    with db:
        p = plan(db, b["account"])
        if (
            b.get("rules") != p["rules"]
            or b["complete"] is not True
            or p["finished"]
            or b["after"] != p["after"]
            or b["cursor"] != p["cursor"]
            or not instant(p["cursor"]) <= instant(b["before"]) <= instant(p["before"])
        ):
            raise ValueError("incomplete or stale window")
        stats = {"added": 0, "reused": 0, "replayed": 0, "ignored": 0}
        db.execute(
            "CREATE TABLE IF NOT EXISTS outlook_ids(mid TEXT PRIMARY KEY,mail UNIQUE)"
        )
        for row in b["rows"]:
            t = instant(row["date"])
            if not instant(p["after"]) <= t < instant(b["before"]) or not row["mid"]:
                raise ValueError("bad record")
            if not re.fullmatch(
                r"(?:[\w-]+\.)*sustech\.edu\.cn", row["domain"], re.IGNORECASE
            ):
                stats["ignored"] += 1
                continue
            msg = EmailMessage()
            msg["Date"] = format_datetime(t)
            msg["Subject"] = " ".join(row["subject"].split())
            item = l.header(msg.as_bytes())
            if not item or item.get("matchReason") == "weak_alias":
                stats["ignored"] += 1
                continue
            mid = c.digest(row["mid"])
            if db.execute("SELECT 1 FROM outlook_ids WHERE mid=?", (mid,)).fetchone():
                stats["replayed"] += 1
                continue
            key = item["id"]
            if (
                db.execute("SELECT 1 FROM outlook_ids WHERE mail=?", (key,)).fetchone()
                or db.execute("SELECT 1 FROM mail5 WHERE id=?", (mid,)).fetchone()
            ):
                key = mid
            item["id"] = key
            new = db.execute(
                "INSERT OR IGNORE INTO mail5 VALUES(?,?)", (key, c.dump(item))
            ).rowcount
            stats["added" if new else "reused"] += 1
            db.execute("INSERT INTO outlook_ids VALUES(?,?)", (mid, key))
        if not p["backfillRecommended"]:
            db.execute("CREATE TABLE IF NOT EXISTS mail_rules(digest TEXT)")
            db.execute("DELETE FROM mail_rules")
            db.execute("INSERT INTO mail_rules VALUES(?)", (p["rules"],))
        stats["backfillRecommended"] = p["backfillRecommended"]
        db.execute("UPDATE outlook5 SET through=?", (b["before"],))
        db.execute(
            "INSERT OR REPLACE INTO source5 VALUES('mail',?,'outlook_forward')",
            (c.now(),),
        )
        stats.update(
            through=b["before"],
            total=db.execute("SELECT count(*) FROM outlook_ids").fetchone()[0],
        )
        return stats


def main():
    import argparse

    p = argparse.ArgumentParser(prog="companion outlook")
    p.add_argument(
        "action",
        choices=[
            "bind",
            "plan",
            "apply",
            "unbind",
            "backfill",
            "stage",
            "consume",
            "discard",
        ],
    )
    p.add_argument(
        "value", nargs="?", default="-", help="stdin (-), mailbox or batch path"
    )
    p.add_argument("--confirm", action="store_true")
    args = p.parse_args()
    if args.action == "unbind":
        from .privacy import purge

        return purge("unbind", args.confirm)
    require_mail()
    if not l.COURSES:
        raise RuntimeError("NO_COURSES")
    cmd, arg = args.action, args.value
    if cmd in ("stage", "consume", "discard"):
        return transfer(cmd, arg)
    db = l.connect()
    if cmd == "backfill":
        if not args.confirm:
            raise RuntimeError("CONFIRM")
        with db:
            db.execute("UPDATE outlook5 SET through=?", (iso(START),))
        print("Cursor reset. Run the connector to fetch headers again.")
        db.close()
        return
    if cmd == "apply":
        batch = (
            json.load(sys.stdin)
            if arg == "-"
            else json.loads(Path(arg).read_text(encoding="utf-8-sig"))
        )
        result = apply(db, batch)
    elif cmd in ("plan", "bind"):
        result = plan(
            db, sys.stdin.readline().strip() if arg == "-" else arg, cmd == "bind"
        )
    else:
        raise ValueError("unknown command")
    db.close()
    print(json.dumps(result))


def transfer(cmd, name):
    """Private host transport. No command argument contains a message or account."""
    import secrets

    from .settings import HOME

    HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = HOME.resolve(strict=True)
    if cmd == "stage":
        folder = root / ("bridge-" + secrets.token_hex(16))
        folder.mkdir(mode=0o700)
        print(
            json.dumps(
                {
                    "folder": folder.name,
                    "path": (folder / "batch.local.json").as_posix(),
                }
            )
        )
        return
    if not re.fullmatch("bridge-[a-f0-9]{32}", name):
        raise ValueError("stage")
    folder = root / name
    if not folder.exists() and cmd == "discard":
        return
    if folder.resolve().parent != root or folder.is_symlink() or folder.is_junction():
        raise ValueError("stage")
    path = folder / "batch.local.json"
    if path.is_symlink() or path.resolve().parent != folder:
        raise ValueError("stage")
    try:
        if cmd == "discard":
            return
        data = json.loads(path.read_text("utf-8-sig"))
        db = l.connect()
        try:
            if data["action"] == "plan":
                result = plan(db, data["value"])
                result["courseNames"] = [
                    *l.COURSES,
                    *[s for group in l.ALIASES.values() for s in group],
                ]
            elif data["action"] == "apply":
                result = apply(db, data["value"])
            else:
                raise ValueError("unknown")
            print(json.dumps(result))
        finally:
            db.close()
    finally:
        path.unlink(missing_ok=True)
        folder.rmdir()
