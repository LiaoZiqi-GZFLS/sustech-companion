"""Local review decisions are independent of server submission evidence."""

import argparse
import re
from contextlib import closing
from datetime import date, timedelta

from . import campus as c
from .settings import window


def ignored(db):
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dismissed'"
    ).fetchone():
        return set()
    return {k for (k,) in db.execute("SELECT k FROM dismissed")}


def decide(db, key, action):
    if action not in {"dismiss", "restore"} or not any(
        x["id"] == key for x in c.get(db, "assignments")
    ):
        raise ValueError("Unknown assignment")
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS dismissed(k TEXT PRIMARY KEY)")
        if action == "dismiss":
            db.execute("INSERT OR IGNORE INTO dismissed VALUES(?)", (key,))
        else:
            db.execute("DELETE FROM dismissed WHERE k=?", (key,))


def main(argv):
    parser = argparse.ArgumentParser(prog="companion review")
    parser.add_argument("decision", choices=["dismiss", "restore"])
    parser.add_argument("id")
    args = parser.parse_args(argv)
    path = c.ROOT / (c.account() + "-" + c.configured_term() + ".sqlite")
    with closing(c.database(path)) as db:
        decide(db, args.id, args.decision)
    print("Local reminder preference saved. No Blackboard change.")


def norm(title):
    return re.sub(r"\s+", "", title.casefold())


def assessment(rows, term, dismissed):
    start, end = window(term)
    cutoff = (date.fromisoformat(start) - timedelta(days=60)).isoformat()
    index = {}
    for row in rows:
        index.setdefault(
            (row.get("courseId") or row["course"], norm(row["title"])), []
        ).append(row)
    for x in rows:
        this = c.current_course(x["course"], term)
        due = (x.get("due") or "")[:10]
        current_due = bool(due and start <= due < end)
        check = x.get("verification", {})
        x["visibility"] = check.get(
            "visibility",
            "restricted" if x.get("evidence") == "content_restricted" else "unverified",
        )
        flags = []
        if due and due < cutoff:
            flags.append("before_term")
        title = x["course"]
        if not this and (not due or due < start):
            for year in re.findall(r"20\d{2}", title):
                for season in "123":
                    y = int(year) - (season != "1")
                    other = f"{y}-{y + 1}-{season}"
                    if window(other)[1] <= start and c.current_course(title, other):
                        flags.append("past_course")
                        break
                if "past_course" in flags:
                    break
        if not due and not this and "past_course" not in flags:
            flags.append("term_unverified")
        key = norm(x["title"])
        base = re.sub(r"(?:\(\d+\)|_\d+)$", "", key)
        if base and base != key and x["state"] == "unknown":
            peers = index.get((x.get("courseId") or title, base), [])
            if any(r["state"] in ("completed", "submitted") for r in peers):
                flags.append("possible_copy")
        if check.get("receipt") == "title_match" or check.get("gradeView") in {
            "graded_row",
            "submitted_row",
        }:
            flags.append("check_submission")
        if "before_term" in flags or "past_course" in flags:
            validity = "historical"
        elif "possible_copy" in flags:
            validity = "possible_duplicate"
        elif (
            x["state"] in {"unknown", "mixed", "other"}
            or x["visibility"] == "restricted"
        ):
            validity = "review"
        else:
            validity = "current" if current_due or this else "unverified"
        x["validity"] = validity
        x["reviewReasons"] = flags
        x["dismissed"] = x["id"] in dismissed
        if x["dismissed"]:
            attention = "dismissed"
        elif x["state"] in {"submitted", "completed"}:
            attention = "done"
        elif validity == "historical":
            attention = "archive"
        elif x["state"] == "not_attempted" and validity == "current":
            attention = "action"
        else:
            attention = "review"
        x["attention"] = attention
        yield x
